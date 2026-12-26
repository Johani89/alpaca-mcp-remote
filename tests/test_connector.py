"""Real tools and SDK, fake Alpaca. No request can leave the process."""
import asyncio
import json
import uuid
from unittest.mock import patch

import pandas as pd
import pytest
import requests
from fastapi.testclient import TestClient

from alpaca_mcp_server import server
from alpaca_mcp_server.app import app
from alpaca_mcp_server.server import mcp
from alpaca_rule_engine.engine import RuleEngine

TOKEN = "z" * 40
OID = "61e69015-8549-4bfd-b9c3-01e75843f47d"
T = "2026-12-24T15:00:00Z"
ORDER = dict(id=OID, client_order_id="c", created_at=T, updated_at=T, submitted_at=T, asset_id=OID, symbol="AAPL",
             asset_class="us_equity", qty="1", filled_qty="0", order_class="simple", order_type="limit", type="limit",
             side="buy", time_in_force="day", status="accepted", extended_hours=False)
ASSET = {"id": OID, "class": "us_equity", "exchange": "NASDAQ", "symbol": "AAPL", "name": "Apple", "status": "active", "tradable": True,
         "marginable": True, "shortable": True, "easy_to_borrow": True, "fractionable": True, "attributes": []}
POS = dict(asset_id=OID, symbol="AAPL", exchange="NASDAQ", asset_class="us_equity", avg_entry_price="1", qty="1", side="long",
           market_value="1", cost_basis="1", unrealized_pl="0", unrealized_plpc="0", unrealized_intraday_pl="0",
           unrealized_intraday_plpc="0", current_price="1", lastday_price="1", change_today="0")
WL = dict(id=OID, account_id=OID, created_at=T, updated_at=T, name="w", assets=[ASSET])
BAR = dict(t=T, o=1, h=2, l=1, c=2, v=10, n=1, vw=1.5)
QUOTE = dict(t=T, ax="V", ap=2, **{"as": 1}, bx="V", bp=1, bs=1, c=["R"], z="C")
TRADE = dict(t=T, x="V", p=2, s=1, c=["@"], i=1, z="C")


class Alpaca:
    def __init__(self): self.sent = []

    def __call__(self, session, method, url, **kw):
        path = url.split("alpaca.markets")[1]
        assert "paper-api" in url or "data." in url, "live trading endpoint used"
        body = kw.get("json"); self.sent.append((method.upper(), path, body))
        r = requests.Response(); r.status_code = 200; r.url = url
        data = self.answer(method.upper(), path, kw.get("params") or {})
        r._content = b"" if data is None else json.dumps(data).encode()
        if data is None: r.status_code = 204
        return r

    def answer(self, method, path, params):
        if path == "/v2/account": return dict(id=OID, account_number="1", status="ACTIVE", currency="USD", buying_power="1", cash="1",
            portfolio_value="1", equity="1", long_market_value="1", short_market_value="0", pattern_day_trader=False, daytrade_count=0,
            created_at=T, trading_blocked=False, transfers_blocked=False, account_blocked=False, shorting_enabled=True, multiplier="2")
        if path.startswith("/v2/account/portfolio"): return dict(timestamp=[1], equity=[1.0], profit_loss=[0.0], profit_loss_pct=[0.0], base_value=1.0, timeframe="1D")
        if path == "/v2/orders": return ORDER if method == "POST" else [{"id": OID, "status": 200}] if method == "DELETE" else [ORDER]
        if path.startswith("/v2/orders/"): return None
        if path.endswith("/exercise"): return None
        if path == "/v2/positions": return [dict(symbol="AAPL", status=200, body=ORDER)] if method == "DELETE" else [POS]
        if path.startswith("/v2/positions/"): return ORDER if method == "DELETE" else POS
        if path == "/v2/watchlists": return WL if method == "POST" else [WL]
        if path.startswith("/v2/watchlists/"): return None if method == "DELETE" and path.count("/") == 3 else WL
        if path == "/v2/assets": return [ASSET]
        if path.startswith("/v2/assets/"): return ASSET
        if path == "/v2/clock": return dict(timestamp=T, is_open=True, next_open=T, next_close=T)
        if path == "/v2/calendar": return [dict(date="2026-12-24", open="09:30", close="13:00")]
        if path == "/v2/options/contracts": return dict(option_contracts=[], next_page_token=None)
        if "corporate-actions" in path: return dict(corporate_actions={}, next_page_token=None)
        sym = params.get("symbols", "AAPL").split(",")[0]
        if "orderbooks" in path: return dict(orderbooks={sym: dict(t=T, a=[dict(p=2, s=1)], b=[dict(p=1, s=1)])})
        if "snapshot" in path:
            snap = dict(latestTrade=TRADE, latestQuote=QUOTE, minuteBar=BAR, dailyBar=BAR, prevDailyBar=BAR)
            return {sym: snap} if path.startswith("/v2/stocks") else dict(snapshots={sym: snap}, next_page_token=None)
        for kind, value in (("bars", BAR), ("quotes", QUOTE), ("trades", TRADE)):
            if kind in path:
                return {kind: {sym: value if "latest" in path else [value]}, "next_page_token": None}
        raise AssertionError((method, path))


@pytest.fixture
def broker(monkeypatch):
    monkeypatch.setattr(server, "TRADE_API_KEY", "key"); monkeypatch.setattr(server, "TRADE_API_SECRET", "secret")
    monkeypatch.setattr(server, "ALPACA_PAPER_TRADE_BOOL", True); monkeypatch.setattr(server, "_clients_initialized", False)
    fake = Alpaca()
    with patch.object(requests.Session, "request", lambda s, m, u, **k: fake(s, m, u, **k)):
        yield fake


