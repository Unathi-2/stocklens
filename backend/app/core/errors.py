"""Domain errors and their HTTP mapping. Every error uses one JSON shape:
{"error": {"code": "...", "message": "..."}}"""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class StockNotFound(Exception):
    def __init__(self, symbol: str):
        self.symbol = symbol


class AmbiguousSymbol(Exception):
    def __init__(self, symbol: str, exchanges: list[str]):
        self.symbol = symbol
        self.exchanges = exchanges


class NoPriceData(Exception):
    def __init__(self, symbol: str):
        self.symbol = symbol


class InsufficientData(Exception):
    def __init__(self, symbol: str):
        self.symbol = symbol


class EvaluationNotFound(Exception):
    def __init__(self, symbol: str):
        self.symbol = symbol


class ClientError(Exception):
    """A request the API understood but will not carry out. Carries its own status and code."""

    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


class InvalidParameter(Exception):
    def __init__(self, message: str):
        self.message = message


def _body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StockNotFound)
    async def _not_found(_: Request, exc: StockNotFound):
        return JSONResponse(status_code=404, content=_body("stock_not_found", f"No stock with symbol {exc.symbol}."))

    @app.exception_handler(AmbiguousSymbol)
    async def _ambiguous(_: Request, exc: AmbiguousSymbol):
        msg = f"Symbol {exc.symbol} exists on several exchanges ({', '.join(exc.exchanges)}). Add ?exchange=."
        return JSONResponse(status_code=409, content=_body("ambiguous_symbol", msg))

    @app.exception_handler(NoPriceData)
    async def _no_data(_: Request, exc: NoPriceData):
        return JSONResponse(status_code=404, content=_body("no_price_data", f"No price data stored for {exc.symbol}."))

    @app.exception_handler(InsufficientData)
    async def _insufficient(_: Request, exc: InsufficientData):
        msg = f"Not enough price history for {exc.symbol} in this range. Choose a longer period."
        return JSONResponse(status_code=422, content=_body("insufficient_data", msg))

    @app.exception_handler(InvalidParameter)
    async def _invalid(_: Request, exc: InvalidParameter):
        return JSONResponse(status_code=422, content=_body("invalid_parameter", exc.message))

    @app.exception_handler(EvaluationNotFound)
    async def _no_evaluation(_: Request, exc: EvaluationNotFound):
        msg = (
            f"No forecast evaluation has been run for {exc.symbol}. "
            f"Run: python -m app.scripts.evaluate --symbols {exc.symbol}"
        )
        return JSONResponse(status_code=404, content=_body("evaluation_not_found", msg))

    @app.exception_handler(ClientError)
    async def _client_error(_: Request, exc: ClientError):
        return JSONResponse(status_code=exc.status, content=_body(exc.code, exc.message))
