# 🧭 第三事業部（24/7 加密）策略復盤校準日報（2026-12-18）
- **校準時間**：`2026-12-18 08:05:31 TWT`（$0 零成本・0 AI 額度量化驗算）
- **綜合評等**：**🟢 策略在線正常** ｜ `F&G=8`
- **模擬倉快照**：`NAV NT$964,062` ｜ `Alpha vs BTC: +17.92%`
- **近 14 日滾動統計**：累計 `12` 次校準（🟢 7 / 🟡 2 / 🔴 3）

## 一、規則誤差與風險觀察（先記帳，未擅自改規則）
- 🟢 今日無顯著策略誤差或偏離紀錄。

## 二、事後驗證表現良好處置（Good Calls）
- ✅ 防爆風控有效：三部累計跑贏 BTC 基準 +17.92%（現保底現金 69.0% · F&G=8）。
- ✅ 負資費軋空命中：SUI(APR -16.5%) 前日至今反彈 +5.76%。

## 三、待大 Boss 審閱之規則調整提案（Pending Proposals）
- 📋 **PROP-DIV3-CRYPTO_BAD_ENTRY-20261209**（`CRYPTO_BAD_ENTRY` · 近 14 日出現 `2` 次）
  - 涉及檔案：`crypto_portfolio.json / scripts/check_crypto_storm_trigger.py`
  - 建議觀察方向：進場 72 小時內明顯回撤，觀察是否於 F&G 極端恐慌未止跌前過早進場，或缺少 20MA 站穩確認。
- 📋 **PROP-DIV3-CRYPTO_STOP_WHIPSAW-20261207**（`CRYPTO_STOP_WHIPSAW` · 近 14 日出現 `4` 次）
  - 涉及檔案：`crypto_portfolio.json / crypto_daily_settle.py`
  - 建議觀察方向：停損後迅速強彈回收，檢視該幣種停損幅度是否低於加密日內常見插針波動（建議防爆寬停損 8%~12% 或置於支撐外）。
