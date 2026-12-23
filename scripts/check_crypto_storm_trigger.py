#!/usr/bin/env python3
"""
Division 3: Crypto Alpha — 0-Quota Storm & Breakout Sensor (`check_crypto_storm_trigger.py`).
Modeled on Division 2's reviewed `check_storm_trigger.py`, customized for 24/7 Crypto market mechanics:

7 Crypto-Native Event Categories (0 AI quota to monitor):
  1. CRYPTO_CRASH        : BTC 24h <= -7.0%, ETH 24h <= -9.0%, or Global Crypto MCap 24h <= -8.0%
  2. STABLECOIN_FLOW     : Stablecoin 7d supply change <= -1.5% (liquidity drain) OR >= +1.5% (fresh inflow)
  3. FNG_EXTREME         : Fear & Greed <= 10 (capitulation zone) OR >= 80 (euphoria take-profit zone)
  4. FUNDING_SQUEEZE     : BTC/ETH/SOL perpetual funding APR >= +45% (overheated longs) OR <= -20% (short squeeze)
  5. CRYPTO_PORTFOLIO    : Paper Fund total drawdown <= -5.0% OR any open position within 2.5% of stopLossUsd
  6. CRYPTO_NEWS_EVENT   : >= 2 distinct headlines in `news_feed.json` (`cryptoIntel`) matching hack/depeg/SEC/ETF/liquidation
  7. CRYPTO_BREAKOUT     : Anti-FOMO Right-Side Breakout — asset (excl. PAXG) above 20MA & 50MA,
                           24h >= +5.0%, volRatio20d >= 1.5x, AND biasMa20Pct <= +15.0% (or BTC reclaiming 20MA with vol >= 1.3x)

Anti-Nag Cooldown Protection:
  - Global Cooldown     : 24 hours minimum between ANY two auto AI crypto re-audits
  - Per-Category Lock   : 72 hours per identical category key so persistent F&G=6 or static levels never spam daily!
"""

import argparse
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TZ_TW = timezone(timedelta(hours=8))
DEFAULT_STATE_FILE = Path.home() / "alpha-cron" / ".crypto_storm_state.json"
NEWS_RAW_URL = "https://raw.githubusercontent.com/howardKung/alpha-stock-warroom/main/news_feed.json"

GLOBAL_COOLDOWN_SEC = 24 * 3600
CATEGORY_COOLDOWN_SEC = 72 * 3600

CRYPTO_EVENT_PATTERNS = [
    r"駭客|被盜|漏洞|脫鉤|暴雷|破產|擠兌|停提|清算|爆倉|強制平倉",
    r"現貨\s*ETF|比特幣\s*ETF|以太幣\s*ETF|SEC|監管|禁令|降息|降準",
    r"\b(hack|hacked|exploit|depeg|insolvent|bankrupt|liquidation|sec\s+su|etf\s+inflow|etf\s+outflow)\b",
]
CRYPTO_EVENT_RE = re.compile("|".join(CRYPTO_EVENT_PATTERNS), re.IGNORECASE)


