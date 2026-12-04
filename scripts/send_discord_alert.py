#!/usr/bin/env python3
"""
Division 3: Crypto Alpha Warroom -> Discord Webhook Dispatcher (0-Quota)
- Sends instant alerts whenever a new trade (BUY / STOP_LOSS / TAKE_PROFIT) executes.
- Sends scheduled daily summary briefs at 08:00 & 20:00 TWT (no spam on routine 20m ticks).
- Supports `--force` for immediate manual verification.
"""

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

TWT = timezone(timedelta(hours=8))
REPO_ROOT = Path(__file__).resolve().parent.parent
PORTFOLIO_PATH = REPO_ROOT / "crypto_portfolio.json"
MARKET_PATH = REPO_ROOT / "crypto_market.json"
STATE_PATH = REPO_ROOT / "discord_dispatch_state.json"
WARROOM_URL = "https://howardkung.github.io/crypto-alpha-warroom/"


def trade_key(t: dict) -> str:
    return f"{t.get('date')}|{t.get('time')}|{t.get('action')}|{t.get('symbol')}|{t.get('amountTwd')}"


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"notifiedTradeKeys": [], "lastScheduledSlot": ""}


def save_state(st: dict) -> None:
    st["notifiedTradeKeys"] = st.get("notifiedTradeKeys", [])[-50:]
    STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def post_discord(webhook_url: str, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Antigravity-Crypto-Div3/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        if resp.status not in (200, 204):
            raise RuntimeError(f"Discord HTTP {resp.status}")


def build_embed(pf: dict, mk: dict, title: str, new_trades: list[dict], color: int) -> dict:
    s = pf["summary"]
    fng = mk.get("fearGreed", {})
    glob = mk.get("global", {})
    btc_asset = next((a for a in mk.get("assets", []) if a["symbol"] == "BTC"), {})

    fields = [
        {
            "name": "💰 總淨值 (NAV)",
            "value": f"**NT${s['navTwd']:,}** (`{s['totalReturnTwd']:+,}` / `{s['totalReturnPct']:+.2f}%`)",
            "inline": True,
        },
        {
            "name": "🏆 Alpha vs BTC",
            "value": f"**`{s['alphaVsBtcPct']:+.2f}%`** (BTC基準 `{s['btcBenchReturnPct']:+.2f}%`)",
            "inline": True,
        },
        {
            "name": "🛡️ 防爆現金",
            "value": f"**NT${s['cashTwd']:,}** (`{s['cashRatioPct']}%`)",
            "inline": True,
        },
        {
            "name": "📡 市場總覽",
            "value": (
                f"BTC `${btc_asset.get('priceUsd', 0):,.2f}` ({btc_asset.get('change24hPct', 0):+.2f}%)"
                f" · 恐慌指數 `{fng.get('value', '-')} ({fng.get('classification', '-')})`"
                f" · BTC.D `{glob.get('btcDominancePct', '-')}%`"
            ),
            "inline": False,
        },
    ]

    if new_trades:
        t_lines = [f"• {t.get('note', '')}" for t in new_trades[:5]]
        fields.append({"name": "⚡ 本次觸發成交", "value": "\n".join(t_lines), "inline": False})

    pos_lines = []
    for p in pf.get("positions", []):
        pos_lines.append(
            f"• **{p['symbol']}** `${p['currentPriceUsd']:,.4g}`｜"
            f"`{p['unrealizedPnlTwd']:+,}` (`{p['unrealizedPnlPct']:+.2f}%`)｜"
            f"損 `${p['stopLossUsd']:,.4g}` / 標 `${p['targetPriceUsd']:,.4g}`"
        )
    fields.append({
        "name": f"📊 現貨持倉 ({len(pf.get('positions', []))} 檔)",
        "value": "\n".join(pos_lines) or "無持倉",
        "inline": False,
    })

    ord_lines = []
    for o in pf.get("pendingOrders", []):
        tag = "⚡低接" if o["orderType"] == "LIMIT_BUY" else "🚀突破"
        ord_lines.append(
            f"• {tag} **{o['symbol']}** @ `${o['triggerPriceUsd']:,.4g}`"
            f" (現 `${o.get('currentPriceUsd', 0):,.4g}`, 距 `{o.get('distancePct', 0):+.2f}%`)"
            f" · NT${o['allocationTwd']:,}"
        )
    if ord_lines:
        fields.append({
            "name": f"🎯 待觸發條件單 ({len(ord_lines)} 檔)",
            "value": "\n".join(ord_lines),
            "inline": False,
        })

    has_sl = any(t.get("action") == "STOP_LOSS" for t in new_trades)
    avatar_base = "https://howardkung.github.io/alpha-stock-warroom/assets/avatars"
    username = "🚨 三部・加密毒舌風控官 CRO" if has_sl else "🪙 三部・加密百萬模擬操盤手"
    avatar_url = f"{avatar_base}/cro_guard.jpg" if has_sl else f"{avatar_base}/paper_trader.jpg"

    return {
        "username": username,
        "avatar_url": avatar_url,
        "embeds": [
            {
                "title": title,
                "url": WARROOM_URL,
                "color": color,
                "fields": fields,
                "footer": {"text": f"結算時間：{pf.get('lastUpdated')}｜24/7 每20分鐘 VPS 準點巡檢"},
            }
        ],
    }


def main() -> None:
    webhook_url = os.environ.get("DISCORD_WEBHOOK_DIV3", "").strip()
    if not webhook_url:
        print("[SKIP] DISCORD_WEBHOOK_DIV3 is not set.")
        return

    force = "--force" in sys.argv
    pf = json.loads(PORTFOLIO_PATH.read_text(encoding="utf-8"))
    mk = json.loads(MARKET_PATH.read_text(encoding="utf-8"))
    st = load_state()

    known_keys = set(st.get("notifiedTradeKeys", []))
    trades = pf.get("trades", [])
    new_trades = [t for t in trades if trade_key(t) not in known_keys]

    now_twt = datetime.now(TWT)
    today_str = now_twt.strftime("%Y-%m-%d")
    slot_key = ""
    if now_twt.hour == 8 and now_twt.minute < 25:
        slot_key = f"{today_str}-0800"
    elif now_twt.hour == 20 and now_twt.minute < 25:
        slot_key = f"{today_str}-2000"

    is_scheduled = bool(slot_key and st.get("lastScheduledSlot") != slot_key)

    # On very first run without --force, seed existing trades so we don't replay old history
    if not st.get("notifiedTradeKeys") and not force:
        st["notifiedTradeKeys"] = [trade_key(t) for t in trades]
        if not is_scheduled:
            save_state(st)
            print("[INIT] Seeded existing trade keys; waiting for next trade or 08:00/20:00 brief.")
            return
        new_trades = []

    if force:
        title = "🪙 第三事業部：加密戰情室 Discord 正式連線！"
        color = 0xA855F7
        payload = build_embed(pf, mk, title, [], color)
        post_discord(webhook_url, payload)
        st["notifiedTradeKeys"] = list({*known_keys, *(trade_key(t) for t in trades)})
        if slot_key:
            st["lastScheduledSlot"] = slot_key
        save_state(st)
        print("[OK] Sent forced Discord verification brief.")
        return

    if new_trades or is_scheduled:
        if new_trades:
            has_sl = any(t.get("action") == "STOP_LOSS" for t in new_trades)
            title = "🚨 加密三部觸價成交快報！" if not has_sl else "🛑 加密三部強制停損／成交快報！"
            color = 0xF43F5E if has_sl else 0x10B981
        else:
            ampm = "早報 (08:00)" if slot_key.endswith("0800") else "晚報 (20:00)"
            title = f"🪙 加密三部百萬模擬基金 · {ampm}"
            color = 0xA855F7

        payload = build_embed(pf, mk, title, new_trades, color)
        post_discord(webhook_url, payload)
        st["notifiedTradeKeys"] = list({*known_keys, *(trade_key(t) for t in trades)})
        if slot_key:
            st["lastScheduledSlot"] = slot_key
        save_state(st)
        print(f"[OK] Dispatched Discord alert (new_trades={len(new_trades)}, scheduled={is_scheduled}).")
    else:
        print("[SKIP] Routine 20m check: no new trades and outside 08:00/20:00 brief window.")


if __name__ == "__main__":
    main()
