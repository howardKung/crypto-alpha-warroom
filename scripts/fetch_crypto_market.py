#!/usr/bin/env python3
"""
Division 3: Crypto Alpha Warroom - 0-Quota Live Market & On-Chain Data Engine
100% Free Public APIs (Zero API Keys, Zero Paid Subscriptions, Python stdlib only):
- Binance Vision Public API (Spot 24h Ticker + Daily Klines for MA20/MA50/MA200/RSI/VolRatio)
- OKX Public API (Perpetual Funding Rate & Open Interest USD)
- Alternative.me (Crypto Fear & Greed Index)
- CoinGecko Public Global API (Total Market Cap, BTC.D, ETH.D)
- DeFiLlama Stablecoins API (Global Stablecoin Circulating Supply & 7d/30d Net Flow)
- Yahoo Finance (USD/TWD Live FX Rate)
"""

import json
import math
import statistics
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

TWT = timezone(timedelta(hours=8))
REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "crypto_market.json"

WATCHLIST = [
    {"symbol": "BTC", "pair": "BTCUSDT", "okx": "BTC-USDT-SWAP", "name": "Bitcoin", "sector": "核心龍頭 (數位黃金)"},
    {"symbol": "ETH", "pair": "ETHUSDT", "okx": "ETH-USDT-SWAP", "name": "Ethereum", "sector": "核心龍頭 (結算層/RWA)"},
    {"symbol": "SOL", "pair": "SOLUSDT", "okx": "SOL-USDT-SWAP", "name": "Solana", "sector": "高效能公鏈"},
    {"symbol": "BNB", "pair": "BNBUSDT", "okx": "BNB-USDT-SWAP", "name": "BNB", "sector": "交易所生態"},
    {"symbol": "LINK", "pair": "LINKUSDT", "okx": "LINK-USDT-SWAP", "name": "Chainlink", "sector": "RWA / 預言機"},
    {"symbol": "SUI", "pair": "SUIUSDT", "okx": "SUI-USDT-SWAP", "name": "Sui", "sector": "新世代公鏈"},
    {"symbol": "AAVE", "pair": "AAVEUSDT", "okx": "AAVE-USDT-SWAP", "name": "Aave", "sector": "DeFi 藍籌借貸"},
    {"symbol": "AVAX", "pair": "AVAXUSDT", "okx": "AVAX-USDT-SWAP", "name": "Avalanche", "sector": "RWA / 公鏈"},
    {"symbol": "TAO", "pair": "TAOUSDT", "okx": "TAO-USDT-SWAP", "name": "Bittensor", "sector": "去中心化 AI"},
    {"symbol": "NEAR", "pair": "NEARUSDT", "okx": "NEAR-USDT-SWAP", "name": "NEAR Protocol", "sector": "AI / 鏈抽象"},
    {"symbol": "XRP", "pair": "XRPUSDT", "okx": "XRP-USDT-SWAP", "name": "XRP", "sector": "跨境支付/合規"},
    {"symbol": "DOGE", "pair": "DOGEUSDT", "okx": "DOGE-USDT-SWAP", "name": "Dogecoin", "sector": "迷因風向球"},
    {"symbol": "PAXG", "pair": "PAXGUSDT", "okx": None, "name": "PAX Gold", "sector": "鏈上實體黃金 (避險)"},
]


def fetch_json(url: str, timeout: int = 12):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AntigravityCryptoBot/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_usd_twd(default: float = 32.97) -> float:
    try:
        data = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/TWD=X?interval=1d&range=5d")
        meta = data["chart"]["result"][0]["meta"]
        price = meta.get("regularMarketPrice")
        if price and 25.0 < float(price) < 40.0:
            return round(float(price), 3)
    except Exception:
        pass
    return default


def get_fear_greed() -> dict:
    try:
        data = fetch_json("https://api.alternative.me/fng/?limit=7")
        items = data.get("data", [])
        if items:
            cur = items[0]
            hist = [int(x["value"]) for x in items]
            return {
                "value": int(cur["value"]),
                "classification": cur["value_classification"],
                "prev7d": hist,
                "avg7d": round(sum(hist) / len(hist), 1),
            }
    except Exception:
        pass
    return {"value": None, "classification": "Unknown", "prev7d": [], "avg7d": None}