def call(name, /, **args):
    out = asyncio.run(mcp.call_tool(name, args))
    blocks = out[0] if isinstance(out, tuple) else out
    return blocks[0].text


OPT = "AAPL270115C00150000"
CALLS = {
    "get_account_info": {}, "get_all_positions": {}, "get_open_position": {"symbol": "AAPL"}, "get_asset": {"symbol": "AAPL"},
    "get_all_assets": {"status": "active"}, "get_corporate_actions": {"symbols": ["AAPL"]}, "get_portfolio_history": {"period": "1W", "timeframe": "1D"},
    "create_watchlist": {"name": "w", "symbols": ["AAPL"]}, "get_watchlists": {}, "update_watchlist_by_id": {"watchlist_id": OID, "name": "n", "symbols": ["AAPL"]},
    "get_watchlist_by_id": {"watchlist_id": OID}, "add_asset_to_watchlist_by_id": {"watchlist_id": OID, "symbol": "AAPL"},
    "remove_asset_from_watchlist_by_id": {"watchlist_id": OID, "symbol": "AAPL"}, "delete_watchlist_by_id": {"watchlist_id": OID},
    "get_calendar": {"start_date": "2026-12-24", "end_date": "2026-12-24"}, "get_clock": {},
    **{f"get_stock_{k}": {"symbol": "AAPL"} for k in ("bars", "quotes", "trades")},
    **{f"get_stock_{k}": {"symbol_or_symbols": "AAPL"} for k in ("latest_bar", "latest_quote", "latest_trade", "snapshot")},
    **{f"get_crypto_{k}": {"symbol": "BTC/USD"} for k in ("bars", "quotes", "trades", "latest_bar", "latest_quote", "latest_trade", "snapshot", "latest_orderbook")},
    "get_option_contracts": {"underlying_symbols": "AAPL"}, "get_option_latest_quote": {"symbol_or_symbols": OPT}, "get_option_snapshot": {"symbol_or_symbols": OPT},
    "get_orders": {"status": "open", "direction": "desc", "side": "buy"},
    "place_stock_order": {"symbol": "AAPL", "side": "buy", "quantity": 1, "order_type": "limit", "limit_price": 1.0},
    "place_crypto_order": {"symbol": "BTC/USD", "side": "buy", "order_type": "market", "notional": 10},
    "place_option_market_order": {"legs": [{"symbol": OPT, "side": "buy", "ratio_qty": 1}]},
    "cancel_all_orders": {}, "cancel_order_by_id": {"order_id": OID}, "close_position": {"symbol": "AAPL"}, "close_all_positions": {"cancel_orders": True},
    "exercise_options_position": {"symbol_or_contract_id": OPT},
}


def test_every_alpaca_tool_is_covered():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {n for n in names if not n.startswith("browser_")} == set(CALLS)
    assert len([n for n in names if n.startswith("browser_")]) == 9


@pytest.mark.parametrize("name", CALLS)
def test_tool_works(broker, name):
    text = call(name, **CALLS[name])
    assert broker.sent and not any(w in text.lower().replace("failed_at", "") for w in ("error", "invalid", "failed")), text


def test_two_orders_in_one_second_get_different_ids(broker):
    for _ in range(2): call("place_stock_order", **CALLS["place_stock_order"])
    ids = [b["client_order_id"] for m, p, b in broker.sent if m == "POST"]
    assert len(set(ids)) == 2


@pytest.mark.parametrize("kind,extra", [("market", {}), ("stop", {"stop_price": 1.0}), ("stop_limit", {"stop_price": 1.0, "limit_price": 1.0}), ("trailing_stop", {"trail_percent": 1.0})])
def test_stock_order_types(broker, kind, extra):
    assert "Placed Successfully" in call("place_stock_order", symbol="AAPL", side="sell", quantity=1, order_type=kind, **extra)


def test_access(monkeypatch, broker):
    rpc = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    head = {"Accept": "application/json, text/event-stream"}
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/.well-known/mcp/manifest.json").status_code == 200
        monkeypatch.delenv("ALPACA_MCP_TOKEN", raising=False)
        assert c.post("/mcp", json=rpc, headers=head).status_code == 503
        monkeypatch.setenv("ALPACA_MCP_TOKEN", TOKEN)
        assert c.post("/mcp", json=rpc, headers=head).status_code == 401
        assert c.post("/mcp", json=rpc, headers={**head, "Authorization": "Bearer wrong"}).status_code == 401
        assert c.post("/mcp", json=rpc, headers={**head, "Authorization": "Bearer " + TOKEN}).status_code == 200
        monkeypatch.setattr(server, "TRADE_API_KEY", None)
        assert c.post("/mcp", json=rpc, headers=head).status_code == 401
    assert not broker.sent


def test_rule_engine_scores_price_against_averages_and_brackets_correctly(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "k"); monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    e = RuleEngine({"tickers": ["A"], "weights": {"sma": 1}, "thresholds": {"buy": 75, "sell": 35},
                    "risk": {"stop_loss_pct": .03, "take_profit_pct": .06, "max_notional_trade": 1000}, "dry_run": True})
    def frame(step):
        c = pd.Series([100 + step * i for i in range(60)], dtype=float)
        return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1000.0})
    assert (e._latest_score(frame(.5)), e._latest_score(frame(-.5))) == (100, 0)
    sell = e._decision_and_order("A", 100, 0)
    assert (sell["stop_loss"]["stop_price"], sell["take_profit"]["limit_price"]) == (103, 94)
