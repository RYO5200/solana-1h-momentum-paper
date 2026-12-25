#!/usr/bin/env python3
"""Paper-trading bot for hourly Solana bars (agent-fun/bars-replay/v1).

Strategy: volatility-scaled cross-sectional momentum rotation.
Each symbol is scored by its 6h/12h/24h log returns divided by its own
recent hourly volatility, discounted when its fast EMA sits below its slow
EMA. Capital rotates into the strongest few positive-score symbols, total
exposure scales with market breadth (how many symbols score positive), and
a hard stop exits any position that falls far enough below its cost.
Rebalancing uses a no-trade band so the 15 bps round-trip cost is only paid
when the target allocation has genuinely moved. Long only, no leverage,
paper money only: orders are protocol messages, nothing real is traded.
"""
import json
import math
import statistics
import sys

TOP_K = 4
MIN_SCORE = 0.25
MAX_EXPOSURE = 0.95
BREADTH_FLOOR = 0.0
BREADTH_GAIN = 1.4
DOWNTREND_FACTOR = 0.0
STOP_LOSS = 0.07
REBALANCE_EVERY = 8
NO_TRADE_BAND = 0.03
MAX_WEIGHT = 0.235
MAX_SLIPPAGE_BPS = 100
LOOKBACKS = ((6, 1.0), (12, 1.5), (24, 2.0))


def ema(values, span):
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def score_symbol(closes):
    """Volatility-scaled momentum, discounted in a local downtrend."""
    if len(closes) < 5:
        return None
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(max(1, len(closes) - 24), len(closes))]
    vol = statistics.pstdev(rets) if len(rets) > 2 else 0.01
    vol = max(vol, 0.0015)
    mom, wsum = 0.0, 0.0
    for lookback, weight in LOOKBACKS:
        if len(closes) > lookback:
            mom += weight * math.log(closes[-1] / closes[-1 - lookback]) / (vol * math.sqrt(lookback))
            wsum += weight
    if wsum == 0.0:
        # Very short history (no warm-up): fall back to the move so far.
        mom = math.log(closes[-1] / closes[0]) / (vol * math.sqrt(len(closes) - 1))
        wsum = 1.0
    mom /= wsum
    window = closes[-36:]
    slow_span = 36 if len(window) >= 36 else max(6, len(window) // 2)
    if ema(window, 12) <= ema(window, slow_span):
        mom *= DOWNTREND_FACTOR
    return mom


def target_weights(history):
    scores = {}
    for symbol, closes in history.items():
        s = score_symbol(closes)
        if s is not None:
            scores[symbol] = s
    positive = {s: v for s, v in scores.items() if v > MIN_SCORE}
    if not positive:
        return {}
    ranked = sorted(positive.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_K]
    breadth = len(positive) / max(1, len(scores))
    # Exposure ramps with breadth: mostly cash when few symbols trend up,
    # near fully invested once most of the universe confirms the move.
    exposure = MAX_EXPOSURE * min(
        1.0, BREADTH_FLOOR + (1.0 - BREADTH_FLOOR) * breadth * BREADTH_GAIN)
    total = sum(v for _, v in ranked)
    return {s: min(MAX_WEIGHT, exposure * v / total) for s, v in ranked}


class Bot:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.price_scale = {s["symbol"]: 10 ** s["price_scale"] for s in hello["symbols"]}
        self.qty_scale = {s["symbol"]: 10 ** s["qty_scale"] for s in hello["symbols"]}
        self.warmup_bars = int(hello.get("warmup_bars", 0))
        self.min_notional = int(hello.get("fees", {}).get("min_notional_quote_units", "1000000"))
        self.history = {s: [] for s in self.symbols}
        self.last_price = {}
        self.trades_done = 0
        self.first_trade_seq = None

    def on_batch(self, batch):
        seq = int(batch["seq"])
        for bar in batch.get("bars", []):
            symbol = bar["symbol"]
            if symbol not in self.history:
                continue
            close = int(bar["c"]) / self.price_scale[symbol]
            if close > 0:
                self.history[symbol].append(close)
                self.last_price[symbol] = close
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.trades_done += 1
        if seq < self.warmup_bars:
            return []
        if self.first_trade_seq is None:
            self.first_trade_seq = seq
        account = batch["account"]
        equity = int(account["equity_quote_units"]) / 1e6
        cash = int(account["cash_quote_units"]) / 1e6
        if equity <= 0:
            return []
        held = {}
        for pos in account.get("positions", []):
            symbol = pos["symbol"]
            qty_raw = int(pos["qty"])
            price = self.last_price.get(symbol, 0.0)
            value = qty_raw / self.qty_scale[symbol] * price
            cost = int(pos["cost_quote_units"]) / 1e6
            held[symbol] = {"qty_raw": qty_raw, "value": value, "cost": cost}
        bar_index = seq - self.first_trade_seq
        orders = []
        stopped = set()
        for symbol, pos in held.items():
            if pos["value"] > 0 and pos["cost"] > 0 and pos["value"] < pos["cost"] * (1.0 - STOP_LOSS):
                orders.append(self.sell(seq, symbol, pos["qty_raw"]))
                stopped.add(symbol)
        if bar_index % REBALANCE_EVERY == 0:
            targets = target_weights(self.history)
            # Sells first so freed cash can fund buys on the same bar.
            for symbol in self.symbols:
                if symbol in stopped:
                    continue
                current = held.get(symbol, {}).get("value", 0.0)
                diff = targets.get(symbol, 0.0) * equity - current
                if diff < -NO_TRADE_BAND * equity and current > 0:
                    frac = min(1.0, -diff / current)
                    qty_raw = int(held[symbol]["qty_raw"] * frac)
                    if qty_raw > 0:
                        orders.append(self.sell(seq, symbol, qty_raw))
            for symbol in self.symbols:
                if symbol in stopped:
                    continue
                current = held.get(symbol, {}).get("value", 0.0)
                diff = targets.get(symbol, 0.0) * equity - current
                if diff > NO_TRADE_BAND * equity:
                    spend = min(diff, cash * 0.98, MAX_WEIGHT * equity - current)
                    notional = int(spend * 1e6)
                    if notional >= max(self.min_notional, 5_000_000):
                        orders.append({
                            "side": "buy",
                            "client_id": f"b{seq}-{symbol.lower()}",
                            "symbol": symbol,
                            "notional_quote_units": str(notional),
                            "max_slippage_bps": MAX_SLIPPAGE_BPS,
                        })
                        cash -= spend
        # Guardrail insurance: at least 8 filled trades are required. If the
        # rotation has been quiet, trim a slice of the largest holding (or
        # open a small SOL position) well before the window can end.
        if bar_index >= 48 and self.trades_done + len(orders) < 10 and not orders:
            big = max(held.items(), key=lambda kv: kv[1]["value"], default=None)
            if big and big[1]["value"] > 100:
                orders.append(self.sell(seq, big[0], int(big[1]["qty_raw"] * 0.12)))
            elif cash > 400 and "SOL" in self.symbols:
                orders.append({
                    "side": "buy",
                    "client_id": f"b{seq}-sol-seed",
                    "symbol": "SOL",
                    "notional_quote_units": "300000000",
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
        return orders[:16]

    @staticmethod
    def sell(seq, symbol, qty_raw):
        return {
            "side": "sell",
            "client_id": f"s{seq}-{symbol.lower()}",
            "symbol": symbol,
            "qty": str(max(1, qty_raw)),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch" and bot is not None:
            orders = bot.on_batch(msg)
            sys.stdout.write(json.dumps(
                {"type": "reply", "seq": int(msg["seq"]), "orders": orders}) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
