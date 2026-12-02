import math
import time
from statistics import mean

import requests

SPOT = "BTC-USDT"
SWAP = "BTC-USDT-SWAP"
BARS = {"5m": 300, "15m": 900, "1H": 3600}


def get(path, **params):
    for attempt in range(3):
        time.sleep(0.25)
        try:
            response = requests.get("https://www.okx.com/api/v5/" + path,
                                    params=params, timeout=(4, 8))
            response.raise_for_status()
            result = response.json()
            if result["code"] != "0" or not result["data"]:
                raise ValueError("OKX " + str(result["code"]))
            return result["data"]
        except (requests.RequestException, ValueError, KeyError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def snapshot(primary=SPOT, confirmation=SWAP, derivatives=True):
    data = {"candles": {}}
    for inst in dict.fromkeys(filter(None, (primary, confirmation))):
        data["candles"][inst] = {bar: get("market/candles", instId=inst, bar=bar, limit=300)
                                 for bar in BARS}
    swap = next((inst for inst in data["candles"] if inst.endswith("-SWAP")), None)
    if not derivatives or not swap:
        data["ticker"] = get("market/ticker", instId=primary)[0]
        return data
    for key, path, params in [
        ("funding", "public/funding-rate", {"instId": swap}),
        ("oi", "public/open-interest", {"instId": swap, "instType": "SWAP"})]:
        try:
            row = get(path, **params)[0]
            data[key] = row if -5 <= time.time()-int(row["ts"])/1000 <= 180 else None
        except (requests.RequestException, ValueError, KeyError):
            data[key] = None
    data["ticker"] = get("market/ticker", instId=primary)[0]
    return data


def smooth(values, alpha):
    out = [values[0]]
    for value in values[1:]:
        out.append(out[-1] + alpha * (value - out[-1]))
    return out


def indicators(raw, seconds, now):
    rows = sorted((int(r[0])/1000, *map(float, r[1:6])) for r in raw if r[8] == "1")
    if (len(rows) < 200 or not 0 <= now-rows[-1][0]-seconds < seconds
            or any(b[0]-a[0] != seconds for a, b in zip(rows, rows[1:]))):
        raise ValueError("K线不足、过期或不连续")
    for _, o, h, l, c, v in rows:
        if not all(map(math.isfinite, (o,h,l,c,v))) or not (0 < l <= min(o,c) <= max(o,c) <= h and v >= 0):
            raise ValueError("K线数值异常")
    closes = [r[4] for r in rows]
    def ema(n):
        return smooth(closes, 2/(n+1))
    dif = [a-b for a,b in zip(ema(12), ema(26))]
    changes = [b-a for a,b in zip(closes, closes[1:])]
    def wilder(series):
        return smooth([mean(series[:14])] + series[14:], 1/14)[-1]
    up = wilder([max(d,0) for d in changes])
    down = wilder([max(-d,0) for d in changes])
    previous = rows[-21:-1]
    volume = mean(r[5] for r in previous)
    return dict(close=closes[-1], ema20=ema(20)[-1], ema50=ema(50)[-1], ema200=ema(200)[-1],
                rsi=100*up/(up+down) if up+down else 50, macd=dif[-1],
                hist=dif[-1]-smooth(dif,0.2)[-1],
                atr=wilder([max(b[2],a[4])-min(b[3],a[4]) for a,b in zip(rows,rows[1:])]),
                volume=rows[-1][5]/volume if volume else 0,
                support=min(r[3] for r in previous), resistance=max(r[2] for r in previous))


def analyze(data, now, primary=SPOT):
    ticker = data["ticker"]
    price = float(ticker["last"])
    if not (math.isfinite(price) and price > 0 and -5 <= now-int(ticker["ts"])/1000 <= 90):
        raise ValueError("现价异常或已过期")
    metrics = {inst: {b: indicators(candles[b], s, now) for b,s in BARS.items()}
               for inst, candles in data["candles"].items()}
    fast = metrics[primary]["5m"]
    trend = [metrics[i][b] for i in metrics for b in ("15m","1H")]
    if price < fast["support"] or fast["rsi"] >= 75 or fast["atr"]/price >= 0.015:
        label, why = "风险偏高", "跌破支撑、动量过热或短线波动过大"
    elif (all(t["close"] > t["ema20"] > t["ema50"] > t["ema200"] for t in trend)
          and 50 <= fast["rsi"] <= 68 and fast["hist"] > 0 and fast["volume"] >= 1.2
          and min(price,fast["close"]) > fast["resistance"]):
        label, why = "买入观察", ("现货与永续趋势一致，5分钟放量突破" if len(metrics) > 1
                                 else "15分钟与1小时趋势一致，5分钟放量突破")
    else:
        label, why = "观望", "趋势、动量和放量突破尚未同时确认"
    return metrics, label, why
