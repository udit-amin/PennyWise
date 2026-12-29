# Changelog

All notable changes to PennyWise are listed here. Entries are written as
user-facing impact; see `git log` for the full commit history.

---

## Unreleased

### Added
- **Claude plugin** (`plugin/`): portfolio allocation, risk and charts in any
  Claude chat, including on phones. Works from a holdings statement, a
  screenshot or a connected broker; no broker login, API key or server.
- **Stock research in Claude**: `find_stocks` screens the Nifty 500 and
  `research_stocks` compares the best, covering fundamentals, analysts, trend, red
  flags and portfolio fit, with chart data. A new `stock-ideas` skill has Claude
  follow every step.
- **Dashboard**: one designed page with your totals, plan, gains and losses, sectors,
  holdings and price trends, opened on your computer.
- **Plan tracker**: saves what you decide to buy and sell, and checks with your brokers
  what really went through, at what price and what is left.
- **Leave out holdings** that aren't yours ("leave out the gilt
  funds"). Remembered between chats and easy to undo.
- **Holdings review**: every share you own goes through the same health checks as a new
  idea, and says when there isn't enough data to judge.
- **Tax check**: short-term and long-term gains per holding, estimated tax on a sale
  and when waiting would cut it, from an order history report you share.
- **Summary tables** with the key numbers, which a Project's main chat can show and
  draw charts from.
- `portfolio_charts` adds biggest gains and losses, and concentration.
- **Project instructions** and ready-made prompts, so Claude reaches for PennyWise
  instead of suggesting a broker's own connector.
- **Desktop extension** (`connector/build.py`): PennyWise's tools in Claude
  Desktop, including chart-ready data and Groww holdings import.
- **Groww sign-in in the browser**, on a computer, from Claude Desktop or
  `pennywise login groww`. No API key; holdings and live prices are read-only.
- **Hands-free sign-in**: the broker's page opens by itself, and Claude notices when
  you've finished.
- **Kotak Neo** sign-in by QR code (`pennywise login kotak` or in chat).

### Changed
- Snapshot, risk, recommend and chat cover every linked broker, merged per
  symbol. Missing broker prices use the latest yfinance price.
- Holdings without a price or cost are reported instead of crashing the risk
  engine or skewing P&L.
- Some Consumer Goods holdings no longer show as sector "unknown".
- Shares bought today are counted straight away instead of after settlement, and the
  portfolio refreshes every 15 minutes while the market is open.
- Loading a portfolio is several times faster: Screener is only asked about companies
  outside NSE's list. Stock research still uses it in full.
- Company size and sector now come from NSE's own list everywhere. Outdated rupee
  cut-offs had counted some mid-size companies as large.
- Index funds are recognised by ISIN, so they no longer count as small companies.
- Screener ratios now use whole-group accounts instead of the parent company alone,
  and debt and price-to-book are no longer missing.
- MCP: `portfolio_risk` leaves commentary to the assistant, and `recommend` is
  replaced by `find_stocks` and `research_stocks`. The command line keeps it.

### Removed
- **Breaking:** Groww API-key and TOTP login (`GROWW_API_*`). Sign in again with
  `pennywise login groww`.
- **Breaking:** the FastAPI web backend with its Google OAuth, JWT and DynamoDB code, and the
  Docker files.

---

## [0.3] — Auth & login

### Added
- `pennywise login groww` — interactive wizard; choose checksum (API Key +
  Secret) or TOTP (API Key + base32 secret). Credentials stored in
  `~/.pennywise/credentials.json`.
- **TOTP auto-refresh** — PennyWise stores the base32 TOTP secret and
  generates 6-digit codes automatically at token expiry. No daily re-login
  needed for either auth method.
- Groww token auto-refresh daily at 6 AM IST for both checksum and TOTP.
- `pennywise login google` (API backend only) — Google OAuth browser flow
  for the web frontend; not required for CLI use.

---

## [0.2] — API backend

### Added
- FastAPI backend (`pennywise/api/`) with Google OAuth, DynamoDB persistence,
  and Docker Compose setup (`docker-compose up`).
- WebSocket streaming chat endpoint (`/api/chat/ws`).
- Async background job runner for the recommendation workflow
  (`/api/recommendations`).
- MCP server (`python -m pennywise.mcp.server`) exposing `portfolio_snapshot`,
  `portfolio_risk`, `fundamentals`, and `recommend` tools for use inside
  Claude Code sessions.
- Auto-generated API docs at `http://localhost:8000/docs`.

---

## [0.1] — Initial release

### Added
- `pennywise snapshot` — fetch Groww holdings + LTP, tag every ticker with
  sector / industry / market cap via Screener.in, cache to
  `~/.pennywise/snapshot.json`.
- `pennywise risk` — HHI, sector mix, market-cap mix, concentration flags,
  LLM narrative commentary.
- `pennywise recommend` — full LangGraph workflow: risk analysis → candidate
  selection → fundamentals + technicals + news (parallel) → Claude Synthesizer
  → Claude Critic (with one revision loop) → final recommendations.
- `pennywise chat` — interactive REPL with tool access to the snapshot, risk
  engine, live fundamentals, technicals, news, and the full recommendation
  workflow.
- Session persistence: chats autosaved to `~/.pennywise/chats/<id>.json`;
  most recent session resumes automatically.
- 73 offline tests.