def get_global_metrics() -> dict:
    try:
        data = fetch_json("https://api.coingecko.com/api/v3/global").get("data", {})
        mcap_usd = data.get("total_market_cap", {}).get("usd", 0)
        vol_usd = data.get("total_volume", {}).get("usd", 0)
        dom = data.get("market_cap_percentage", {})
        if mcap_usd:
            return {
                "totalMarketCapUsdB": round(mcap_usd / 1e9, 2),
                "totalVolume24hUsdB": round(vol_usd / 1e9, 2),
                "marketCapChange24hPct": round(float(data.get("market_cap_change_percentage_24h_usd", 0)), 2),
                "btcDominancePct": round(float(dom.get("btc", 0)), 2),
                "ethDominancePct": round(float(dom.get("eth", 0)), 2),
            }
    except Exception:
        pass
    if OUT_PATH.exists():
        try:
            prev = json.loads(OUT_PATH.read_text(encoding="utf-8")).get("global", {})
            if prev.get("totalMarketCapUsdB"):
                return prev
        except Exception:
            pass
    return {
        "totalMarketCapUsdB": None,
        "totalVolume24hUsdB": None,
        "marketCapChange24hPct": None,
        "btcDominancePct": None,
        "ethDominancePct": None,
    }


def get_stablecoin_metrics() -> dict:
    try:
        data = fetch_json("https://stablecoins.llama.fi/stablecoincharts/all", timeout=15)
        if isinstance(data, list) and len(data) >= 31:
            latest = float(data[-1]["totalCirculatingUSD"]["peggedUSD"])
            d7 = float(data[-8]["totalCirculatingUSD"]["peggedUSD"])
            d30 = float(data[-31]["totalCirculatingUSD"]["peggedUSD"])
            return {
                "totalSupplyUsdB": round(latest / 1e9, 2),
                "change7dPct": round((latest - d7) / d7 * 100, 2) if d7 else 0.0,
                "change30dPct": round((latest - d30) / d30 * 100, 2) if d30 else 0.0,
            }
    except Exception:
        pass
    return {"totalSupplyUsdB": None, "change7dPct": None, "change30dPct": None}


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 1)


def fetch_okx_derivatives(inst_id: str | None) -> tuple[float | None, float | None, float | None]:
    if not inst_id:
        return None, None, None
    fr_pct, fr_apr, oi_usd_m = None, None, None
    try:
        fr_data = fetch_json(f"https://www.okx.com/api/v5/public/funding-rate?instId={inst_id}", timeout=8)
        if fr_data.get("code") == "0" and fr_data.get("data"):
            fr = float(fr_data["data"][0]["fundingRate"])
            fr_pct = round(fr * 100, 4)
            fr_apr = round(fr * 3 * 365 * 100, 1)
    except Exception:
        pass
    try:
        oi_data = fetch_json(
            f"https://www.okx.com/api/v5/public/open-interest?instType=SWAP&instId={inst_id}",
            timeout=8,
        )
        if oi_data.get("code") == "0" and oi_data.get("data"):
            oi_usd_m = round(float(oi_data["data"][0]["oiUsd"]) / 1e6, 2)
    except Exception:
        pass
    return fr_pct, fr_apr, oi_usd_m


def fetch_asset(item: dict) -> dict | None:
    pair = item["pair"]
    try:
        ticker = fetch_json(f"https://data-api.binance.vision/api/v3/ticker/24hr?symbol={pair}", timeout=10)
        klines = fetch_json(
            f"https://data-api.binance.vision/api/v3/klines?symbol={pair}&interval=1d&limit=210",
            timeout=10,
        )
    except Exception as e:
        print(f"[WARN] Failed {pair}: {e}")
        return None

    price = float(ticker["lastPrice"])
    chg_24h = round(float(ticker["priceChangePercent"]), 2)
    quote_vol_m = round(float(ticker["quoteVolume"]) / 1e6, 2)
    high_24h = float(ticker["highPrice"])
    low_24h = float(ticker["lowPrice"])

    closes = [float(k[4]) for k in klines]
    vols = [float(k[7]) for k in klines]  # quote asset volume in USDT

    ma20 = round(statistics.mean(closes[-20:]), 4) if len(closes) >= 20 else None
    ma50 = round(statistics.mean(closes[-50:]), 4) if len(closes) >= 50 else None
    ma200 = round(statistics.mean(closes[-200:]), 4) if len(closes) >= 200 else None
    rsi14 = compute_rsi(closes, 14)

    chg_7d = round((price - closes[-8]) / closes[-8] * 100, 2) if len(closes) >= 8 else None
    chg_30d = round((price - closes[-31]) / closes[-31] * 100, 2) if len(closes) >= 31 else None

    avg_vol20 = statistics.mean(vols[-21:-1]) if len(vols) >= 21 else (statistics.mean(vols) if vols else 1.0)
    vol_ratio = round((float(ticker["quoteVolume"]) / avg_vol20), 2) if avg_vol20 > 0 else 1.0

    bias_ma20 = round((price - ma20) / ma20 * 100, 2) if ma20 else None
    bias_ma200 = round((price - ma200) / ma200 * 100, 2) if ma200 else None

    fr_pct, fr_apr, oi_usd_m = fetch_okx_derivatives(item["okx"])

    # Determine technical regime
    above_20 = ma20 is not None and price > ma20
    above_50 = ma50 is not None and price > ma50
    above_200 = ma200 is not None and price > ma200
    if above_20 and above_50 and above_200:
        trend = "多頭排列 (站穩三線)"
    elif above_20 and above_50:
        trend = "中短線轉強 (站上20/50MA)"
    elif above_20:
        trend = "短線反彈 (站上20MA)"
    elif above_200:
        trend = "年線保衛戰 (回測短均)"
    else:
        trend = "空頭壓制 (三線之下)"

    return {
        "symbol": item["symbol"],
        "pair": pair,
        "name": item["name"],
        "sector": item["sector"],
        "priceUsd": price,
        "high24hUsd": high_24h,
        "low24hUsd": low_24h,
        "change24hPct": chg_24h,
        "change7dPct": chg_7d,
        "change30dPct": chg_30d,
        "quoteVolume24hUsdM": quote_vol_m,
        "volRatio20d": vol_ratio,
        "ma20": ma20,
        "ma50": ma50,
        "ma200": ma200,
        "biasMa20Pct": bias_ma20,
        "biasMa200Pct": bias_ma200,
        "rsi14": rsi14,
        "fundingRatePct": fr_pct,
        "fundingAprPct": fr_apr,
        "okxOiUsdM": oi_usd_m,
        "trend": trend,
    }