def load_json_safe(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_crypto_news() -> list[dict]:
    # Try sibling repo first (fast & local on VPS workspace), then GitHub raw fallback
    candidates = [
        ROOT.parent / "alpha-stock-warroom" / "news_feed.json",
        Path("/home/antigravity/howardKung/alpha-stock-warroom/news_feed.json"),
    ]
    data = {}
    for p in candidates:
        if p.exists():
            data = load_json_safe(p)
            if data:
                break
    if not data:
        try:
            req = urllib.request.Request(NEWS_RAW_URL, headers={"User-Agent": "Antigravity-CryptoSensor/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
        except Exception:
            data = {}
    sec = data.get("sections") or {}
    return list(sec.get("cryptoIntel") or sec.get("twTrendingCrypto") or [])


def evaluate_crypto_conditions(now_tw: datetime) -> tuple[list[tuple[str, str]], dict]:
    mk = load_json_safe(ROOT / "crypto_market.json")
    pf = load_json_safe(ROOT / "crypto_portfolio.json")
    news_items = load_crypto_news()

    hits: list[tuple[str, str]] = []
    assets = mk.get("assets") or []
    asset_map = {a.get("symbol"): a for a in assets}
    glob = mk.get("global") or {}
    fng = mk.get("fearGreed") or {}
    stables = mk.get("stablecoins") or {}

    btc = asset_map.get("BTC") or {}
    eth = asset_map.get("ETH") or {}
    sol = asset_map.get("SOL") or {}

    tele = {
        "marketUpdatedAt": mk.get("updatedAt", "--"),
        "btcPrice": btc.get("priceUsd"),
        "btcChg24h": btc.get("change24hPct"),
        "ethChg24h": eth.get("change24hPct"),
        "mcapChg24h": glob.get("marketCapChange24hPct"),
        "fng": fng.get("value"),
        "stable7d": stables.get("change7dPct"),
        "cryptoNewsCount": len(news_items),
    }

    # 1. Macro Crypto Crash / Liquidation Cascade
    crash_notes = []
    if btc.get("change24hPct") is not None and float(btc["change24hPct"]) <= -7.0:
        crash_notes.append(f"BTC 24h {float(btc['change24hPct']):+.1f}%")
    if eth.get("change24hPct") is not None and float(eth["change24hPct"]) <= -9.0:
        crash_notes.append(f"ETH 24h {float(eth['change24hPct']):+.1f}%")
    if glob.get("marketCapChange24hPct") is not None and float(glob["marketCapChange24hPct"]) <= -8.0:
        crash_notes.append(f"總市值 24h {float(glob['marketCapChange24hPct']):+.1f}%")
    if crash_notes:
        hits.append(("CRYPTO_CRASH", f"加密大盤急殺清算({', '.join(crash_notes)})"))

    # 2. Stablecoin On-Chain Liquidity Shift (7d >= +/-1.5%)
    s7 = stables.get("change7dPct")
    if s7 is not None:
        s7f = float(s7)
        if s7f <= -1.5:
            hits.append(("STABLECOIN_DRAIN", f"穩定幣7日大失血({s7f:+.2f}%)"))
        elif s7f >= 1.5:
            hits.append(("STABLECOIN_INFLOW", f"穩定幣7日活水湧入({s7f:+.2f}%)"))

    # 3. Fear & Greed Extremes (<= 10 capitulation OR >= 80 euphoria)
    fng_val = fng.get("value")
    if fng_val is not None:
        fv = int(fng_val)
        if fv <= 10:
            hits.append(("FNG_CAPITULATION", f"極度恐慌抄底監控區(F&G={fv})"))
        elif fv >= 80:
            hits.append(("FNG_EUPHORIA", f"極度貪婪停利警戒(F&G={fv})"))

    # 4. Perpetual Funding Rate Extreme Squeeze (BTC/ETH/SOL)
    hot_fund = []
    neg_fund = []
    for sym, a in (("BTC", btc), ("ETH", eth), ("SOL", sol)):
        apr = a.get("fundingAprPct")
        if apr is None:
            continue
        aprf = float(apr)
        if aprf >= 45.0:
            hot_fund.append(f"{sym} {aprf:+.0f}%APR")
        elif aprf <= -20.0:
            neg_fund.append(f"{sym} {aprf:+.0f}%APR")
    if hot_fund:
        hits.append(("FUNDING_OVERHEAT", f"永續合約多頭過熱防插針({', '.join(hot_fund)})"))
    if neg_fund:
        hits.append(("FUNDING_SQUEEZE", f"永續合約極端負費率軋空前兆({', '.join(neg_fund)})"))

    # 5. Division 3 Paper Portfolio Risk Breach
    s = pf.get("summary") or {}
    tot_ret = float(s.get("totalReturnPct") or 0.0)
    if tot_ret <= -5.0:
        hits.append(("CRYPTO_PF_DD", f"三部模擬倉累計回撤警戒({tot_ret:+.2f}%)"))

    near_stops = []
    for p in pf.get("positions") or []:
        px = float(p.get("currentPriceUsd") or 0)
        sl = float(p.get("stopLossUsd") or 0)
        if px > 0 and sl > 0:
            dist = ((px - sl) / px) * 100.0
            if dist <= 2.5:
                near_stops.append(f"{p['symbol']}@${px:,.2f}(距停損${sl:,.2f}僅{dist:+.1f}%)")
    if near_stops:
        hits.append(("CRYPTO_POS_STOP", f"三部持倉逼近停損死線({', '.join(near_stops[:3])})"))

    # 6. Crypto Black-Swan / Catalyst News Resonance (>= 2 distinct headlines)
    matched_news = []
    for it in news_items:
        title = str(it.get("title") or "").strip()
        if title and title not in matched_news and CRYPTO_EVENT_RE.search(title):
            matched_news.append(title)
    tele["matchedCryptoNews"] = len(matched_news)
    if len(matched_news) >= 2:
        hits.append(("CRYPTO_NEWS_EVENT", f"加密重大新聞催化/風險({len(matched_news)}則: {matched_news[0][:26]}...)"))

    # 7. Anti-FOMO Right-Side Crypto Breakout (Above 20MA & 50MA, 24h >= +5%, vol >= 1.5x, 20MA bias <= 15%, funding < +10% APR)
    breakouts = []
    for a in assets:
        sym = str(a.get("symbol") or "")
        if sym in ("PAXG", "USDT", "USDC"):
            continue
        px = float(a.get("priceUsd") or 0)
        ma20 = float(a.get("ma20") or 0)
        ma50 = float(a.get("ma50") or 0)
        chg24 = float(a.get("change24hPct") or 0)
        volr = float(a.get("volRatio20d") or 0)
        bias20 = float(a.get("biasMa20Pct") or 0)
        funding_apr = float(a.get("fundingAprPct") or 0)
        if funding_apr >= 10.0:
            continue
        if sym == "BTC" and ma20 > 0 and px >= ma20 and chg24 >= 3.5 and volr >= 1.3 and bias20 <= 12.0:
            breakouts.append(f"BTC收復月線@${px:,.0f}({chg24:+.1f}%,量{volr:.1f}x)")
        elif ma20 > 0 and ma50 > 0 and px >= ma20 and px >= ma50 and chg24 >= 5.0 and volr >= 1.5 and bias20 <= 15.0:
            breakouts.append(f"{sym}@${px:g}({chg24:+.1f}%,量{volr:.1f}x,乖離+{bias20:.1f}%)")
    if breakouts:
        hits.append(("CRYPTO_BREAKOUT", f"加密右側健康突破({', '.join(breakouts[:3])})"))

    return hits, tele


def main() -> int:
    parser = argparse.ArgumentParser(description="Division 3 Crypto 0-Quota Storm & Breakout Sensor")
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    now_tw = datetime.now(TZ_TW)
    now_epoch = int(time.time())
    state_path = Path(args.state_file)
    state = load_json_safe(state_path)
    last_global = int(state.get("lastGlobalEpoch") or 0)
    cat_epochs: dict = state.get("categoryEpochs") or {}

    hits, tele = evaluate_crypto_conditions(now_tw)

    if args.dry_run:
        print(
            f"[CRYPTO-SENSOR-DRY-RUN] now={now_tw.strftime('%Y-%m-%d %H:%M TWT')} "
            f"mkTime={tele['marketUpdatedAt']} BTC={tele['btcPrice']}({tele['btcChg24h']}%) "
            f"MCap24h={tele['mcapChg24h']}% F&G={tele['fng']} Stable7d={tele['stable7d']}% "
            f"News={tele['cryptoNewsCount']}(matched={tele['matchedCryptoNews']})"
        )
        if hits:
            print("  MATCHED:", " | ".join(f"[{k}] {d}" for k, d in hits))
        else:
            print("  MATCHED: NONE (calm)")
        return 0

    if now_epoch - last_global < GLOBAL_COOLDOWN_SEC:
        return 0

    fresh_hits = [
        (k, d) for k, d in hits
        if (now_epoch - int(cat_epochs.get(k) or 0)) >= CATEGORY_COOLDOWN_SEC
    ]
    if not fresh_hits:
        return 0

    state["lastGlobalEpoch"] = now_epoch
    state["lastTriggeredAt"] = now_tw.strftime("%Y-%m-%d %H:%M:%S TWT")
    for k, _ in fresh_hits:
        cat_epochs[k] = now_epoch
    state["categoryEpochs"] = cat_epochs
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(" | ".join(d for _, d in fresh_hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
