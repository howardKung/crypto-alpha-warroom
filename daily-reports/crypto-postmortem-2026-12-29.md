# 🧭 第三事業部（24/7 加密）策略復盤校準日報（2026-12-29）
- **校準時間**：`2026-12-29 08:05:13 TWT`（$0 零成本・0 AI 額度量化驗算）
- **綜合評等**：**🔴 顯著偏離警報** ｜ `F&G=12`
- **模擬倉快照**：`NAV NT$961,617` ｜ `總報酬(對比現金): -3.84%` ｜ `已動用資金 ROIC: -13.71%` ｜ `Alpha vs BTC: +10.42%`
- **避險/風險分帳**：`純加密主動損益 NT$-34,526` ｜ `PAXG 黃金避險損益 NT$-3,857`
- **近 14 日滾動統計**：累計 `14` 次校準（🟢 10 / 🟡 1 / 🔴 3）

## 一、規則誤差與風險觀察（先記帳，未擅自改規則）
- 🔴 `[CRYPTO_SLIPPAGE_RR_BREACH]` 持倉 LINK（2026-12-19 進場 @ $8.052）實際成交重算 R/R=1.92 < 2.2 紅線（停損 $7.34 / 目標 $9.42）。

## 二、事後驗證表現良好處置（Good Calls）
- ⚪ 加密停損後震盪持平：ETH @ $1,528.07（2026-12-28）砍倉後目前 $1,575.70（+3.12%），尚未見洗盤。

## 三、待大 Boss 審閱之規則調整提案（Pending Proposals）
- 📋 **PROP-DIV3-CRYPTO_SLIPPAGE_RR_BREACH-20261227**（`CRYPTO_SLIPPAGE_RR_BREACH` · 近 14 日出現 `3` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：實際成交價重算 R/R < 2.2，確認成交前即時 R/R 紅線擋單是否正常攔截。
- 📋 **PROP-DIV3-CRYPTO_WINRATE_DROUGHT-20261227**（`CRYPTO_WINRATE_DROUGHT` · 近 14 日出現 `2` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：累計已平倉 >= 3 筆且勝率 < 30%（或近 3 筆全敗），禁止評為 GREEN，應檢視熊市濾網、量能門檻與入場時機。