def main():
    now_twt = datetime.now(TWT)
    fx = get_usd_twd()
    fng = get_fear_greed()
    glob = get_global_metrics()
    stables = get_stablecoin_metrics()

    assets = []
    for item in WATCHLIST:
        row = fetch_asset(item)
        if row:
            assets.append(row)

    btc_30d = next((a["change30dPct"] for a in assets if a["symbol"] == "BTC"), 0.0) or 0.0
    for a in assets:
        a["rs30dVsBtcPct"] = round((a["change30dPct"] or 0.0) - btc_30d, 2)
        a["priceTwd"] = round(a["priceUsd"] * fx, 2)

    snapshot = {
        "updatedAt": now_twt.strftime("%Y-%m-%d %H:%M:%S (台灣時間)"),
        "updatedAtIso": now_twt.isoformat(),
        "fxUsdTwd": fx,
        "fearGreed": fng,
        "global": glob,
        "stablecoins": stables,
        "assets": assets,
    }

    OUT_PATH.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    # Also mirror to idea-team
    mirror = Path("/home/antigravity/idea-team/crypto-division/crypto_market.json")
    if mirror.parent.exists():
        mirror.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 105)
    print(f"🪙 CRYPTO ALPHA MARKET SNAPSHOT | {snapshot['updatedAt']} | USD/TWD = {fx}")
    print(
        f"😱 Fear & Greed: {fng['value']} ({fng['classification']}, 7d avg {fng['avg7d']}) | "
        f"Total MCap: ${glob['totalMarketCapUsdB']}B ({glob['marketCapChange24hPct']}% 24h) | "
        f"BTC.D: {glob['btcDominancePct']}% | Stablecoins: ${stables['totalSupplyUsdB']}B (7d {stables['change7dPct']:+}%)"
    )
    print("=" * 105)
    print(f"{'SYM':<6} {'PRICE($)':>10} {'24H%':>7} {'7D%':>7} {'30D%':>7} {'RS/BTC':>7} {'RSI':>5} {'MA20':>10} {'MA50':>10} {'MA200':>10} {'FR%':>8} {'TREND'}")
    print("-" * 105)
    for a in assets:
        p = a["priceUsd"]
        p_str = f"{p:,.2f}" if p >= 10 else f"{p:.4f}"
        m20 = f"{a['ma20']:,.2f}" if a["ma20"] and a["ma20"] >= 10 else (f"{a['ma20']:.4f}" if a["ma20"] else "-")
        m50 = f"{a['ma50']:,.2f}" if a["ma50"] and a["ma50"] >= 10 else (f"{a['ma50']:.4f}" if a["ma50"] else "-")
        m200 = f"{a['ma200']:,.2f}" if a["ma200"] and a["ma200"] >= 10 else (f"{a['ma200']:.4f}" if a["ma200"] else "-")
        fr = f"{a['fundingRatePct']:+.4f}" if a["fundingRatePct"] is not None else "   N/A"
        print(
            f"{a['symbol']:<6} {p_str:>10} {a['change24hPct']:>+6.2f}% {str(a['change7dPct'])+'%':>7} "
            f"{str(a['change30dPct'])+'%':>7} {a['rs30dVsBtcPct']:>+6.2f}% {str(a['rsi14']):>5} "
            f"{m20:>10} {m50:>10} {m200:>10} {fr:>8}  {a['trend']}"
        )
    print("=" * 105)


if __name__ == "__main__":
    main()
