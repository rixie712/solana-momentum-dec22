"""Solana 1H paper sprint bot, first draft after team review.

Cross-sectional momentum with a cash gate: rank the seven
symbols by 12-bar return, require the 24-bar trend to agree,
hold only the top two, rebalance every six bars, and sit in
cash when nothing clears the edge. Paper only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars  # noqa: E402

LOOKBACK = 12      # bars of trailing return used to rank symbols
TREND = 24            # longer window that must also be positive to buy
TOP_N = 2            # most symbols held at once
REBALANCE = 6    # bars between rebalances
MIN_EDGE_BPS = 50  # trailing return must clear this, else hold cash
SLIPPAGE_BPS = 300        # generous but bounded; impact is priced by the harness

history = {}   # symbol -> list of closes by seq (None when no bar that seq)
pending = None   # symbols to buy next bar, after this bar's sells have filled


def _ret(closes, seq, window):
    if seq - window < 0:
        return None
    now, then = closes[seq], closes[seq - window]
    if now is None or then is None or then <= 0:
        return None
    return (now - then) * 10_000 // then  # bps


def _target(state, seq):
    ranked = []
    for symbol in state.symbols:
        closes = history.get(symbol, [])
        edge = _ret(closes, seq, LOOKBACK)
        trend = _ret(closes, seq, TREND)
        if edge is None or trend is None:
            continue
        if edge > MIN_EDGE_BPS and trend > 0:
            ranked.append((edge, symbol))
    ranked.sort(reverse=True)
    return [symbol for _, symbol in ranked[:TOP_N]]


def _buys(state, symbols):
    caps = state.hello["caps"]
    fees = state.hello["fees"]
    room = min(TOP_N, caps["max_open_positions"], caps["max_orders_per_bar"]) - len(state.positions)
    coming = [s for s in symbols if s not in state.positions and state.close(s) is not None][: max(room, 0)]
    if not coming or state.cash <= 0:
        return []
    orders = []
    slice_cash = state.cash // len(coming)
    for symbol in coming:
        spend = min(slice_cash, state.weight_room(symbol))
        if spend >= int(fees["min_notional_quote_units"]) and spend > 0:
            orders.append({"side": "buy", "symbol": symbol,
                            "notional_quote_units": spend, "max_slippage_bps": SLIPPAGE_BPS})
    return orders


def on_batch(state, batch):
    global pending
    seq = state.seq
    for symbol in state.symbols:
        closes = history.setdefault(symbol, [])
        while len(closes) <= seq:
            closes.append(None)
        closes[seq] = state.close(symbol)
    if state.warming_up:
        return []
    # Buys queued by the previous bar's sells fill from the cash those sells freed.
    if pending is not None:
        buys, pending = pending, None
        return _buys(state, buys)
    if seq < TREND or (seq - TREND) % REBALANCE != 0:
        return []
    target = _target(state, seq)
    sells = [{"side": "sell", "symbol": s, "qty": h.qty, "max_slippage_bps": SLIPPAGE_BPS}
             for s, h in sorted(state.positions.items()) if s not in target]
    if sells:
        # Sell proceeds never fund a same-reply buy, so queue the buys for next bar.
        pending = target
        return sells[: state.hello["caps"]["max_orders_per_bar"]]
    return _buys(state, target)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
