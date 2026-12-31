# 🧭 第三事業部（24/7 加密）策略復盤校準日報（2026-12-31）
- **校準時間**：`2026-12-31 08:05:12 TWT`（$0 零成本・0 AI 額度量化驗算）
- **綜合評等**：**🟡 輕微誤差記帳觀察** ｜ `F&G=19`
- **模擬倉快照**：`NAV NT$955,611` ｜ `總報酬(對比現金): -4.44%` ｜ `已動用資金 ROIC: +0.00%` ｜ `Alpha vs BTC: +8.05%`
- **避險/風險分帳**：`純加密主動損益 NT$-36,560` ｜ `PAXG 黃金避險損益 NT$-7,829`
- **近 14 日滾動統計**：累計 `14` 次校準（🟢 8 / 🟡 2 / 🔴 4）

## 一、規則誤差與風險觀察（先記帳，未擅自改規則）
- 🟡 `[CRYPTO_STOP_WHIPSAW]` LINK 停損 @ $7.324 後回彈至 $7.647（+4.41%），列入停損寬度觀察。
- 🟡 `[CRYPTO_STOP_WHIPSAW]` ETH 停損 @ $1,528.07 後回彈至 $1,599.07（+4.65%），列入停損寬度觀察。
- 🟡 `[CRYPTO_WINRATE_DROUGHT]` 已平倉勝率乾旱：2勝/7筆（勝率 28.6% < 30%），強制禁止評為 GREEN。

## 二、事後驗證表現良好處置（Good Calls）
- ✅ 加密停損避險正確：PAXG @ $3,519.67（2026-12-30）砍倉後目前 $3,511.00（-0.25%），成功守住淨值。
- ✅ 負資費軋空命中：AAVE(APR -21.0%) 前日至今反彈 +6.94%。

## 三、待大 Boss 審閱之規則調整提案（Pending Proposals）
- 📋 **PROP-DIV3-CRYPTO_SLIPPAGE_RR_BREACH-20261227**（`CRYPTO_SLIPPAGE_RR_BREACH` · 近 14 日出現 `4` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：實際成交價重算 R/R < 2.2，確認成交前即時 R/R 紅線擋單是否正常攔截。
- 📋 **PROP-DIV3-CRYPTO_WINRATE_DROUGHT-20261227**（`CRYPTO_WINRATE_DROUGHT` · 近 14 日出現 `3` 次）
  - 涉及檔案：`scripts/crypto_daily_settle.py / crypto_portfolio.json`
  - 建議觀察方向：累計已平倉 >= 3 筆且勝率 < 30%（或近 3 筆全敗），禁止評為 GREEN，應檢視熊市濾網、量能門檻與入場時機。
