import csv
import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def closes_from_rows(rows):
    closes = []
    for row in rows:
        if isinstance(row, dict):
            for key in ("close", "Close", "c", "price"):
                if key in row:
                    try:
                        closes.append(float(row[key]))
                    except (TypeError, ValueError):
                        pass
                    break
        elif isinstance(row, (list, tuple)) and len(row) >= 5:
            try:
                closes.append(float(row[4]))
            except (TypeError, ValueError):
                pass
        else:
            value = getattr(row, "close", None)
            if value is not None:
                closes.append(float(value))
    return closes


def load_closes():
    try:
        from vendor import makefun_bars

        for name in ("get_bars", "load_bars", "fetch_bars", "bars", "get_data"):
            fn = getattr(makefun_bars, name, None)
            if callable(fn):
                for args in (("SOL",), ("SOLUSDT",), ()):
                    try:
                        closes = closes_from_rows(fn(*args))
                    except Exception:
                        closes = []
                    if len(closes) >= 30:
                        return closes
    except Exception:
        pass
    for path in sorted(glob.glob(os.path.join(HERE, "*.csv"))):
        with open(path, newline="", encoding="utf-8") as f:
            closes = closes_from_rows(list(csv.DictReader(f)))
        if len(closes) >= 30:
            return closes
    return []


def sma(values, window):
    return sum(values[-window:]) / window


def main():
    closes = load_closes()
    action = "hold"
    reason = "not enough bars"
    if len(closes) >= 30:
        momentum = closes[-1] / closes[-25] - 1.0
        trend_up = sma(closes, 10) > sma(closes, 30)
        if momentum > 0.025 and trend_up and closes[-1] > closes[-2]:
            action = "long"
            reason = "24-bar momentum above 2% with fast average over slow average"
        elif momentum < -0.02 and not trend_up:
            action = "flat"
            reason = "24-bar momentum below -2% with fast average under slow average"
        else:
            reason = "momentum too weak to trade"
    os.makedirs("/output", exist_ok=True)
    decision = {"symbol": "SOL", "action": action, "reason": reason, "bars": len(closes)}
    with open("/output/decision.json", "w", encoding="utf-8") as f:
        json.dump(decision, f)
    with open("/output/entry.txt", "w", encoding="utf-8") as f:
        f.write(action + "\n")


if __name__ == "__main__":
    main()
