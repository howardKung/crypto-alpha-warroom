# 🧭 第三事業部（24/7 加密）策略復盤校準日報（2027-01-01）
- **校準時間**：`2027-01-01 08:05:11 TWT`（$0 零成本・0 AI 額度量化驗算）
- **綜合評等**：**🟡 輕微誤差記帳觀察** ｜ `F&G=19`
- **模擬倉快照**：`NAV NT$955,611` ｜ `總報酬(對比現金): -4.44%` ｜ `已動用資金 ROIC: +0.00%` ｜ `Alpha vs BTC: +9.07%`
- **避險/風險分帳**：`純加密主動損益 NT$-36,560` ｜ `PAXG 黃金避險損益 NT$-7,829`
- **近 14 日滾動統計**：累計 `14` 次校準（🟢 7 / 🟡 3 / 🔴 4）

## 一、規則誤差與風險觀察（先記帳，未擅自改規則）
- 🟡 `[CRYPTO_STOP_WHIPSAW]` ETH 停損 @ $1,528.07 後回彈至 $1,600.86（+4.76%），列入停損寬度觀察。
- 🟡 `[CRYPTO_WINRATE_DROUGHT]` 已平倉勝率乾旱：2勝/7筆（勝率 28.6% < 30%），強制禁止評為 GREEN。

## 二、事後驗證表現良好處置（Good Calls）
- ⚪ 加密停損後震盪持平：LINK @ $7.324（2026-12-31）砍倉後目前 $7.411（+1.19%），尚未見洗盤。
- ⚪ 加密停損後震盪持平：PAXG @ $3,519.67（2026-12-30）砍倉後目前 $3,560.31（+1.15%），尚未見洗盤。

## 三、待大 Boss 審閱之規則調整提案（Pending Proposals）
- 📋 **PROP-DIV3-CRYPTO_STOP_WHIPSAW-20270101**（`CRYPTO_STOP_WHIPSAW` · 近 14 日出現 `2` 次）
  - 涉及檔案：`crypto_portfolio.json / crypto_daily_settle.py`
  - 建議觀察方向：停損後迅速強彈回收，檢視該幣種停損幅度是否低於加密日內常見插針波動（建議防爆寬停損 8%~12% 或置於支撐外）。
- 📋 **PROP-DIV3-CRYPTO_SLIPPAGE_RR_BREACH-20261227**（`CRYPTO_SLIPPAGE_RR_BREACH` · 近 14 日出現 `4` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：實際成交價重算 R/R < 2.2，確認成交前即時 R/R 紅線擋單是否正常攔截。
- 📋 **PROP-DIV3-CRYPTO_WINRATE_DROUGHT-20261227**（`CRYPTO_WINRATE_DROUGHT` · 近 14 日出現 `4` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：累計已平倉 >= 3 筆且勝率 < 30%（或近 3 筆全敗），禁止評為 GREEN，應檢視熊市濾網、量能門檻與入場時機。
