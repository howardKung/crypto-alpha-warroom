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
HEDGE_SYMBOLS = {"PAXG"}
CORE_AND_HEDGE_SYMBOLS = {"BTC", "ETH", "PAXG"}
MIN_RR_REDLINE = 2.2
SL_COOLDOWN_HOURS = 72
WEEKLY_CIRCUIT_BREAKER_HOURS = 72
DEFENSIVE_ALT_EXPOSURE_CAP_PCT = 0.10  # 10% NAV max altcoin cost exposure in defensive regime


def parse_trade_dt(trade: dict) -> datetime | None:
    d_str = str(trade.get("date") or "")[:10]
    t_raw = str(trade.get("time") or "00:00").replace("TWT", "").strip()
    hhmm = t_raw[:5] if len(t_raw) >= 5 else "00:00"
    try:
        return datetime.strptime(f"{d_str} {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=TWT)
    except Exception:
        try:
            return datetime.strptime(d_str, "%Y-%m-%d").replace(tzinfo=TWT)
        except Exception:
            return None


def refresh_market() -> dict:
    script = REPO_ROOT / "scripts" / "fetch_crypto_market.py"
    subprocess.run([sys.executable, str(script)], check=True)
    return json.loads(MARKET_PATH.read_text(encoding="utf-8"))


def settle(
    dry_run: bool = False,
    market_override: dict | None = None,
    pf_override: dict | None = None,
    now_override: datetime | None = None,
) -> dict:
    now_twt = now_override or datetime.now(TWT)
    today_str = now_twt.strftime("%Y-%m-%d")
    now_label = now_twt.strftime("%Y-%m-%d %H:%M:%S (台灣時間)")

    market = market_override if market_override is not None else refresh_market()
    fx = float(market["fxUsdTwd"])
    price_map = {a["symbol"]: a for a in market.get("assets", [])}

    if pf_override is not None:
        pf = json.loads(json.dumps(pf_override))
    else:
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

    # 1. Mark-to-market & Check Stop-Loss / Take-Profit / Trailing Breakeven & Bear 50MA Partial TP
    for pos in pf.get("positions", []):
        sym = pos["symbol"]
        m = price_map.get(sym)
        cur_usd = float(m["priceUsd"]) if m else float(pos["currentPriceUsd"])
        ma50 = float(m.get("ma50") or 0.0) if m else 0.0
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
                cooldowns[sym] = (now_twt + timedelta(hours=SL_COOLDOWN_HOURS)).isoformat()

            emoji = "🛑【強制停損】" if triggered_action == "STOP_LOSS" else "🎯【停利出場】"
            msg = f"{emoji} 賣出 {sym} ({pos['name']}) {qty:.6g} 顆 @ ${cur_usd:,.4g}｜淨回款 NT${net_proceeds_twd:,}｜已實現損益 {pnl_twd:+,} ({pnl_pct:+.2f}%)"
            events.append(msg)
            trade_rec = {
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
            }
            pf.setdefault("trades", []).insert(0, trade_rec)
        else:
            # Non-HEDGE trailing breakeven (Stage 1) & bear 50MA partial take-profit 50% (Stage 2)
            if sym not in HEDGE_SYMBOLS:
                entry_usd = float(pos.get("entryPriceUsd") or cur_usd)
                cur_stop = float(stop_usd) if stop_usd is not None else 0.0
                if "initialStopLossUsd" not in pos and cur_stop > 0:
                    pos["initialStopLossUsd"] = cur_stop
                init_stop = float(pos.get("initialStopLossUsd") or cur_stop)
                trailing_stage = int(pos.get("trailingStage", 0))
                pos["trailingStage"] = trailing_stage

                unr_price_pct = (cur_usd - entry_usd) / entry_usd * 100.0 if entry_usd > 0 else 0.0
                one_r_usd = (entry_usd - init_stop) if (init_stop > 0 and init_stop < entry_usd) else 0.0
                r_mult = (cur_usd - entry_usd) / one_r_usd if one_r_usd > 0 else 0.0

                # Stage 1: >= +8.0% or >= 1.0R -> move stop up to breakeven (+0.3% fee buffer), never down
                if trailing_stage < 1 and (unr_price_pct >= 8.0 or (one_r_usd > 0 and r_mult >= 1.0)):
                    be_stop = max(cur_stop, round(entry_usd * 1.003, 4))
                    if be_stop > cur_stop:
                        pos["stopLossUsd"] = be_stop
                        cur_stop = be_stop
                    pos["trailingStage"] = 1
                    trailing_stage = 1
                    events.append(
                        f"🔒【Stage 1 保本鎖】{sym} 浮盈 {unr_price_pct:+.2f}%（{r_mult:.2f}R），停損上移至 ${cur_stop:,.4g}"
                    )

                # Stage 2: below 50MA & (hit ma50*0.98 with >= +5% gain OR unrealized >= +12.0%) -> sell 50%
                below_ma50 = ma50 > 0 and cur_usd < ma50
                hit_stage2 = below_ma50 and (
                    (cur_usd >= ma50 * 0.98 and unr_price_pct >= 5.0)
                    or unr_price_pct >= 12.0
                )
                if trailing_stage < 2 and hit_stage2:
                    sell_qty = round(qty * 0.5, 6)
                    rem_qty = round(qty - sell_qty, 6)
                    sell_cost_twd = round(cost_twd * 0.5)
                    rem_cost_twd = round(cost_twd - sell_cost_twd)
                    sell_gross_twd = sell_qty * cur_usd * fx
                    fee_twd = round(sell_gross_twd * SPOT_FEE_RATE)
                    net_proceeds_twd = round(sell_gross_twd - fee_twd)
                    pnl_twd = round(net_proceeds_twd - sell_cost_twd)
                    pnl_pct = round(pnl_twd / sell_cost_twd * 100, 2) if sell_cost_twd else 0.0

                    cash_twd += net_proceeds_twd
                    realized_pnl_twd += pnl_twd
                    total_fees_twd += fee_twd
                    if pnl_twd >= 0:
                        win_count += 1
                    else:
                        loss_count += 1

                    qty = rem_qty
                    cost_twd = rem_cost_twd
                    gross_twd = qty * cur_usd * fx
                    pos["quantity"] = qty
                    pos["costBasisTwd"] = cost_twd

                    lock_stop = max(cur_stop, round(entry_usd * 1.03, 4))
                    if lock_stop > cur_stop:
                        pos["stopLossUsd"] = lock_stop
                        cur_stop = lock_stop
                    pos["trailingStage"] = 2

                    msg = (
                        f"💰【Stage 2 熊市50MA分段停利50%】減倉 {sym} ({pos['name']}) {sell_qty:.6g} 顆 @ ${cur_usd:,.4g}｜"
                        f"淨回款 NT${net_proceeds_twd:,}｜已實現損益 {pnl_twd:+,} ({pnl_pct:+.2f}%)｜剩餘半倉停損上移至 ${cur_stop:,.4g}"
                    )
                    events.append(msg)
                    partial_rec = {
                        "date": today_str,
                        "time": now_twt.strftime("%H:%M TWT"),
                        "action": "PARTIAL_TAKE_PROFIT_50PCT",
                        "symbol": sym,
                        "name": pos["name"],
                        "quantity": sell_qty,
                        "priceUsd": cur_usd,
                        "fxUsdTwd": fx,
                        "feeTwd": fee_twd,
                        "amountTwd": net_proceeds_twd,
                        "realizedPnlTwd": pnl_twd,
                        "note": msg,
                    }
                    pf.setdefault("trades", []).insert(0, partial_rec)
                    pf.setdefault("closedTrades", []).insert(0, partial_rec)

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

    # 2. Check Conditional Pending Orders (72h bidirectional SL cooldown, 14d repeat SL 50MA gate, 7d weekly circuit breaker, bear gates & R/R >= 2.2 redline)
    fng_val_now = (market.get("fearGreed") or {}).get("value")
    stable_30d_now = (market.get("stablecoins") or {}).get("change30dPct")
    defensive_regime = (
        (fng_val_now is not None and float(fng_val_now) <= 15.0)
        or (stable_30d_now is not None and float(stable_30d_now) < 0.0)
    )

    # Scan recent STOP_LOSS trades for 72h cooldown sync, 14d per-symbol count, and 7d portfolio circuit breaker
    sl_14d_by_sym: dict[str, int] = {}
    sl_7d_dts: list[datetime] = []
    for tr in pf.get("trades", []):
        if str(tr.get("action") or "") != "STOP_LOSS":
            continue
        tr_dt = parse_trade_dt(tr)
        if not tr_dt:
            continue
        age_sec = (now_twt - tr_dt).total_seconds()
        if age_sec < 0:
            continue
        tr_sym = tr.get("symbol", "")
        if age_sec <= SL_COOLDOWN_HOURS * 3600 and tr_sym:
            cd_until = tr_dt + timedelta(hours=SL_COOLDOWN_HOURS)
            if cd_until > now_twt:
                prev_iso = cooldowns.get(tr_sym)
                if not prev_iso or cd_until > datetime.fromisoformat(prev_iso):
                    cooldowns[tr_sym] = cd_until.isoformat()
        if age_sec <= 14 * 86400 and tr_sym:
            sl_14d_by_sym[tr_sym] = sl_14d_by_sym.get(tr_sym, 0) + 1
        if age_sec <= 7 * 86400:
            sl_7d_dts.append(tr_dt)

    weekly_cb_until: datetime | None = None
    if len(sl_7d_dts) >= 2:
        latest_sl_dt = max(sl_7d_dts)
        cand_until = latest_sl_dt + timedelta(hours=WEEKLY_CIRCUIT_BREAKER_HOURS)
        if cand_until > now_twt:
            weekly_cb_until = cand_until
    pf["weeklyCircuitBreakerUntil"] = weekly_cb_until.isoformat() if weekly_cb_until else None

    btc_m = price_map.get("BTC") or {}
    btc_px_gate = float(btc_m.get("priceUsd") or 0.0)
    btc_ma20_gate = float(btc_m.get("ma20") or 0.0)
    btc_chg24_gate = float(btc_m.get("change24hPct") or 0.0)

    remaining_orders = []
    for order in pf.get("pendingOrders", []):
        sym = order["symbol"]
        m = price_map.get(sym)
        if not m:
            remaining_orders.append(order)
            continue

        cur_usd = float(m["priceUsd"])
        ma20 = float(m.get("ma20") or 0.0)
        ma50 = float(m.get("ma50") or 0.0)
        vol_ratio = float(m.get("volRatio20d") or 0.0)
        funding_apr = float(m.get("fundingAprPct") or 0.0)
        trig = float(order["triggerPriceUsd"])
        otype = order.get("orderType", "LIMIT_BUY")
        alloc_twd = float(order["allocationTwd"])
        ord_stop = float(order.get("stopLossUsd") or 0.0)
        ord_target = float(order.get("targetPriceUsd") or 0.0)

        # 72h bidirectional cooldown blocks BOTH LIMIT_BUY and BREAKOUT_BUY
        in_cooldown = sym in cooldowns
        hit = (otype == "LIMIT_BUY" and cur_usd <= trig) or (otype == "BREAKOUT_BUY" and cur_usd >= trig)

        cro_block_reasons: list[str] = []
        effective_alloc_twd = alloc_twd
        size_notes: list[str] = []

        if hit:
            # Firewall 1: Weekly portfolio circuit breaker (>=2 stop-losses in 7d -> 72h freeze)
            if weekly_cb_until is not None:
                cro_block_reasons.append(
                    f"週度連敗熔斷凍結中(近7日{len(sl_7d_dts)}筆停損，解除時間 {weekly_cb_until.strftime('%m-%d %H:%M TWT')})"
                )

            # Firewall 2: 72h bidirectional per-symbol stop-loss cooldown
            if in_cooldown:
                cro_block_reasons.append(f"單幣72h全向停損冷卻中(至 {cooldowns[sym][:16]})")

            # Firewall 3: >=2 stop-losses in 14d for same symbol requires price >= 50MA
            if sl_14d_by_sym.get(sym, 0) >= 2 and (ma50 <= 0 or cur_usd < ma50):
                cro_block_reasons.append(
                    f"近14日累計停損{sl_14d_by_sym[sym]}次，須站上50MA(${ma50:,.4g})始得再開倉"
                )

            # Entry regime filters
            if otype == "LIMIT_BUY" and defensive_regime and ma20 > 0 and cur_usd < ma20:
                cro_block_reasons.append(f"恐慌/穩定幣失血期禁未站穩20MA(${ma20:,.4g})左側開新倉")
            elif otype == "BREAKOUT_BUY":
                if ma20 > 0 and cur_usd < ma20:
                    cro_block_reasons.append(f"未站穩20MA(${ma20:,.4g})")
                if funding_apr >= 10.0:
                    cro_block_reasons.append(f"資費擁擠{funding_apr:+.1f}%APR>=+10%")

                if sym not in ("BTC", "PAXG"):
                    # Gate 1: BTC mother filter
                    if btc_m:
                        if btc_ma20_gate > 0 and btc_px_gate < btc_ma20_gate:
                            cro_block_reasons.append(
                                f"BTC母體未站穩20MA(${btc_px_gate:,.0f}<${btc_ma20_gate:,.0f})"
                            )
                        if btc_chg24_gate < -2.0:
                            cro_block_reasons.append(f"BTC 24h回撤{btc_chg24_gate:+.2f}%<-2.0%")
                    # Gate 2: Defensive regime tighter volume & 50MA half-sizing
                    min_vol = 1.25 if defensive_regime else 0.85
                    if vol_ratio < min_vol:
                        cro_block_reasons.append(f"縮量volRatio={vol_ratio:.2f}x<{min_vol:.2f}x")
                    if defensive_regime and ma50 > 0 and cur_usd < ma50:
                        effective_alloc_twd = round(effective_alloc_twd * 0.5)
                        size_notes.append(f"防禦期壓50MA(${ma50:,.4g})自動半倉")
                else:
                    if vol_ratio < 0.85:
                        cro_block_reasons.append(f"縮量volRatio={vol_ratio:.2f}x<0.85x")

            # Gate 3: Pre-execution real-time R/R >= 2.2 redline
            if ord_stop >= cur_usd or ord_target <= cur_usd:
                cro_block_reasons.append(
                    f"成交前R/R紅線擋單：現價${cur_usd:,.4g}異常(停損${ord_stop:,.4g}/目標${ord_target:,.4g})"
                )
            else:
                actual_rr = (ord_target - cur_usd) / max(1e-9, cur_usd - ord_stop)
                if actual_rr < MIN_RR_REDLINE:
                    cro_block_reasons.append(
                        f"成交前R/R紅線擋單：滑價後即時R/R={actual_rr:.2f}<{MIN_RR_REDLINE:.1f}"
                    )

            # Defensive altcoin total exposure hard cap <= 10% NAV
            if not cro_block_reasons and defensive_regime and sym not in CORE_AND_HEDGE_SYMBOLS:
                est_nav_twd = cash_twd + sum(float(p["marketValueTwd"]) for p in remaining_positions)
                max_alt_twd = est_nav_twd * DEFENSIVE_ALT_EXPOSURE_CAP_PCT
                cur_alt_cost_twd = sum(
                    float(p["costBasisTwd"]) for p in remaining_positions if p["symbol"] not in CORE_AND_HEDGE_SYMBOLS
                )
                avail_alt_twd = max(0.0, max_alt_twd - cur_alt_cost_twd)
                if avail_alt_twd < 5000:
                    cro_block_reasons.append(
                        f"防禦期山寨總曝險已達10%上限(現NT${cur_alt_cost_twd:,.0f}/上限NT${max_alt_twd:,.0f})"
                    )
                elif effective_alloc_twd > avail_alt_twd:
                    effective_alloc_twd = round(avail_alt_twd)
                    size_notes.append(f"防禦期山寨10%上限自動縮減至NT${effective_alloc_twd:,}")

        cro_block_reason = "；".join(cro_block_reasons)

        if hit and not cro_block_reason and effective_alloc_twd > 0 and cash_twd >= effective_alloc_twd:
            fee_twd = round(effective_alloc_twd * SPOT_FEE_RATE)
            net_invest_twd = effective_alloc_twd - fee_twd
            qty = round(net_invest_twd / (cur_usd * fx), 6)
            cash_twd -= effective_alloc_twd
            total_fees_twd += fee_twd

            actual_rr_exec = round(
                (ord_target - cur_usd) / max(cur_usd - ord_stop, 1e-9), 2
            )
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
                "costBasisTwd": round(effective_alloc_twd),
                "marketValueUsd": round(qty * cur_usd, 2),
                "marketValueTwd": round(net_invest_twd),
                "unrealizedPnlTwd": -fee_twd,
                "unrealizedPnlPct": round(-fee_twd / effective_alloc_twd * 100, 2),
                "change24hPct": m.get("change24hPct", 0.0),
                "targetPriceUsd": order["targetPriceUsd"],
                "expectedReturnPct": round((ord_target - cur_usd) / cur_usd * 100, 2),
                "stopLossUsd": order["stopLossUsd"],
                "initialStopLossUsd": order["stopLossUsd"],
                "trailingStage": 0,
                "riskRewardRatio": actual_rr_exec,
                "thesis": order.get("thesis", "條件單自動觸發成交"),
                "status": "OPEN",
            }
            remaining_positions.append(new_pos)
            label = "⚡【限價低接成交】" if otype == "LIMIT_BUY" else "🚀【右側突破成交】"
            note_suffix = f"｜{'、'.join(size_notes)}" if size_notes else ""
            msg = f"{label} 買進 {sym} ({order['name']}) {qty:.6g} 顆 @ ${cur_usd:,.4g}（投入 NT${round(effective_alloc_twd):,}，手續費 NT${fee_twd:,}，R/R={actual_rr_exec:.2f}{note_suffix}）"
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
                "amountTwd": round(effective_alloc_twd),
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

    # 3. Recompute Portfolio Summary, Hedge vs Active Crypto PnL Split & Benchmark vs BTC Buy & Hold
    init_cap = float(pf.get("initialCapitalTwd", 1000000))
    mv_total_twd = round(sum(float(p["marketValueTwd"]) for p in remaining_positions))
    unrealized_total_twd = round(sum(float(p["unrealizedPnlTwd"]) for p in remaining_positions))
    cash_twd = round(cash_twd)
    nav_twd = cash_twd + mv_total_twd
    total_ret_twd = nav_twd - round(init_cap)
    total_ret_pct = round(total_ret_twd / init_cap * 100, 2)

    hedge_realized_twd = sum(
        float(t.get("realizedPnlTwd") or 0) for t in pf.get("trades", []) if t.get("symbol") in HEDGE_SYMBOLS
    )
    hedge_unrealized_twd = sum(
        float(p.get("unrealizedPnlTwd") or 0) for p in remaining_positions if p.get("symbol") in HEDGE_SYMBOLS
    )
    hedge_pnl_twd = round(hedge_realized_twd + hedge_unrealized_twd)

    active_realized_twd = sum(
        float(t.get("realizedPnlTwd") or 0) for t in pf.get("trades", []) if t.get("symbol") not in HEDGE_SYMBOLS
    )
    active_unrealized_twd = sum(
        float(p.get("unrealizedPnlTwd") or 0) for p in remaining_positions if p.get("symbol") not in HEDGE_SYMBOLS
    )
    active_crypto_pnl_twd = round(active_realized_twd + active_unrealized_twd)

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
        "activeCryptoPnlTwd": active_crypto_pnl_twd,
        "hedgePnlTwd": hedge_pnl_twd,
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

    if dry_run:
        return {"portfolio": pf, "events": events}

    PORTFOLIO_PATH.write_text(json.dumps(pf, ensure_ascii=False, indent=2), encoding="utf-8")

    # 4. Generate Daily Report Markdown
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_lines = [
        f"# 🪙 第三事業部：百萬加密模擬基金結算日報（{today_str}）",
        "",
        f"- **結算時間**：{now_label}",
        f"- **即時匯率**：`USD/TWD = {fx}`｜**BTC 即時價**：`${btc_cur:,.2f}`｜**Fear & Greed**：`{fng.get('value')} ({fng.get('classification')})`",
        f"- **總淨值 (NAV)**：**NT${nav_twd:,}**（累計損益 `{total_ret_twd:+,}` / `{total_ret_pct:+.2f}%`）",
        f"- **避險/風險分帳**：純加密主動交易損益 `NT${active_crypto_pnl_twd:+,}`｜PAXG 黃金避險損益 `NT${hedge_pnl_twd:+,}`",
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

    print(
        f"[SETTLED] NAV: NT${nav_twd:,} ({total_ret_pct:+.2f}%) | ActiveCrypto: NT${active_crypto_pnl_twd:+,} | "
        f"Hedge: NT${hedge_pnl_twd:+,} | Alpha vs BTC: {alpha_vs_btc:+.2f}% | Cash: NT${cash_twd:,} ({cash_pct}%)"
    )
    return {"portfolio": pf, "events": events}


if __name__ == "__main__":
    settle()
