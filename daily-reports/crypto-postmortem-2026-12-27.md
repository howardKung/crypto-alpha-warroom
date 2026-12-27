# 🧭 第三事業部（24/7 加密）策略復盤校準日報（2026-12-27）
- **校準時間**：`2026-12-27 09:05:13 TWT`（$0 零成本・0 AI 額度量化驗算）
- **綜合評等**：**🔴 顯著偏離警報** ｜ `F&G=16`
- **模擬倉快照**：`NAV NT$964,888` ｜ `總報酬(對比現金): -3.51%` ｜ `已動用資金 ROIC: -9.75%` ｜ `Alpha vs BTC: +10.60%`
- **避險/風險分帳**：`純加密主動損益 NT$-32,757` ｜ `PAXG 黃金避險損益 NT$-2,355`
- **近 14 日滾動統計**：累計 `14` 次校準（🟢 12 / 🟡 1 / 🔴 1）

## 一、規則誤差與風險觀察（先記帳，未擅自改規則）
- 🔴 `[CRYPTO_WINRATE_DROUGHT]` 已平倉勝率乾旱：0勝/3筆（勝率 0.0% < 30%，且近3筆全敗），強制禁止評為 GREEN。
- 🔴 `[CRYPTO_SLIPPAGE_RR_BREACH]` 持倉 LINK（2026-12-19 進場 @ $8.052）實際成交重算 R/R=1.92 < 2.2 紅線（停損 $7.34 / 目標 $9.42）。

## 二、事後驗證表現良好處置（Good Calls）
- （持續累積 24h 資費與條件單對照樣本中）

## 三、待大 Boss 審閱之規則調整提案（Pending Proposals）
- 📋 **PROP-DIV3-CRYPTO_SLIPPAGE_RR_BREACH-20261227**（`CRYPTO_SLIPPAGE_RR_BREACH` · 近 14 日出現 `1` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：實際成交價重算 R/R < 2.2，確認成交前即時 R/R 紅線擋單是否正常攔截。
- 📋 **PROP-DIV3-CRYPTO_WINRATE_DROUGHT-20261227**（`CRYPTO_WINRATE_DROUGHT` · 近 14 日出現 `1` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：累計已平倉 >= 3 筆且勝率 < 30%（或近 3 筆全敗），禁止評為 GREEN，應檢視熊市濾網、量能門檻與入場時機。
