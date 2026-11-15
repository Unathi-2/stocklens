from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.analytics import portfolio as pf


def fill(d, side, qty, price, fee=0.0, cid=1, order=0, symbol="AAA"):
    return pf.Fill(date=d, company_id=cid, symbol=symbol, side=side, quantity=qty, price=price, fee=fee, order=order)


D1, D2, D3 = date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)


def test_check_sequence_accepts_valid_and_rejects_overspend_and_oversell():
    assert pf.check_sequence([fill(D1, "buy", 10, 100), fill(D2, "sell", 10, 110)], 1000) is None
    assert "Not enough cash" in pf.check_sequence([fill(D1, "buy", 11, 100)], 1000)
    assert "only 0 held" in pf.check_sequence([fill(D1, "sell", 1, 100)], 1000)
    assert "only 5 held" in pf.check_sequence([fill(D1, "buy", 5, 100), fill(D2, "sell", 6, 100)], 1000)


def test_check_sequence_replays_in_date_order_not_list_order():
    fills = [fill(D2, "sell", 5, 100, order=2), fill(D1, "buy", 5, 100, order=1)]
    assert pf.check_sequence(fills, 1000) is None


def test_fee_counts_against_cash():
    assert pf.check_sequence([fill(D1, "buy", 10, 100, fee=1.0)], 1000) is not None
    assert pf.check_sequence([fill(D1, "buy", 10, 99, fee=1.0)], 1000) is None


def test_positions_weighted_average_cost_and_realised_profit():
    fills = [
        fill(D1, "buy", 10, 100, fee=2.0, order=1),
        fill(D2, "buy", 10, 120, fee=0.0, order=2),
        fill(D3, "sell", 5, 130, fee=1.0, order=3),
    ]
    p = pf.positions(fills)[1]
    avg = (10 * 100 + 2 + 10 * 120) / 20  # 110.1
    assert p["avg_cost"] == pytest.approx(avg)
    assert p["quantity"] == 15
    assert p["realised_pnl"] == pytest.approx(5 * (130 - avg) - 1.0)
    assert p["cost_basis"] == pytest.approx(avg * 15)


def test_closing_a_position_resets_it():
    p = pf.positions([fill(D1, "buy", 4, 10, order=1), fill(D2, "sell", 4, 12, order=2)])[1]
    assert p["quantity"] == 0 and p["avg_cost"] is None and p["realised_pnl"] == pytest.approx(8)


def test_cash_balance():
    fills = [fill(D1, "buy", 10, 100, fee=3.0), fill(D2, "sell", 4, 110, fee=1.0)]
    assert pf.cash_balance(fills, 2000) == pytest.approx(2000 - 1003 + 440 - 1)


def test_nav_frame_values_and_holiday_carry_forward():
    idx = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"])
    closes = pd.DataFrame({1: [100.0, 110.0, np.nan, 120.0], 2: [50.0, 50.0, 55.0, 55.0]}, index=idx)
    fills = [fill(D1, "buy", 10, 100, cid=1, order=1), fill(D3, "buy", 20, 55, cid=2, order=2, symbol="BBB")]
    nav = pf.nav_frame(fills, closes, 5000)
    assert list(nav.index) == list(idx)
    assert nav["nav"].iloc[0] == pytest.approx(5000)            # buying at the close changes nothing
    assert nav["nav"].iloc[1] == pytest.approx(5000 + 100)      # 10 shares up 10
    assert nav["nav"].iloc[2] == pytest.approx(5100)            # holiday keeps 110, buy at 55 is neutral
    assert nav["nav"].iloc[3] == pytest.approx(5100 + 100)      # 10 shares up another 10
    assert nav["cash"].iloc[3] == pytest.approx(5000 - 1000 - 1100)


def test_nav_frame_empty():
    assert pf.nav_frame([], pd.DataFrame(), 1000).empty


def _prices(seed=1, n=300, corr=0.0):
    rng = np.random.default_rng(seed)
    base = rng.normal(0, 0.01, n)
    other = corr * base + np.sqrt(1 - corr**2) * rng.normal(0, 0.02, n) * 0.5 + (0 if corr else 0)
    idx = pd.bdate_range("2025-01-01", periods=n)
    return pd.DataFrame(
        {"A": 100 * np.exp(np.cumsum(base)), "B": 100 * np.exp(np.cumsum(other if corr else rng.normal(0, 0.02, n)))},
        index=idx,
    )


def test_risk_structure_contributions_sum_to_100_and_diversify():
    out = pf.risk_structure(_prices(), {"A": 0.5, "B": 0.5})
    assert sum(out["contribution_pct"]) == pytest.approx(100)
    assert out["diversification_ratio"] > 1
    assert out["correlation"][0][0] == pytest.approx(1) and out["correlation"][0][1] == pytest.approx(out["correlation"][1][0])
    assert out["observations"] == 252


def test_risk_structure_identical_assets_have_no_diversification():
    p = _prices()
    p["B"] = p["A"]
    out = pf.risk_structure(p, {"A": 0.3, "B": 0.3})
    assert out["diversification_ratio"] == pytest.approx(1)
    assert out["average_correlation"] == pytest.approx(1)
    assert out["contribution_pct"][0] == pytest.approx(50)


def test_risk_structure_cash_lowers_portfolio_volatility():
    p = _prices()
    full = pf.risk_structure(p, {"A": 0.5, "B": 0.5})["portfolio_volatility_pct"]
    half = pf.risk_structure(p, {"A": 0.25, "B": 0.25})["portfolio_volatility_pct"]
    assert half == pytest.approx(full / 2)


def test_risk_structure_needs_enough_history_and_holdings():
    assert pf.risk_structure(_prices(n=40), {"A": 1.0}) is None
    assert pf.risk_structure(_prices(), {}) is None
    single = pf.risk_structure(_prices(), {"A": 0.6})
    assert single["contribution_pct"] == [pytest.approx(100)] and single["average_correlation"] is None


def test_analyse_short_history_reports_notes_not_statistics():
    nav = pd.Series([100.0, 101.0, 99.0], index=pd.bdate_range("2026-01-05", periods=3))
    out = pf.analyse(nav)
    assert out["summary"] is None and out["drawdown"] is not None
    assert any("at least 60" in n for n in out["notes"])
    assert "start the NAV" in pf.analyse(nav.iloc[:1])["notes"][0]


def test_analyse_long_history_hides_annualised_return_under_a_year():
    rng = np.random.default_rng(3)
    nav = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, 150))), index=pd.bdate_range("2026-01-05", periods=150))
    out = pf.analyse(nav)
    assert out["summary"]["annualised_return_pct"] is None and out["summary"]["calmar"] is None
    assert out["summary"]["sharpe"] is not None and len(out["var"]) == 2
    assert any("Under a year" in n for n in out["notes"])
    year = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, 400))), index=pd.bdate_range("2025-01-06", periods=400))
    assert pf.analyse(year)["summary"]["annualised_return_pct"] is not None
