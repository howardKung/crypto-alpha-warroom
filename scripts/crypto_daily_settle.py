#!/usr/bin/env python3
"""
Division 3: Crypto Alpha Paper Trading Desk (NT$1,000,000)
0-Quota Automated 24/7 Mark-to-Market Settlement, Stop-Loss/Take-Profit,
Conditional Order Execution & Daily Markdown Report Generator.
"""

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TWT = timezone(timedelta(hours=8))
REPO_ROOT = Path(__file__).resolve().parent.parent
PORTFOLIO_PATH = REPO_ROOT / "crypto_portfolio.json"
MARKET_PATH = REPO_ROOT / "crypto_market.json"
REPORTS_DIR = REPO_ROOT / "daily-reports"
SPOT_FEE_RATE = 0.001  # 0.1% standard spot maker/taker fee


def refresh_market() -> dict:
    script = REPO_ROOT / "scripts" / "fetch_crypto_market.py"
    subprocess.run([sys.executable, str(script)], check=True)
    return json.loads(MARKET_PATH.read_text(encoding="utf-8"))


def settle():
    now_twt = datetime.now(TWT)
    today_str = now_twt.strftime("%Y-%m-%d")
    now_label = now_twt.strftime("%Y-%m-%d %H:%M:%S (台灣時間)")

    market = refresh_market()
    fx = float(market["fxUsdTwd"])
    price_map = {a["symbol"]: a for a in market.get("assets", [])}

    if not PORTFOLIO_PATH.exists():
        print("[ERROR] crypto_portfolio.json not found.")
        sys.exit(1)

    pf = json.loads(PORTFOLIO_PATH.read_text(encoding="utf-8"))
    cash_twd = float(pf["summary"]["cashTwd"])
    realized_pnl_twd = float(pf["summary"].get("realizedPnlTwd", 0))
    total_fees_twd = float(pf["summary"].get("totalFeesPaidTwd", 0))
    win_count = int(pf["summary"].get("winCount", 0))
    loss_count = int(pf["summary"].get("lossCount", 0))

    events = []
    remaining_positions = []
    cooldowns = pf.setdefault("stopLossCooldowns", {})

    # Prune expired cooldowns
    active_cooldowns = {}
    for k, until_iso in cooldowns.items():
        try:
            if datetime.fromisoformat(until_iso) > now_twt:
                active_cooldowns[k] = until_iso
        except Exception:
            pass
    cooldowns = active_cooldowns
    pf["stopLossCooldowns"] = cooldowns

    # 1. Mark-to-market & Check Stop-Loss / Take-Profit
    for pos in pf.get("positions", []):
        sym = pos["symbol"]
        m = price_map.get(sym)
        cur_usd = float(m["priceUsd"]) if m else float(pos["currentPriceUsd"])
        qty = float(pos["quantity"])
        cost_twd = float(pos["costBasisTwd"])
        gross_twd = qty * cur_usd * fx

        stop_usd = pos.get("stopLossUsd")
        target_usd = pos.get("targetPriceUsd")

        triggered_action = None
        if stop_usd is not None and cur_usd <= float(stop_usd):
            triggered_action = "STOP_LOSS"
        elif target_usd is not None and cur_usd >= float(target_usd):
            triggered_action = "TAKE_PROFIT"

        if triggered_action:
            fee_twd = round(gross_twd * SPOT_FEE_RATE)
            net_proceeds_twd = round(gross_twd - fee_twd)
            pnl_twd = round(net_proceeds_twd - cost_twd)
            pnl_pct = round(pnl_twd / cost_twd * 100, 2) if cost_twd else 0.0

            cash_twd += net_proceeds_twd
            realized_pnl_twd += pnl_twd
            total_fees_twd += fee_twd
            if pnl_twd >= 0:
                win_count += 1
            else:
                loss_count += 1

            if triggered_action == "STOP_LOSS":
                cooldowns[sym] = (now_twt + timedelta(hours=4)).isoformat()

            emoji = "🛑【強制停損】" if triggered_action == "STOP_LOSS" else "🎯【停利出場】"
            msg = f"{emoji} 賣出 {sym} ({pos['name']}) {qty:.6g} 顆 @ ${cur_usd:,.4g}｜淨回款 NT${net_proceeds_twd:,}｜已實現損益 {pnl_twd:+,} ({pnl_pct:+.2f}%)"
            events.append(msg)
            pf.setdefault("trades", []).insert(0, {
                "date": today_str,
                "time": now_twt.strftime("%H:%M TWT"),
                "action": triggered_action,
                "symbol": sym,
                "name": pos["name"],
                "quantity": qty,
                "priceUsd": cur_usd,
                "fxUsdTwd": fx,
                "feeTwd": fee_twd,
                "amountTwd": net_proceeds_twd,
                "realizedPnlTwd": pnl_twd,
                "note": msg,
            })
        else:
            mv_usd = round(qty * cur_usd, 2)
            mv_twd = round(gross_twd)
            upnl_twd = round(mv_twd - cost_twd)
            upnl_pct = round(upnl_twd / cost_twd * 100, 2) if cost_twd else 0.0
            pos["currentPriceUsd"] = cur_usd
            pos["marketValueUsd"] = mv_usd
            pos["marketValueTwd"] = mv_twd
            pos["unrealizedPnlTwd"] = upnl_twd
            pos["unrealizedPnlPct"] = upnl_pct
            pos["change24hPct"] = m["change24hPct"] if m else pos.get("change24hPct", 0.0)
            remaining_positions.append(pos)

    # 2. Check Conditional Pending Orders (respecting 4h stop-loss cooldown & Boss-approved 2026-12-23 CRO entry filters)
    fng_val_now = (market.get("fearGreed") or {}).get("value")
    stable_30d_now = (market.get("stablecoins") or {}).get("change30dPct")
    defensive_regime = (
        (fng_val_now is not None and float(fng_val_now) <= 10.0)
        or (stable_30d_now is not None and float(stable_30d_now) < 0.0)
    )

    remaining_orders = []
    for order in pf.get("pendingOrders", []):
        sym = order["symbol"]
        m = price_map.get(sym)
        if not m:
            remaining_orders.append(order)
            continue

        cur_usd = float(m["priceUsd"])
        ma20 = float(m.get("ma20") or 0.0)
        vol_ratio = float(m.get("volRatio20d") or 0.0)
        funding_apr = float(m.get("fundingAprPct") or 0.0)
        trig = float(order["triggerPriceUsd"])
        otype = order.get("orderType", "LIMIT_BUY")
        alloc_twd = float(order["allocationTwd"])

        in_cooldown = (otype == "LIMIT_BUY" and sym in cooldowns)
        hit = (otype == "LIMIT_BUY" and cur_usd <= trig) or (otype == "BREAKOUT_BUY" and cur_usd >= trig)

        cro_block_reason = ""
        if hit:
            if otype == "LIMIT_BUY" and defensive_regime and ma20 > 0 and cur_usd < ma20:
                cro_block_reason = f"恐慌/穩定幣失血期禁未站穩20MA(${ma20:,.4g})左側開新倉"
            elif otype == "BREAKOUT_BUY":
                reasons = []
                if ma20 > 0 and cur_usd < ma20:
                    reasons.append(f"未站穩20MA(${ma20:,.4g})")
                if vol_ratio < 0.85:
                    reasons.append(f"縮量volRatio={vol_ratio:.2f}x<0.85x")
                if funding_apr >= 10.0:
                    reasons.append(f"資費擁擠{funding_apr:+.1f}%APR>=+10%")
                if reasons:
                    cro_block_reason = "CRO突破濾網擋單：" + "、".join(reasons)

        if hit and not in_cooldown and not cro_block_reason and cash_twd >= alloc_twd:
            fee_twd = round(alloc_twd * SPOT_FEE_RATE)
            net_invest_twd = alloc_twd - fee_twd
            qty = round(net_invest_twd / (cur_usd * fx), 6)
            cash_twd -= alloc_twd
            total_fees_twd += fee_twd

            new_pos = {
                "id": f"CPOS-{today_str}-{sym}",
                "symbol": sym,
                "name": order["name"],
                "sector": order.get("sector", m.get("sector", "條件單觸發")),
                "entryDate": today_str,
                "quantity": qty,
                "entryPriceUsd": cur_usd,
                "currentPriceUsd": cur_usd,
                "fxRateAtEntry": fx,
                "costBasisTwd": round(alloc_twd),
                "marketValueUsd": round(qty * cur_usd, 2),
                "marketValueTwd": round(net_invest_twd),
                "unrealizedPnlTwd": -fee_twd,
                "unrealizedPnlPct": round(-fee_twd / alloc_twd * 100, 2),
                "change24hPct": m.get("change24hPct", 0.0),
                "targetPriceUsd": order["targetPriceUsd"],
                "expectedReturnPct": round((float(order["targetPriceUsd"]) - cur_usd) / cur_usd * 100, 2),
                "stopLossUsd": order["stopLossUsd"],
                "riskRewardRatio": round(
                    (float(order["targetPriceUsd"]) - cur_usd) / max(cur_usd - float(order["stopLossUsd"]), 1e-9), 2
                ),
                "thesis": order.get("thesis", "條件單自動觸發成交"),
                "status": "OPEN",
            }
            remaining_positions.append(new_pos)
            label = "⚡【限價低接成交】" if otype == "LIMIT_BUY" else "🚀【右側突破成交】"
            msg = f"{label} 買進 {sym} ({order['name']}) {qty:.6g} 顆 @ ${cur_usd:,.4g}（投入 NT${round(alloc_twd):,}，手續費 NT${fee_twd:,}）"
            events.append(msg)
            pf.setdefault("trades", []).insert(0, {
                "date": today_str,
                "time": now_twt.strftime("%H:%M TWT"),
                "action": "BUY",
                "symbol": sym,
                "name": order["name"],
                "quantity": qty,
                "priceUsd": cur_usd,
                "fxUsdTwd": fx,
                "feeTwd": fee_twd,
                "amountTwd": round(alloc_twd),
                "realizedPnlTwd": 0,
                "note": msg,
            })
        else:
            order["currentPriceUsd"] = cur_usd
            order["distancePct"] = round((trig - cur_usd) / cur_usd * 100, 2)
            if cro_block_reason:
                order["lastBlockedReason"] = cro_block_reason
                events.append(f"🛡️【{sym} 觸價遭濾網攔截】現價 ${cur_usd:,.4g}｜{cro_block_reason}")
            else:
                order.pop("lastBlockedReason", None)
            remaining_orders.append(order)

    pf["positions"] = remaining_positions
    pf["pendingOrders"] = remaining_orders

    # 3. Recompute Portfolio Summary & Benchmark vs BTC Buy & Hold
    init_cap = float(pf.get("initialCapitalTwd", 1000000))
    mv_total_twd = round(sum(float(p["marketValueTwd"]) for p in remaining_positions))
    unrealized_total_twd = round(sum(float(p["unrealizedPnlTwd"]) for p in remaining_positions))
    cash_twd = round(cash_twd)
    nav_twd = cash_twd + mv_total_twd
    total_ret_twd = nav_twd - round(init_cap)
    total_ret_pct = round(total_ret_twd / init_cap * 100, 2)

    btc_cur = float(price_map["BTC"]["priceUsd"]) if "BTC" in price_map else pf["benchmarks"]["btcBasePriceUsd"]
    btc_qty = float(pf["benchmarks"]["btcInitQty"])
    btc_nav_twd = round(btc_qty * btc_cur * fx)
    btc_ret_pct = round((btc_nav_twd - init_cap) / init_cap * 100, 2)
    alpha_vs_btc = round(total_ret_pct - btc_ret_pct, 2)

    invested_pct = round(mv_total_twd / nav_twd * 100, 1) if nav_twd else 0.0
    cash_pct = round(100.0 - invested_pct, 1)

    fng = market.get("fearGreed", {})
    glob = market.get("global", {})
    regime_str = (
        f"Fear & Greed {fng.get('value')} ({fng.get('classification')}) × "
        f"BTC ${btc_cur:,.0f} (BTC.D {glob.get('btcDominancePct')}%) · "
        f"{'防禦分批建倉期' if (fng.get('value') or 50) <= 25 else '波段巡航期'}"
    )

    pf["lastUpdated"] = now_label
    pf["fxUsdTwd"] = fx
    pf["summary"] = {
        "navTwd": nav_twd,
        "cashTwd": cash_twd,
        "marketValueTwd": mv_total_twd,
        "totalReturnTwd": total_ret_twd,
        "totalReturnPct": total_ret_pct,
        "btcBenchNavTwd": btc_nav_twd,
        "btcBenchReturnPct": btc_ret_pct,
        "alphaVsBtcPct": alpha_vs_btc,
        "realizedPnlTwd": round(realized_pnl_twd),
        "unrealizedPnlTwd": unrealized_total_twd,
        "totalFeesPaidTwd": round(total_fees_twd),
        "investedRatioPct": invested_pct,
        "cashRatioPct": cash_pct,
        "winCount": win_count,
        "lossCount": loss_count,
        "marketRegime": regime_str,
    }

    # Update navHistory (1 entry per day, overwrite today's latest)
    hist = pf.setdefault("navHistory", [])
    entry = {
        "date": today_str,
        "navTwd": nav_twd,
        "returnPct": total_ret_pct,
        "btcBenchNavTwd": btc_nav_twd,
        "btcBenchReturnPct": btc_ret_pct,
        "fearGreed": fng.get("value"),
        "btcPriceUsd": round(btc_cur, 2),
    }
    if hist and hist[-1].get("date") == today_str:
        hist[-1] = entry
    else:
        hist.append(entry)

    PORTFOLIO_PATH.write_text(json.dumps(pf, ensure_ascii=False, indent=2), encoding="utf-8")

    # 4. Generate Daily Report Markdown
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_lines = [
        f"# 🪙 第三事業部：百萬加密模擬基金結算日報（{today_str}）",
        "",
        f"- **結算時間**：{now_label}",
        f"- **即時匯率**：`USD/TWD = {fx}`｜**BTC 即時價**：`${btc_cur:,.2f}`｜**Fear & Greed**：`{fng.get('value')} ({fng.get('classification')})`",
        f"- **總淨值 (NAV)**：**NT${nav_twd:,}**（累計損益 `{total_ret_twd:+,}` / `{total_ret_pct:+.2f}%`）",
        f"- **基準對照 (100萬全買 BTC)**：NT${btc_nav_twd:,}（`{btc_ret_pct:+.2f}%`）｜🏆 **超額報酬 Alpha vs BTC**：`{alpha_vs_btc:+.2f}%`",
        f"- **資金水位**：持倉 `NT${mv_total_twd:,}`（`{invested_pct}%`）｜USDT/TWD 防爆現金 `NT${cash_twd:,}`（`{cash_pct}%`）",
        "",
        "## ⚡ 本次觸發事件",
    ]
    if events:
        for ev in events:
            report_lines.append(f"- {ev}")
    else:
        report_lines.append("- 本次結算無觸發停損、停利或條件掛單，全數持倉嚴守風控續抱中。")

    report_lines.extend([
        "",
        "## 📊 當前現貨持倉明細",
        "| 幣種 | 板塊 | 數量 | 進場價(USD) | 現價(USD) | 24h% | 市值(TWD) | 未實現損益(TWD / %) | 停損價 | 目標價 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for p in remaining_positions:
        report_lines.append(
            f"| **{p['symbol']}** ({p['name']}) | {p['sector']} | {p['quantity']:.5g} | "
            f"${p['entryPriceUsd']:,.4g} | ${p['currentPriceUsd']:,.4g} | {p.get('change24hPct', 0):+.2f}% | "
            f"NT${p['marketValueTwd']:,} | {p['unrealizedPnlTwd']:+,} ({p['unrealizedPnlPct']:+.2f}%) | "
            f"${p['stopLossUsd']:,.4g} | ${p['targetPriceUsd']:,.4g} |"
        )

    if remaining_orders:
        report_lines.extend([
            "",
            "## 🎯 待觸發條件掛單",
            "| 幣種 | 類型 | 觸發價(USD) | 現價(USD) | 距觸發% | 預計投入(TWD) | 停損價 | 目標價 |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ])
        for o in remaining_orders:
            report_lines.append(
                f"| **{o['symbol']}** | {o['orderType']} | ${o['triggerPriceUsd']:,.4g} | "
                f"${o.get('currentPriceUsd', 0):,.4g} | {o.get('distancePct', 0):+.2f}% | "
                f"NT${o['allocationTwd']:,} | ${o['stopLossUsd']:,.4g} | ${o['targetPriceUsd']:,.4g} |"
            )

    md_text = "\n".join(report_lines) + "\n"
    (REPORTS_DIR / f"{today_str}.md").write_text(md_text, encoding="utf-8")

    # Mirror to idea-team if present
    idea_crypto = Path("/home/antigravity/idea-team/crypto-division")
    if idea_crypto.exists():
        (idea_crypto / "crypto_portfolio.json").write_text(
            json.dumps(pf, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (idea_crypto / "daily-reports").mkdir(parents=True, exist_ok=True)
        (idea_crypto / "daily-reports" / f"{today_str}.md").write_text(md_text, encoding="utf-8")

    print(f"[SETTLED] NAV: NT${nav_twd:,} ({total_ret_pct:+.2f}%) | Alpha vs BTC: {alpha_vs_btc:+.2f}% | Cash: NT${cash_twd:,} ({cash_pct}%)")


if __name__ == "__main__":
    settle()
