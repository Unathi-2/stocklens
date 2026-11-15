from datetime import date
from decimal import Decimal

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models import Company
from tests.conftest import _bars

WS = {"X-Workspace-Id": "workspace-aaaa-1111"}
OTHER = {"X-Workspace-Id": "workspace-bbbb-2222"}


def make(client, cash=10_000, fee_bps=0, currency="ZAR", headers=WS):
    r = client.post("/api/v1/portfolios", json={"name": "Test", "currency": currency, "initial_cash": cash, "fee_bps": fee_bps}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["data"]["id"]


def trade(client, pid, symbol="NPN", side="buy", quantity=10, day=None, headers=WS, **extra):
    body = {"symbol": symbol, "side": side, "quantity": quantity, **extra}
    if day:
        body["date"] = day
    return client.post(f"/api/v1/portfolios/{pid}/trades", json=body, headers=headers)


# ---------------------------------------------------------------- workspace and watchlist


@pytest.mark.parametrize("path", ["/api/v1/watchlist", "/api/v1/portfolios"])
def test_workspace_header_is_required(client, path):
    r = client.get(path)
    assert r.status_code == 400 and r.json()["error"]["code"] == "workspace_required"
    assert client.get(path, headers={"X-Workspace-Id": "short"}).status_code == 400


def test_watchlist_add_list_remove(client):
    assert client.get("/api/v1/watchlist", headers=WS).json()["data"] == []
    r = client.put("/api/v1/watchlist/NPN", headers=WS)
    assert r.status_code == 200
    item = r.json()["data"]
    assert item["symbol"] == "NPN" and item["price"] == 110 and item["change_pct"] == pytest.approx(10.0)
    assert item["volatility_1y_pct"] is None  # ten days is too few
    client.put("/api/v1/watchlist/NPN", headers=WS)  # adding twice changes nothing
    client.put("/api/v1/watchlist/AAPL", headers=WS)
    listed = client.get("/api/v1/watchlist", headers=WS).json()
    assert [i["symbol"] for i in listed["data"]] == ["AAPL", "NPN"] and listed["meta"]["count"] == 2
    assert client.delete("/api/v1/watchlist/NPN", headers=WS).json()["data"] == {"removed": True}
    assert client.delete("/api/v1/watchlist/NPN", headers=WS).json()["data"] == {"removed": False}
    assert [i["symbol"] for i in client.get("/api/v1/watchlist", headers=WS).json()["data"]] == ["AAPL"]


def test_watchlists_are_private_to_a_workspace(client):
    client.put("/api/v1/watchlist/NPN", headers=WS)
    assert client.get("/api/v1/watchlist", headers=OTHER).json()["data"] == []


def test_watchlist_unknown_stock_and_limit(client, monkeypatch):
    assert client.put("/api/v1/watchlist/NOPE", headers=WS).status_code == 404
    from app.services import watchlist_service

    monkeypatch.setattr(watchlist_service, "MAX_WATCHLIST", 1)
    client.put("/api/v1/watchlist/NPN", headers=WS)
    r = client.put("/api/v1/watchlist/SBK", headers=WS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "limit_reached"
    assert client.put("/api/v1/watchlist/NPN", headers=WS).status_code == 200  # already there, still fine


def test_watchlist_item_without_prices_still_lists(client):
    client.put("/api/v1/watchlist/EMPTY", headers=WS)
    item = client.get("/api/v1/watchlist", headers=WS).json()["data"][0]
    assert item["symbol"] == "EMPTY" and item["price"] is None


# ---------------------------------------------------------------- portfolios


def test_create_validates_and_lists(client):
    bad = client.post("/api/v1/portfolios", json={"name": "x", "currency": "EUR", "initial_cash": 5000}, headers=WS)
    assert bad.status_code == 422
    assert client.post("/api/v1/portfolios", json={"name": "x", "currency": "ZAR", "initial_cash": 10}, headers=WS).status_code == 422
    assert client.post("/api/v1/portfolios", json={"name": "   ", "currency": "ZAR", "initial_cash": 5000}, headers=WS).status_code == 422
    pid = make(client)
    rows = client.get("/api/v1/portfolios", headers=WS).json()["data"]
    assert [r["id"] for r in rows] == [pid] and rows[0]["nav"] == 10_000 and rows[0]["trade_count"] == 0
    assert "positions" not in rows[0]


def test_portfolio_limit(client, monkeypatch):
    from app.services import portfolio_service

    monkeypatch.setattr(portfolio_service, "MAX_PORTFOLIOS", 1)
    make(client)
    r = client.post("/api/v1/portfolios", json={"name": "two", "currency": "ZAR", "initial_cash": 5000}, headers=WS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "limit_reached"


def test_buy_values_position_at_latest_close(client):
    pid = make(client)
    r = trade(client, pid, day="2026-01-05")  # NPN closes at 100 that day
    assert r.status_code == 201
    t = r.json()["data"]
    assert t["price"] == 100 and t["value"] == 1000 and t["side"] == "buy"
    d = client.get(f"/api/v1/portfolios/{pid}", headers=WS).json()["data"]
    assert d["cash"] == 9000 and d["invested"] == 1100 and d["nav"] == 10_100
    assert d["total_return_pct"] == pytest.approx(1.0) and d["as_of"] == "2026-01-16"
    pos = d["positions"][0]
    assert pos["symbol"] == "NPN" and pos["quantity"] == 10 and pos["avg_cost"] == 100 and pos["last_price"] == 110
    assert pos["unrealised_pnl"] == pytest.approx(100) and pos["weight_pct"] == pytest.approx(1100 / 10_100 * 100)


def test_default_date_is_latest_close(client):
    pid = make(client)
    assert trade(client, pid).json()["data"]["date"] == "2026-01-16"


def test_fee_is_charged_in_basis_points(client):
    pid = make(client, fee_bps=50)
    trade(client, pid, quantity=10, day="2026-01-05")
    d = client.get(f"/api/v1/portfolios/{pid}", headers=WS).json()["data"]
    assert d["fees_paid"] == pytest.approx(5.0) and d["cash"] == pytest.approx(10_000 - 1000 - 5)
    assert d["positions"][0]["avg_cost"] == pytest.approx(100.5)


def test_sell_realises_profit(client):
    pid = make(client)
    trade(client, pid, quantity=10, day="2026-01-05")
    assert trade(client, pid, side="sell", quantity=4).status_code == 201  # at 110
    d = client.get(f"/api/v1/portfolios/{pid}", headers=WS).json()["data"]
    assert d["realised_pnl"] == pytest.approx(40) and d["positions"][0]["quantity"] == 6
    assert d["cash"] == pytest.approx(10_000 - 1000 + 440)


@pytest.mark.parametrize(
    "kwargs,fragment",
    [
        ({"quantity": 1000}, "Not enough cash"),
        ({"side": "sell", "quantity": 1}, "only 0 held"),
        ({"symbol": "J203"}, "index"),
        ({"symbol": "AAPL"}, "one currency"),
        ({"day": "2026-01-10"}, "Choose a trading day"),  # a Saturday
    ],
)
def test_rejected_trades(client, kwargs, fragment):
    pid = make(client)
    r = trade(client, pid, **kwargs)
    assert r.status_code == 422 and r.json()["error"]["code"] == "trade_rejected" and fragment in r.json()["error"]["message"]


def test_stock_without_prices_is_rejected(client):
    pid = make(client, currency="USD")
    r = trade(client, pid, symbol="EMPTY")
    assert r.status_code == 422 and "No price data" in r.json()["error"]["message"]


def test_invalid_trade_bodies(client):
    pid = make(client)
    assert trade(client, pid, quantity=0).status_code == 422
    assert client.post(f"/api/v1/portfolios/{pid}/trades", json={"symbol": "NPN", "side": "hold", "quantity": 1}, headers=WS).status_code == 422


def test_backdated_sell_before_buy_is_rejected(client):
    pid = make(client)
    trade(client, pid, quantity=5, day="2026-01-12")
    r = trade(client, pid, side="sell", quantity=5, day="2026-01-07")
    assert r.status_code == 422 and "only 0 held" in r.json()["error"]["message"]


def test_delete_trade_and_protect_later_trades(client):
    pid = make(client)
    buy = trade(client, pid, quantity=10, day="2026-01-05").json()["data"]["id"]
    sell = trade(client, pid, side="sell", quantity=10, day="2026-01-12").json()["data"]["id"]
    blocked = client.delete(f"/api/v1/portfolios/{pid}/trades/{buy}", headers=WS)
    assert blocked.status_code == 409 and "break a later one" in blocked.json()["error"]["message"]
    assert client.delete(f"/api/v1/portfolios/{pid}/trades/{sell}", headers=WS).status_code == 200
    assert client.delete(f"/api/v1/portfolios/{pid}/trades/{buy}", headers=WS).status_code == 200
    assert client.delete(f"/api/v1/portfolios/{pid}/trades/{buy}", headers=WS).status_code == 404
    assert client.get(f"/api/v1/portfolios/{pid}/trades", headers=WS).json()["data"] == []


def test_trades_list_newest_first(client):
    pid = make(client)
    trade(client, pid, day="2026-01-05")
    trade(client, pid, symbol="SBK", day="2026-01-12")
    rows = client.get(f"/api/v1/portfolios/{pid}/trades", headers=WS).json()["data"]
    assert [r["symbol"] for r in rows] == ["SBK", "NPN"]


def test_other_workspace_cannot_see_or_change_a_portfolio(client):
    pid = make(client)
    for method, url in [("get", f"/{pid}"), ("delete", f"/{pid}"), ("get", f"/{pid}/trades"), ("get", f"/{pid}/analysis")]:
        r = getattr(client, method)("/api/v1/portfolios" + url, headers=OTHER)
        assert r.status_code == 404 and r.json()["error"]["code"] == "portfolio_not_found"
    assert trade(client, pid, headers=OTHER).status_code == 404


def test_delete_portfolio_removes_its_trades(client):
    pid = make(client)
    trade(client, pid)
    assert client.delete(f"/api/v1/portfolios/{pid}", headers=WS).json()["data"] == {"removed": True}
    assert client.get("/api/v1/portfolios", headers=WS).json()["data"] == []


# ---------------------------------------------------------------- analysis


def test_analysis_of_empty_and_young_portfolio(client):
    pid = make(client)
    empty = client.get(f"/api/v1/portfolios/{pid}/analysis", headers=WS).json()["data"]
    assert empty["nav"] == [] and empty["summary"] is None and empty["notes"]
    trade(client, pid, day="2026-01-05")
    d = client.get(f"/api/v1/portfolios/{pid}/analysis", headers=WS).json()["data"]
    assert len(d["nav"]) == 10 and d["nav"][0]["value"] == pytest.approx(10_000) and d["nav"][-1]["value"] == pytest.approx(10_100)
    assert d["cumulative_return"][-1]["value"] == pytest.approx(1.0)
    assert d["summary"] is None and d["structure"] is None
    assert any("at least 60" in n for n in d["notes"]) and any("days of prices" in n for n in d["notes"])
    assert d["drawdown"]["max_drawdown_pct"] <= 0


def test_analysis_rejects_bad_risk_free(client):
    pid = make(client)
    assert client.get(f"/api/v1/portfolios/{pid}/analysis?risk_free=99", headers=WS).status_code == 422


@pytest.fixture()
def long_portfolio_client():
    """Two rand stocks (one quoted in cents) and a dollar stock, 400 weekdays each."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    rng = np.random.default_rng(7)
    shock = rng.normal(0, 0.01, 400)
    with Session(engine) as db:
        cos = [
            Company(symbol="CEN", provider_symbol="CEN.JO", name="Cents Co", exchange="JSE", currency="ZAc"),
            Company(symbol="RND", provider_symbol="RND.JO", name="Rand Co", exchange="JSE", currency="ZAR"),
            Company(symbol="USX", provider_symbol="USX", name="Dollar Co", exchange="NYSE", currency="USD"),
        ]
        db.add_all(cos)
        db.flush()
        for c, scale, own in zip(cos, [10_000, 100, 50], [0.5, 1.0, 1.0]):
            walk = scale * np.exp(np.cumsum(0.7 * shock + own * 0.7 * rng.normal(0, 0.01, 400)))
            db.add_all(_bars(c.id, [round(float(x), 4) for x in walk], start=date(2025, 1, 6)))
        db.commit()

    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_cents_are_converted_and_full_analysis_runs(long_portfolio_client):
    c = long_portfolio_client
    pid = make(c, cash=100_000)
    first = trade(c, pid, symbol="CEN", quantity=10, day="2025-01-06").json()["data"]
    assert first["value"] == pytest.approx(first["price"] * 10 / 100)  # cents to rand
    assert trade(c, pid, symbol="RND", quantity=100, day="2025-01-06").status_code == 201
    assert trade(c, pid, symbol="USX", quantity=1, day="2025-01-06").status_code == 422  # dollars in a rand portfolio

    d = c.get(f"/api/v1/portfolios/{pid}", headers=WS).json()["data"]
    cen = next(p for p in d["positions"] if p["symbol"] == "CEN")
    assert cen["market_value"] == pytest.approx(10 * cen["last_price"]) and cen["last_price"] < 1000  # rand, not cents
    assert d["nav"] == pytest.approx(d["cash"] + d["invested"])

    a = c.get(f"/api/v1/portfolios/{pid}/analysis", headers=WS).json()["data"]
    assert len(a["nav"]) > 300 and a["summary"]["sharpe"] is not None and a["summary"]["annualised_return_pct"] is not None
    assert len(a["var"]) == 2 and a["drawdown"]["max_drawdown_pct"] < 0
    s = a["structure"]
    assert sorted(s["symbols"]) == ["CEN", "RND"] and sum(s["contribution_pct"]) == pytest.approx(100)
    assert s["diversification_ratio"] >= 1 and 0 < s["portfolio_volatility_pct"]
    assert a["nav"][-1]["value"] == pytest.approx(d["nav"])  # analysis and summary agree


def test_dollar_portfolio_takes_dollar_stocks(long_portfolio_client):
    c = long_portfolio_client
    pid = make(c, cash=5000, currency="USD")
    assert trade(c, pid, symbol="USX", quantity=10).status_code == 201
    assert trade(c, pid, symbol="RND").status_code == 422
