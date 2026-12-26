#!/usr/bin/env python3
"""
Cross-Division Strategy Calibrator — Division 3 (24/7 Crypto Spot Paper Desk).
Zero-Cost, Zero-AI-Quota Objective Post-Mortem & Rule Calibration Auditor (`crypto_calibration.py`).

Philosophy (Checks & Balances):
  - Does NOT execute trades, place orders, or auto-modify crypto strategy thresholds.
  - Compares recent crypto executions, stop-losses, pending breakout triggers, extreme funding signals,
    and cash-redline discipline against live 24/7 crypto market prices.
  - Logs objective accuracy metrics to `crypto_calibration_log.json` and `daily-reports/crypto-postmortem-YYYY-MM-DD.md`.
  - Escalates to Discord (#策略復盤校準官) only when:
      * A RED deviation occurs, OR
      * A YELLOW rule deviation repeats >= 2 times within 14 days (Rule Proposal opened), OR
      * >= 2 YELLOW warnings appear in one run, OR
      * `--mode weekly` (Sunday scorecard) or `--force-notify` is passed.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
PORTFOLIO_PATH = REPO_ROOT / "crypto_portfolio.json"
MARKET_PATH = REPO_ROOT / "crypto_market.json"
CAL_LOG_PATH = REPO_ROOT / "crypto_calibration_log.json"
REPORTS_DIR = REPO_ROOT / "daily-reports"

TZ_TW = ZoneInfo("Asia/Taipei")
AVATAR_URL = "https://howardkung.github.io/alpha-stock-warroom/assets/avatars/strategy_calibrator.jpg"
CRYPTO_WARROOM_URL = "https://howardkung.github.io/crypto-alpha-warroom/"

RULE_META = {
    "CRYPTO_STOP_WHIPSAW": {
        "name": "加密停損過窄遭插針洗盤",
        "targetFile": "crypto_portfolio.json / crypto_daily_settle.py",
        "suggestedObservation": "停損後迅速強彈回收，檢視該幣種停損幅度是否低於加密日內常見插針波動（建議防爆寬停損 8%~12% 或置於支撐外）。",
    },
    "CRYPTO_BAD_ENTRY": {
        "name": "新進場短期承壓／假突破或左側接刀",
        "targetFile": "crypto_portfolio.json / scripts/check_crypto_storm_trigger.py",
        "suggestedObservation": "進場 72 小時內明顯回撤，觀察是否於 F&G 極端恐慌未止跌前過早進場，或缺少 20MA 站穩確認。",
    },
    "CRYPTO_EARLY_TP": {
        "name": "加密停利過早／賣飛波段",
        "targetFile": "crypto_portfolio.json (targetPriceUsd)",
        "suggestedObservation": "停利後幣價續衝 >= 10%，評估對強勢幣是否改用分段停利與 20MA 追蹤。",
    },
    "CRYPTO_STALE_TRIGGER": {
        "name": "待命條件單觸發價偏離最新 20MA",
        "targetFile": "crypto_portfolio.json (pendingOrders)",
        "suggestedObservation": "突破觸發價與最新 20MA 偏離 >= 12%，建議於下輪三部 AI 重審重新對齊 MA20 右側突破位。",
    },
    "CRYPTO_NEG_FUNDING_FAIL": {
        "name": "極端負資費軋空訊號延遲或失靈",
        "targetFile": "scripts/check_crypto_storm_trigger.py / vps_crypto_reaudit.sh",
        "suggestedObservation": "負費率 <= -15% APR 標的非但未軋空反而續跌，確認是否處於現貨 ETF/鏈上拋壓主導的空頭趨勢。",
    },
    "CRYPTO_CASH_REDLINE_DRIFT": {
        "name": "極端恐慌期現金防線跌破警戒",
        "targetFile": "crypto_portfolio.json / crypto_daily_settle.py",
        "suggestedObservation": "F&G <= 15 時防爆現金跌破 35% 紅線，檢查條件單是否過多同時成交。",
    },
    "CRYPTO_WINRATE_DROUGHT": {
        "name": "已平倉勝率乾旱／連續停損警戒",
        "targetFile": "scripts/crypto_daily_settle.py / crypto_portfolio.json",
        "suggestedObservation": "累計已平倉 >= 3 筆且勝率 < 30%（或近 3 筆全敗），禁止評為 GREEN，應檢視熊市濾網、量能門檻與入場時機。",
    },
    "CRYPTO_SLIPPAGE_RR_BREACH": {
        "name": "新開倉實際成交價滑價跌破 R/R >= 2.2 紅線",
        "targetFile": "scripts/crypto_daily_settle.py / crypto_portfolio.json",
        "suggestedObservation": "實際成交價重算 R/R < 2.2，確認成交前即時 R/R 紅線擋單是否正常攔截。",
    },
}


def load_json_safe(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def parse_trade_dt(trade: dict) -> datetime | None:
    d_str = str(trade.get("date") or "")[:10]
    t_raw = str(trade.get("time") or "00:00").replace("TWT", "").strip()
    hhmm = t_raw[:5] if len(t_raw) >= 5 else "00:00"
    try:
        return datetime.strptime(f"{d_str} {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ_TW)
    except Exception:
        try:
            return datetime.strptime(d_str, "%Y-%m-%d").replace(tzinfo=TZ_TW)
        except Exception:
            return None


def parse_date_safe(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").replace(tzinfo=TZ_TW)
    except Exception:
        return None


def fmt_usd(v: float) -> str:
    if v >= 100:
        return f"${v:,.2f}"
    if v >= 1:
        return f"${v:,.3f}".rstrip("0").rstrip(".")
    return f"${v:,.4f}".rstrip("0").rstrip(".")


def init_cal_log() -> dict:
    return {
        "division": "div3",
        "roleName": "🧭 策略復盤校準官",
        "policy": "只客觀記帳與提出規則誤差觀察提案，絕不自動修改交易參數、槓桿鐵律或下單。",
        "updatedAt": "",
        "latestDate": "",
        "latestGrade": "GREEN",
        "rolling14d": {
            "runs": 0,
            "greenCount": 0,
            "yellowCount": 0,
            "redCount": 0,
            "ruleCounts": {},
        },
        "snapshots": [],
        "entries": [],
        "ruleProposals": [],
    }


def make_snapshot(pf: dict, mk: dict, today_str: str) -> dict:
    assets_snap = {}
    neg_funding_watch = []
    for a in mk.get("assets", []):
        sym = a.get("symbol")
        if not sym:
            continue
        f_apr = float(a.get("fundingAprPct") or 0.0)
        assets_snap[sym] = {
            "priceUsd": float(a.get("priceUsd") or 0.0),
            "ma20": float(a.get("ma20") or 0.0),
            "fundingAprPct": f_apr,
            "trend": a.get("trend", ""),
        }
        if f_apr <= -15.0:
            neg_funding_watch.append({
                "symbol": sym,
                "priceUsd": float(a.get("priceUsd") or 0.0),
                "fundingAprPct": f_apr,
            })

    summary = pf.get("summary") or {}
    return {
        "date": today_str,
        "navTwd": int(summary.get("navTwd") or 1000000),
        "alphaVsBtcPct": float(summary.get("alphaVsBtcPct") or 0.0),
        "fearGreed": int((mk.get("fearGreed") or {}).get("value") or 0),
        "assets": assets_snap,
        "negFundingWatch": neg_funding_watch,
    }


def evaluate_calibration(now_tw: datetime, pf: dict, mk: dict, cal_log: dict) -> tuple[dict, list[dict], list[dict], bool]:
    today_str = now_tw.strftime("%Y-%m-%d")
    asset_map = {a["symbol"]: a for a in mk.get("assets", []) if a.get("symbol")}
    pos_map = {p["symbol"]: p for p in pf.get("positions", []) if p.get("symbol")}

    findings: list[dict] = []
    good_calls: list[dict] = []
    seen_bad_entries: set[str] = set()

    # 1. Recent closed/open trades evaluation (within 7 days)
    for tr in pf.get("trades", []):
        tr_dt = parse_trade_dt(tr)
        if not tr_dt:
            continue
        age_hours = (now_tw - tr_dt).total_seconds() / 3600.0
        if age_hours < 0 or age_hours > 7 * 24:
            continue
        sym = tr.get("symbol", "")
        action = str(tr.get("action") or "")
        tr_px = float(tr.get("priceUsd") or 0.0)
        cur_asset = asset_map.get(sym)
        cur_px = float(cur_asset["priceUsd"]) if cur_asset else float((pos_map.get(sym) or {}).get("currentPriceUsd") or 0.0)
        if not sym or tr_px <= 0 or cur_px <= 0:
            continue
        diff_pct = round((cur_px - tr_px) / tr_px * 100.0, 2)

        if action == "STOP_LOSS" and age_hours >= 4.0:
            if diff_pct >= 6.0:
                findings.append({
                    "severity": "RED",
                    "ruleCode": "CRYPTO_STOP_WHIPSAW",
                    "symbol": sym,
                    "detail": f"{sym} 於 {tr.get('date')} 停損 @ {fmt_usd(tr_px)}，目前反彈至 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），疑似停損遭插針洗出。",
                })
            elif diff_pct >= 3.5:
                findings.append({
                    "severity": "YELLOW",
                    "ruleCode": "CRYPTO_STOP_WHIPSAW",
                    "symbol": sym,
                    "detail": f"{sym} 停損 @ {fmt_usd(tr_px)} 後回彈至 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），列入停損寬度觀察。",
                })
            elif diff_pct <= 0.0:
                good_calls.append({
                    "symbol": sym,
                    "detail": f"✅ 加密停損避險正確：{sym} @ {fmt_usd(tr_px)}（{tr.get('date')}）砍倉後目前 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），成功守住淨值。",
                })
            else:
                good_calls.append({
                    "symbol": sym,
                    "detail": f"⚪ 加密停損後震盪持平：{sym} @ {fmt_usd(tr_px)}（{tr.get('date')}）砍倉後目前 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），尚未見洗盤。",
                })
        elif action == "TAKE_PROFIT" and age_hours >= 4.0:
            if diff_pct >= 10.0:
                findings.append({
                    "severity": "YELLOW",
                    "ruleCode": "CRYPTO_EARLY_TP",
                    "symbol": sym,
                    "detail": f"{sym} 停利 @ {fmt_usd(tr_px)} 後續飆至 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），觀察分批移動停利規則。",
                })
            else:
                good_calls.append({
                    "symbol": sym,
                    "detail": f"✅ 加密停利妥當：{sym} @ {fmt_usd(tr_px)} 獲利了結後現價 {fmt_usd(cur_px)}（{diff_pct:+.2f}%）。",
                })
        elif action == "BUY" and age_hours <= 72.0 and sym in pos_map and sym not in seen_bad_entries:
            if diff_pct <= -6.0:
                seen_bad_entries.add(sym)
                findings.append({
                    "severity": "RED",
                    "ruleCode": "CRYPTO_BAD_ENTRY",
                    "symbol": sym,
                    "detail": f"{sym} 於 {tr.get('date')} 買進 @ {fmt_usd(tr_px)}，72h 內現價跌至 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），懷疑恐慌期進場過早。",
                })
            elif diff_pct <= -3.8:
                seen_bad_entries.add(sym)
                findings.append({
                    "severity": "YELLOW",
                    "ruleCode": "CRYPTO_BAD_ENTRY",
                    "symbol": sym,
                    "detail": f"{sym} 於 {tr.get('date')} 進場 @ {fmt_usd(tr_px)}，現價 {fmt_usd(cur_px)}（{diff_pct:+.2f}%），先記帳觀察是否貼近支撐誤判。",
                })

    # Also inspect active positions entered within 4 days not already flagged
    for sym, pos in pos_map.items():
        if sym in seen_bad_entries:
            continue
        ent_dt = parse_date_safe(pos.get("entryDate"))
        if not ent_dt or (now_tw - ent_dt).days > 4:
            continue
        unr_pct = float(pos.get("unrealizedPnlPct") or 0.0)
        if unr_pct <= -6.0:
            seen_bad_entries.add(sym)
            findings.append({
                "severity": "RED",
                "ruleCode": "CRYPTO_BAD_ENTRY",
                "symbol": sym,
                "detail": f"新持倉 {sym}（{pos.get('entryDate')} 進場）帳面回撤 {unr_pct:+.2f}%。",
            })
        elif unr_pct <= -4.0:
            seen_bad_entries.add(sym)
            findings.append({
                "severity": "YELLOW",
                "ruleCode": "CRYPTO_BAD_ENTRY",
                "symbol": sym,
                "detail": f"新持倉 {sym}（{pos.get('entryDate')} 進場）帳面 {unr_pct:+.2f}%，列入建倉節奏觀察。",
            })

    # 2. Pending breakout orders vs live MA20 alignment check
    for ord_item in pf.get("pendingOrders", []):
        sym = ord_item.get("symbol", "")
        trig = float(ord_item.get("triggerPriceUsd") or 0.0)
        a = asset_map.get(sym)
        if not sym or trig <= 0 or not a:
            continue
        ma20 = float(a.get("ma20") or 0.0)
        if ma20 > 0:
            drift_pct = round((trig - ma20) / ma20 * 100.0, 2)
            if abs(drift_pct) >= 12.0:
                findings.append({
                    "severity": "YELLOW",
                    "ruleCode": "CRYPTO_STALE_TRIGGER",
                    "symbol": sym,
                    "detail": f"待命單 {sym} 觸發價 {fmt_usd(trig)} 偏離最新 MA20({fmt_usd(ma20)}) 達 {drift_pct:+.1f}%，建議下次重審校準。",
                })

    # 3. Cash redline, absolute/deployed return audit (no relative-alpha fig leaf), Winrate Drought & Slippage R/R Breach
    summary = pf.get("summary") or {}
    fng_val = int((mk.get("fearGreed") or {}).get("value") or 50)
    cash_pct = float(summary.get("cashRatioPct") or 0.0)
    alpha_btc = float(summary.get("alphaVsBtcPct") or 0.0)
    total_ret_twd = float(summary.get("totalReturnTwd") or 0.0)
    total_ret_pct = float(summary.get("totalReturnPct") or 0.0)

    # Deployed capital ROIC (total return divided by deployed position cost basis)
    open_cost_twd = sum(float(p.get("costBasisTwd") or 0.0) for p in pf.get("positions", []))
    deployed_base_twd = open_cost_twd if open_cost_twd > 0 else float(summary.get("marketValueTwd") or 0.0)
    roic_deployed_pct = round(total_ret_twd / deployed_base_twd * 100.0, 2) if deployed_base_twd > 0 else 0.0

    # Active crypto vs PAXG hedge PnL split (prefer summary fields, fallback to live calculation)
    hedge_syms = {"PAXG"}
    if "activeCryptoPnlTwd" in summary and "hedgePnlTwd" in summary:
        active_crypto_pnl_twd = round(float(summary.get("activeCryptoPnlTwd") or 0.0))
        hedge_pnl_twd = round(float(summary.get("hedgePnlTwd") or 0.0))
    else:
        h_real = sum(float(t.get("realizedPnlTwd") or 0.0) for t in pf.get("trades", []) if t.get("symbol") in hedge_syms)
        h_unr = sum(float(p.get("unrealizedPnlTwd") or 0.0) for p in pf.get("positions", []) if p.get("symbol") in hedge_syms)
        hedge_pnl_twd = round(h_real + h_unr)
        a_real = sum(float(t.get("realizedPnlTwd") or 0.0) for t in pf.get("trades", []) if t.get("symbol") not in hedge_syms)
        a_unr = sum(float(p.get("unrealizedPnlTwd") or 0.0) for p in pf.get("positions", []) if p.get("symbol") not in hedge_syms)
        active_crypto_pnl_twd = round(a_real + a_unr)

    if fng_val <= 15 and cash_pct < 35.0:
        findings.append({
            "severity": "RED",
            "ruleCode": "CRYPTO_CASH_REDLINE_DRIFT",
            "symbol": "CASH_REDLINE",
            "detail": f"極端恐慌 F&G={fng_val} 下防爆現金降至 {cash_pct:.1f}%（低於 35% 警戒紅線）。",
        })
    elif alpha_btc >= 2.0 and (total_ret_pct >= 0.0 or active_crypto_pnl_twd >= 0.0):
        good_calls.append({
            "symbol": "PORTFOLIO_ALPHA",
            "detail": (
                f"✅ 防爆風控與主動部位達標：總報酬 {total_ret_pct:+.2f}%｜已動用資金 ROIC {roic_deployed_pct:+.2f}%｜"
                f"主動加密損益 NT${active_crypto_pnl_twd:+,}｜跑贏 BTC {alpha_btc:+.2f}%（保底現金 {cash_pct:.1f}% · F&G={fng_val}）。"
            ),
        })

    # 3b. Hard Audit: CRYPTO_WINRATE_DROUGHT (>=3 closed trades & winrate <30%, or last 3 all losses -> forbid GREEN)
    closed_actions = {"STOP_LOSS", "TAKE_PROFIT", "PARTIAL_TAKE_PROFIT_50PCT", "SELL"}
    closed_trades = [t for t in pf.get("trades", []) if str(t.get("action") or "") in closed_actions]
    if closed_trades:
        total_closed = len(closed_trades)
        closed_wins = sum(1 for t in closed_trades if float(t.get("realizedPnlTwd") or 0.0) >= 0.0)
    else:
        closed_wins = int(summary.get("winCount") or 0)
        total_closed = closed_wins + int(summary.get("lossCount") or 0)
    win_rate_pct = round(closed_wins / total_closed * 100.0, 1) if total_closed > 0 else 0.0
    last3_all_loss = (
        len(closed_trades) >= 3
        and all(float(t.get("realizedPnlTwd") or 0.0) < 0.0 for t in closed_trades[:3])
    )
    if (total_closed >= 3 and win_rate_pct < 30.0) or last3_all_loss:
        wr_sev = "RED" if (last3_all_loss or (total_closed >= 3 and closed_wins == 0)) else "YELLOW"
        findings.append({
            "severity": wr_sev,
            "ruleCode": "CRYPTO_WINRATE_DROUGHT",
            "symbol": "PORTFOLIO_WINRATE",
            "detail": (
                f"已平倉勝率乾旱：{closed_wins}勝/{total_closed}筆（勝率 {win_rate_pct:.1f}% < 30%"
                f"{'，且近3筆全敗' if last3_all_loss else ''}），強制禁止評為 GREEN。"
            ),
        })

    # 3c. Hard Audit: CRYPTO_SLIPPAGE_RR_BREACH (actual entry price R/R < 2.2 -> RED)
    for sym, pos in pos_map.items():
        ent_px = float(pos.get("entryPriceUsd") or 0.0)
        tgt_px = float(pos.get("targetPriceUsd") or 0.0)
        trailing_stage = int(pos.get("trailingStage") or 0)
        # Use initialStopLossUsd if trailing stop has moved up; skip if trailingStage >= 1 and no initialStopLossUsd recorded
        if "initialStopLossUsd" in pos:
            sl_px = float(pos.get("initialStopLossUsd") or 0.0)
        elif trailing_stage >= 1:
            continue
        else:
            sl_px = float(pos.get("stopLossUsd") or 0.0)
        if ent_px <= 0 or tgt_px <= 0 or sl_px <= 0:
            continue
        if sl_px >= ent_px or tgt_px <= ent_px:
            findings.append({
                "severity": "RED",
                "ruleCode": "CRYPTO_SLIPPAGE_RR_BREACH",
                "symbol": sym,
                "detail": f"持倉 {sym} 實際成交價 {fmt_usd(ent_px)} 與停損({fmt_usd(sl_px)})/目標({fmt_usd(tgt_px)})結構異常，違反 R/R >= 2.2 紅線。",
            })
        else:
            actual_rr = round((tgt_px - ent_px) / max(1e-9, ent_px - sl_px), 2)
            if actual_rr < 2.2:
                findings.append({
                    "severity": "RED",
                    "ruleCode": "CRYPTO_SLIPPAGE_RR_BREACH",
                    "symbol": sym,
                    "detail": (
                        f"持倉 {sym}（{pos.get('entryDate')} 進場 @ {fmt_usd(ent_px)}）實際成交重算 R/R={actual_rr:.2f} < 2.2 紅線"
                        f"（停損 {fmt_usd(sl_px)} / 目標 {fmt_usd(tgt_px)}）。"
                    ),
                })

    # 4. Prior snapshot extreme negative funding follow-up
    prev_snaps = [s for s in cal_log.get("snapshots", []) if s.get("date") != today_str]
    prev_snap = prev_snaps[-1] if prev_snaps else None
    baseline_initialized = prev_snap is None

    if prev_snap:
        for nw in prev_snap.get("negFundingWatch", []):
            sym = nw.get("symbol", "")
            p0 = float(nw.get("priceUsd") or 0.0)
            a = asset_map.get(sym)
            if not sym or p0 <= 0 or not a:
                continue
            p1 = float(a.get("priceUsd") or 0.0)
            ret = round((p1 - p0) / p0 * 100.0, 2)
            if ret >= 3.0:
                good_calls.append({
                    "symbol": sym,
                    "detail": f"✅ 負資費軋空命中：{sym}(APR {nw.get('fundingAprPct')}%) 前日至今反彈 {ret:+.2f}%。",
                })
            elif ret <= -5.0:
                findings.append({
                    "severity": "YELLOW",
                    "ruleCode": "CRYPTO_NEG_FUNDING_FAIL",
                    "symbol": sym,
                    "detail": f"負資費標記 {sym}(APR {nw.get('fundingAprPct')}%) 未見軋空反再跌 {ret:+.2f}%（趨勢仍偏空）。",
                })

    severities = [f["severity"] for f in findings]
    if "RED" in severities:
        grade = "RED"
    elif "YELLOW" in severities:
        grade = "YELLOW"
    else:
        grade = "GREEN"

    entry = {
        "date": today_str,
        "timestamp": now_tw.strftime("%Y-%m-%d %H:%M:%S TWT"),
        "grade": grade,
        "baselineInitialized": baseline_initialized,
        "navTwd": int(summary.get("navTwd") or 1000000),
        "totalReturnPct": total_ret_pct,
        "roicDeployedPct": roic_deployed_pct,
        "activeCryptoPnlTwd": active_crypto_pnl_twd,
        "hedgePnlTwd": hedge_pnl_twd,
        "alphaVsBtcPct": alpha_btc,
        "fearGreed": fng_val,
        "findingCount": len(findings),
        "goodCallCount": len(good_calls),
        "findings": findings,
        "goodCalls": good_calls,
    }
    return entry, findings, good_calls, baseline_initialized


def update_proposals_and_rolling(cal_log: dict, entry: dict, now_tw: datetime) -> list[dict]:
    today_str = entry["date"]
    entries = [e for e in cal_log.get("entries", []) if e.get("date") != today_str]
    entries.insert(0, entry)
    cal_log["entries"] = entries[:30]

    cutoff = now_tw - timedelta(days=14)
    recent_14d = [e for e in cal_log["entries"] if (parse_date_safe(e.get("date")) or now_tw) >= cutoff]
    rule_counts: dict[str, int] = {}
    rule_evidence: dict[str, list[str]] = {}
    rule_has_red: dict[str, bool] = {}

    for e in recent_14d:
        seen_today: set[str] = set()
        for f in e.get("findings", []):
            rc = f.get("ruleCode", "")
            if not rc:
                continue
            if rc not in seen_today:
                rule_counts[rc] = rule_counts.get(rc, 0) + 1
                seen_today.add(rc)
            rule_evidence.setdefault(rc, []).append(f"[{e.get('date')}] {f.get('detail','')}")
            if f.get("severity") == "RED":
                rule_has_red[rc] = True

    cal_log["rolling14d"] = {
        "runs": len(recent_14d),
        "greenCount": sum(1 for e in recent_14d if e.get("grade") == "GREEN"),
        "yellowCount": sum(1 for e in recent_14d if e.get("grade") == "YELLOW"),
        "redCount": sum(1 for e in recent_14d if e.get("grade") == "RED"),
        "ruleCounts": rule_counts,
    }

    proposals = cal_log.get("ruleProposals", [])
    prop_by_code = {p.get("ruleCode"): p for p in proposals if p.get("status") == "pending_boss_review"}
    resolved_at_by_code: dict[str, str] = {}
    for p in proposals:
        rc_p = p.get("ruleCode")
        res_at = str(p.get("resolvedAt") or "")
        if rc_p and p.get("status") in ("approved", "rejected", "resolved") and res_at:
            if res_at > resolved_at_by_code.get(rc_p, ""):
                resolved_at_by_code[rc_p] = res_at

    post_res_counts: dict[str, int] = {}
    post_res_evidence: dict[str, list[str]] = {}
    post_res_red: dict[str, bool] = {}
    for e in recent_14d:
        e_date = str(e.get("date") or "")
        seen_post: set[str] = set()
        for f in e.get("findings", []):
            rc = f.get("ruleCode", "")
            if not rc:
                continue
            cutoff_date = resolved_at_by_code.get(rc, "")
            if cutoff_date and e_date <= cutoff_date:
                continue
            if rc not in seen_post:
                post_res_counts[rc] = post_res_counts.get(rc, 0) + 1
                seen_post.add(rc)
            post_res_evidence.setdefault(rc, []).append(f"[{e_date}] {f.get('detail','')}")
            if f.get("severity") == "RED":
                post_res_red[rc] = True

    escalated: list[dict] = []

    for rc, cnt in post_res_counts.items():
        if cnt >= 2 or post_res_red.get(rc):
            meta = RULE_META.get(rc, {})
            evs = post_res_evidence.get(rc, [])[:5]
            if rc in prop_by_code:
                p = prop_by_code[rc]
                prev_cnt = int(p.get("occurrences14d") or 0)
                p["occurrences14d"] = cnt
                p["evidence"] = evs
                p["lastSeenAt"] = today_str
                if cnt > prev_cnt or any(f.get("ruleCode") == rc for f in entry.get("findings", [])):
                    escalated.append(p)
            else:
                new_p = {
                    "id": f"PROP-DIV3-{rc}-{today_str.replace('-', '')}",
                    "ruleCode": rc,
                    "ruleName": meta.get("name", rc),
                    "targetFile": meta.get("targetFile", ""),
                    "status": "pending_boss_review",
                    "occurrences14d": cnt,
                    "evidence": evs,
                    "suggestedObservation": meta.get("suggestedObservation", "請大 Boss 審視近期紀錄後決定是否調整門檻。"),
                    "createdAt": today_str,
                    "lastSeenAt": today_str,
                }
                proposals.insert(0, new_p)
                escalated.append(new_p)

    cal_log["ruleProposals"] = proposals[:20]
    cal_log["updatedAt"] = entry["timestamp"]
    cal_log["latestDate"] = today_str
    cal_log["latestGrade"] = entry["grade"]
    return escalated


def write_markdown_report(today_str: str, entry: dict, cal_log: dict) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / f"crypto-postmortem-{today_str}.md"
    grade_zh = {"GREEN": "🟢 策略在線正常", "YELLOW": "🟡 輕微誤差記帳觀察", "RED": "🔴 顯著偏離警報"}.get(entry["grade"], entry["grade"])
    tot_ret = float(entry.get("totalReturnPct") or 0.0)
    roic_dep = float(entry.get("roicDeployedPct") or 0.0)
    act_pnl = int(entry.get("activeCryptoPnlTwd") or 0)
    hdg_pnl = int(entry.get("hedgePnlTwd") or 0)
    lines = [
        f"# 🧭 第三事業部（24/7 加密）策略復盤校準日報（{today_str}）",
        f"- **校準時間**：`{entry['timestamp']}`（$0 零成本・0 AI 額度量化驗算）",
        f"- **綜合評等**：**{grade_zh}** ｜ `F&G={entry['fearGreed']}`",
        f"- **模擬倉快照**：`NAV NT${entry['navTwd']:,}` ｜ `總報酬(對比現金): {tot_ret:+.2f}%` ｜ `已動用資金 ROIC: {roic_dep:+.2f}%` ｜ `Alpha vs BTC: {entry['alphaVsBtcPct']:+.2f}%`",
        f"- **避險/風險分帳**：`純加密主動損益 NT${act_pnl:+,}` ｜ `PAXG 黃金避險損益 NT${hdg_pnl:+,}`",
        f"- **近 14 日滾動統計**：累計 `{cal_log['rolling14d']['runs']}` 次校準（🟢 {cal_log['rolling14d']['greenCount']} / 🟡 {cal_log['rolling14d']['yellowCount']} / 🔴 {cal_log['rolling14d']['redCount']}）",
        "",
        "## 一、規則誤差與風險觀察（先記帳，未擅自改規則）",
    ]
    if entry["findings"]:
        for f in entry["findings"]:
            ico = "🔴" if f["severity"] == "RED" else "🟡"
            lines.append(f"- {ico} `[{f['ruleCode']}]` {f['detail']}")
    else:
        lines.append("- 🟢 今日無顯著策略誤差或偏離紀錄。")

    lines.extend(["", "## 二、事後驗證表現良好處置（Good Calls）"])
    if entry["goodCalls"]:
        for g in entry["goodCalls"]:
            lines.append(f"- {g['detail']}")
    else:
        lines.append("- （持續累積 24h 資費與條件單對照樣本中）")

    lines.extend(["", "## 三、待大 Boss 審閱之規則調整提案（Pending Proposals）"])
    pending_props = [p for p in cal_log.get("ruleProposals", []) if p.get("status") == "pending_boss_review"]
    if pending_props:
        for p in pending_props:
            lines.append(f"- 📋 **{p['id']}**（`{p['ruleCode']}` · 近 14 日出現 `{p['occurrences14d']}` 次）")
            lines.append(f"  - 涉及檔案：`{p['targetFile']}`")
            lines.append(f"  - 建議觀察方向：{p['suggestedObservation']}")
    else:
        lines.append("- 目前無達升級門檻之規則提案，原有加密防爆與零槓桿規則維持不變。")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def format_discord_embed(mode: str, entry: dict, escalated: list[dict], cal_log: dict) -> tuple[str, str, int]:
    grade = entry["grade"]
    color_map = {"GREEN": 0x10B981, "YELLOW": 0xF59E0B, "RED": 0xEF4444}
    roll = cal_log["rolling14d"]
    tot_ret = float(entry.get("totalReturnPct") or 0.0)
    roic_dep = float(entry.get("roicDeployedPct") or 0.0)
    act_pnl = int(entry.get("activeCryptoPnlTwd") or 0)
    hdg_pnl = int(entry.get("hedgePnlTwd") or 0)

    if mode == "weekly":
        title = f"🧭【週復盤成績單｜三部加密貨幣 7 日策略校準】{entry['date']}"
        color = 0x14B8A6
        cutoff = datetime.strptime(entry["date"], "%Y-%m-%d").replace(tzinfo=TZ_TW) - timedelta(days=7)
        week_entries = [
            e for e in cal_log.get("entries", [])
            if (parse_date_safe(e.get("date")) or cutoff) >= cutoff
        ]
        lines = [
            f"📅 **近 7 日共校準 `{len(week_entries)}` 次** ｜ 🟢 正常 `{sum(1 for e in week_entries if e['grade']=='GREEN')}` ・ 🟡 記帳 `{sum(1 for e in week_entries if e['grade']=='YELLOW')}` ・ 🔴 警報 `{sum(1 for e in week_entries if e['grade']=='RED')}`",
            f"🪙 **最新加密淨值**：`NT${entry['navTwd']:,}`（`總報酬 {tot_ret:+.2f}%` ｜ `ROIC {roic_dep:+.2f}%` ｜ `Alpha vs BTC: {entry['alphaVsBtcPct']:+.2f}%` ｜ `F&G={entry['fearGreed']}`）",
            f"⚖️ **分帳損益**：純加密主動 `NT${act_pnl:+,}` ｜ PAXG 避險 `NT${hdg_pnl:+,}`",
            "",
            "**📌 今日事後驗證摘要：**",
        ]
    else:
        grade_tag = {"GREEN": "🟢 策略在線確認（建檔完成）", "YELLOW": "🟡 誤差記帳提醒", "RED": "🔴 顯著規則誤差警報"}[grade]
        title = f"🧭【三部加密每日復盤校準】{entry['date']} · {grade_tag}"
        color = color_map.get(grade, 0x14B8A6)
        lines = [
            f"🪙 **三部基準**：`NT${entry['navTwd']:,}`（`總報酬 {tot_ret:+.2f}%` ｜ `ROIC {roic_dep:+.2f}%` ｜ `Alpha vs BTC: {entry['alphaVsBtcPct']:+.2f}%` ｜ `F&G={entry['fearGreed']}`）｜ 14日統計 🟢{roll['greenCount']} 🟡{roll['yellowCount']} 🔴{roll['redCount']}",
            f"⚖️ **分帳損益**：純加密主動 `NT${act_pnl:+,}` ｜ PAXG 避險 `NT${hdg_pnl:+,}`",
        ]
        if entry.get("baselineInitialized"):
            lines.append("🆕 **初任建檔**：已建立近 7 日成交停損回測基準與負資費追蹤快照。")
        lines.append("")

    if entry["findings"]:
        lines.append("**⚠️ 抓到的潛在誤差／偏離：**")
        for f in entry["findings"][:6]:
            ico = "🔴" if f["severity"] == "RED" else "🟡"
            lines.append(f"• {ico} `{f['ruleCode']}`：{f['detail']}")
    else:
        lines.append("**🟢 誤差掃描**：停損寬度、條件單均線貼合與防爆現金線皆正常在線。")

    if entry["goodCalls"]:
        lines.append("")
        lines.append("**🏆 事後驗證妥當紀錄：**")
        for g in entry["goodCalls"][:4]:
            lines.append(f"• {g['detail']}")

    pending_props = [p for p in cal_log.get("ruleProposals", []) if p.get("status") == "pending_boss_review"]
    if escalated or (mode == "weekly" and pending_props):
        lines.append("")
        lines.append("**📋 建議大 Boss 觀察之規則提案（未自動修改）：**")
        show_props = escalated if escalated else pending_props[:3]
        for p in show_props[:3]:
            lines.append(f"• **`{p['ruleCode']}`**（14日 `{p['occurrences14d']}` 次｜`{p['targetFile']}`）\n  ↳ {p['suggestedObservation']}")

    lines.append("")
    lines.append("🔒 *只記帳與提案，絕不擅自修改零槓桿／停損門檻；如需調整請大 Boss 審閱後指示。*")
    lines.append(f"🔗 [查看三部加密戰情網 ↗]({CRYPTO_WARROOM_URL})")
    return title, "\n".join(lines), color


def post_calibrator_discord(title: str, md_body: str, color: int) -> bool:
    webhook_url = os.environ.get("DISCORD_WEBHOOK_CALIBRATOR", "").strip()
    if not webhook_url:
        return False
    desc = md_body.strip()
    if len(desc) > 3950:
        desc = desc[:3920] + "\n...\n*(內容過長已截斷，請點擊戰情網檢視完整內容)*"
    payload = json.dumps({
        "username": "🧭 策略復盤校準官",
        "avatar_url": AVATAR_URL,
        "embeds": [{
            "title": title[:250],
            "description": desc,
            "color": color,
        }],
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Antigravity-Group-DiscordBot/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        if resp.status not in (200, 204):
            raise RuntimeError(f"Discord Webhook HTTP {resp.status}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Division 3 Crypto Strategy Calibrator")
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    parser.add_argument("--force-notify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    now_tw = datetime.now(TZ_TW)
    today_str = now_tw.strftime("%Y-%m-%d")

    pf = load_json_safe(PORTFOLIO_PATH)
    mk = load_json_safe(MARKET_PATH)
    cal_log = load_json_safe(CAL_LOG_PATH) or init_cal_log()

    entry, findings, good_calls, _ = evaluate_calibration(now_tw, pf, mk, cal_log)
    escalated = update_proposals_and_rolling(cal_log, entry, now_tw)

    snap = make_snapshot(pf, mk, today_str)
    snaps = [s for s in cal_log.get("snapshots", []) if s.get("date") != today_str]
    snaps.append(snap)
    cal_log["snapshots"] = snaps[-14:]

    title, md_body, color = format_discord_embed(args.mode, entry, escalated, cal_log)
    should_notify = (
        args.force_notify
        or args.mode == "weekly"
        or entry["grade"] == "RED"
        or bool(escalated)
        or (entry["grade"] == "YELLOW" and len(findings) >= 2)
    )

    if args.dry_run:
        print(f"[CALIBRATOR-DIV3-DRY-RUN] date={today_str} mode={args.mode} grade={entry['grade']} "
              f"findings={len(findings)} good={len(good_calls)} escalated={len(escalated)} notify={should_notify}")
        print(f"TITLE: {title}")
        print(md_body)
        return 0

    CAL_LOG_PATH.write_text(json.dumps(cal_log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path = write_markdown_report(today_str, entry, cal_log)
    print(f"[CALIBRATOR-DIV3] Logged {entry['grade']} (findings={len(findings)}, good={len(good_calls)}, escalated={len(escalated)}) -> {md_path.name}")

    if should_notify:
        ok = post_calibrator_discord(title, md_body, color)
        print(f"[CALIBRATOR-DIV3] Discord notify={ok}")
    else:
        print(f"[CALIBRATOR-SILENT] {entry['grade']} (findings={len(findings)}) — logged locally only, no Discord ping.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
