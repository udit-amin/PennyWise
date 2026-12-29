# PennyWise

> Portfolio analysis for retail Indian investors on Groww, Kotak Neo or any NSE
> broker. See your allocation, risk and charts in Claude, on a phone or a
> computer, without giving anyone your broker login.

## Pick a version

| | For | Needs |
|---|---|---|
| **[Claude plugin](#claude-plugin)** | Any device, phones included | A Claude account |
| **Desktop extension** | Signing in to Groww or Kotak Neo, and live fundamentals, in Claude Desktop | A computer |
| **Command line** | Recommendations and a terminal chat | Python and an Anthropic API key |

## Claude plugin

Share a holdings statement or a screenshot and ask *"How is my portfolio doing?"*.
Claude reads the holdings, runs PennyWise's analysis inside the chat and draws
the charts. There is no PennyWise server, and the plugin contains no order tools.

It holds two skills: `portfolio` reviews what you own, and `stock-ideas` researches
what to buy, sell or swap.

To set it up:

1. On Claude's [plugins page](https://claude.ai/customize/plugins), choose
   **Add > Add marketplace**, enter `udit-amin/PennyWise` and add **PennyWise**. Or choose
   **Add > Upload plugin** and pick `pennywise-plugin.zip`.
2. For a Claude Project, paste in **[PROJECT_INSTRUCTIONS.md](PROJECT_INSTRUCTIONS.md)**.
3. Attach a holdings statement (in Groww: **Profile > Reports > Holdings > Stocks -
   Holdings statement**) or screenshots, and ask away.

With the desktop extension installed too, it uses your live broker data instead.

Stocks outside NSE's 500 largest have no bundled sector, so Claude assigns one
and says so. Refresh the list after NSE rebalances in March and September:

```bash
python connector/update_nse500.py
```

## Desktop extension

```bash
python connector/build.py      # → dist/pennywise.mcpb, double-click to install
```

This also builds `dist/pennywise-plugin.zip`. Install both: the extension supplies the
data, and the plugin tells Claude how to use it. Then ask, for example:

- *Connect my Groww and Kotak Neo, then show my portfolio.*
- *I have ₹30,000 to invest. Find me good prospects.*
- *Should I exit anything?* · *What tax would I pay if I sold half my Infosys?*
- *Leave out the gilt funds, they aren't mine.*
- *Show my dashboard.* · *I bought the Infosys shares. What's next?*

```mermaid
graph LR
    You -->|ask| C[Claude<br/>conversation · charts]
    C <-->|read-only tools| P[PennyWise extension<br/>on your computer]
    P --> G[Groww<br/>browser login]
    P --> K[Kotak Neo<br/>QR login]
    P --> M[Market data<br/>Yahoo Finance · Screener · NSE list]
```

```
PennyWise
├── portfolio_snapshot · portfolio_risk · portfolio_charts
├── find_stocks · research_stocks · review_holdings · fundamentals
├── import_order_history · tax_check · exclude_holdings
├── show_dashboard · save_plan · check_plan · update_plan_step
├── groww_*   connect · import_holdings · status · disconnect · holdings · positions · prices
└── kotak_*   connect · status · disconnect · holdings · positions · prices
```

Signing in opens the broker's page by itself, and Claude notices when you're done:

- **Groww:** sign in and press Allow. No API key or subscription. Logins end at 6 AM
  India time. Without a login you can share a statement or screenshot instead;
  imports are used for 12 hours.
- **Kotak Neo:** scan the QR code from **Profile > Web Login** in its app. It needs your
  5-character client code the first time. Shares, ETFs and mutual funds are covered.

PennyWise never sees your password, PIN or OTP.

PennyWise has no order tools. What it stores is in
`~/.pennywise/credentials.json`, readable only by you.

### How stock ideas are found

`find_stocks` starts from the whole Nifty 500, not a hand-picked list. It drops
companies that lose money, earn under 10% on shareholders' money, have falling
profits, heavy debt or weak analyst ratings, or are still falling hard. The rest
get a score from quality (30), growth (25), value (20), analysts (15) and trend
(10). How far a price has fallen is not an input. `research_stocks` then compares
the best few, with red flags, analyst targets, results dates, portfolio fit and
chart data. The score sorts evidence; it does not predict returns.

Figures come from Yahoo Finance and are cross-checked against Screener.in's
consolidated accounts.

`review_holdings` puts every share you own through the same checks. A loss alone never
counts against one, and companies with too little published data are marked "not enough
data" instead of judged. Mutual funds and ETFs count towards your total, but PennyWise
doesn't look inside them, so sector and size figures cover direct shares only.

### Plans and trades

`save_plan` remembers what you decided, with dates and conditions. `check_plan` then asks
your brokers what really happened: how many shares, at what price, and what is left. A
step is done only when the broker shows the trade. Shares bought today are counted straight
away, though brokers list them as holdings only after settlement.

The brokers' logins show only the current day's trades, so ask for a check on the day you
trade. Each one is written down and also used for the tax check. Changes PennyWise can't
explain are pointed out. Kotak Neo trades made today can't be read yet. PennyWise can't
watch prices or send alerts.

### The dashboard

`show_dashboard` opens one page in your browser with your totals, plan, what you own, gains
and losses, sectors, every holding, and price trends for the shares you're discussing. It
is a file on your computer (`~/.pennywise/dashboard.html`), readable only by you.

### Tax on a sale

Groww's login doesn't share past trades. Attach Groww's order history report to the chat
and `tax_check` splits each holding into short-term and long-term gains, estimates the
tax on a sale and shows when waiting would cut it. Purchases are matched oldest first. If
the trades don't add up to what you hold, because of an old report or a bonus, split or
demerger, it says so and gives no figure. Start the report before your very first
purchase, or it warns that the year's totals are incomplete. It is an estimate, not a tax
return, and uses the rates for tax year 2026-27.

PennyWise never looks for files on your computer. It reads a report only when you share it.

### About the Groww login

PennyWise signs in to Groww's own connector (`mcp.groww.in`) at the address Groww
[publishes for apps on a computer](https://tech.groww.in/building-groww-mcp-a-technical-deep-dive-into-ai-powered-portfolio-intelligence-beea42be67f1).

- Groww's page asks for permission to place orders, and there is no read-only
  choice. PennyWise only reads holdings, positions and prices, but anyone who got
  hold of the saved login could do more, so keep it on your own computer.
- The login link only opens on the computer running PennyWise, so it can't be hosted on a
  server. Claude's cloud and phone chats can reach the extension only while that
  computer is linked and the Claude desktop app is open.
- Groww allows 5 logins at a time, and PennyWise can't end one early. A working login is
  reused, so don't disconnect without a reason.
- Groww could change this without notice. PennyWise checks before opening the
  login page and says so if it no longer works.

## Command line

```
$ uv run pennywise chat

you: am I over-concentrated?
pennywise: Yes — Financial Services is 34.5% of your stock book (HHI 0.21,
borderline "concentrated"). Your top holding, RECLTD, is 12.3%. Banks
alone are 22%. Trimming RECLTD to ~10% and adding one IT or Healthcare
name (both currently <3%) would bring HHI under 0.15.
```

```bash
git clone https://github.com/udit-amin/PennyWise.git
cd PennyWise
uv sync
echo "ANTHROPIC_API_KEY=sk-ant-…" >> .env

pennywise login groww      # sign in in the browser; or: pennywise login kotak
pennywise snapshot         # fetch + tag your holdings (~20s)
pennywise chat             # ask anything
```

| Command | What it does |
|---|---|
| `pennywise login groww` | Sign in to Groww in the browser. |
| `pennywise login kotak` | Sign in to Kotak Neo by scanning a QR code with its app. |
| `pennywise snapshot` | Read holdings from every linked broker, merge them per symbol, add prices, sector and market cap, and save to `~/.pennywise/snapshot.json`. |
| `pennywise risk` | HHI, sector mix, market-cap mix and gaps, with commentary. |
| `pennywise recommend` | The full workflow: candidates → fundamentals → technicals → news → synthesis → critique. Its candidates come from a short built-in list; for a whole-market screen use `find_stocks` in Claude. |
| `pennywise chat` | Interactive chat with tool access to your portfolio. |
| `pennywise mcp` | Run the desktop extension's server for other local MCP clients (`--only groww` or `--only kotak` for one broker). |

### Recommendation pipeline

```mermaid
graph TD
    A[Snapshot<br/>holdings + Screener tags] --> B[Risk engine<br/>HHI · sector · mcap · gaps]
    B --> C[Candidate picker<br/>short built-in list]
    C --> D[Fundamentals<br/>Screener.in]
    D --> E[Technicals<br/>yfinance]
    E --> F[News<br/>Moneycontrol RSS]
    F --> G[Synthesizer<br/>Claude + extended thinking]
    G --> H[Critic<br/>Claude + extended thinking]
    H -- revise --> G
    H -- accept --> I[Final recommendations]

    style G fill:#7c5cff,color:#fff
    style H fill:#7c5cff,color:#fff
```

### Session persistence

Every chat is autosaved to `~/.pennywise/chats/<id>.json` after every turn. `pennywise chat` resumes the most recent session by default.

In-REPL commands:

```
/help       list commands
/new        start a fresh session
/sessions   list saved sessions, newest first
/load <id>  resume a specific session
/where      path to the current session file
/verbose    toggle tool-call tracing
/quit       exit
```

### Chat tools

Claude is wired up with seven deterministic tools:

| Tool | Source | Speed |
|---|---|---|
| `get_holdings` | snapshot | instant |
| `get_risk_metrics` | snapshot | instant |
| `analyze_ticker(symbol)` | snapshot | instant |
| `fetch_technicals(symbol)` | yfinance (live) | ~2-4s |
| `fetch_fundamentals(symbol)` | Screener.in (live) | ~1-2s |
| `fetch_news(symbol)` | Moneycontrol RSS (live) | ~1-2s |
| `list_recommendations(focus)` | full LangGraph workflow | ~30s |

Live tools accept any NSE symbol — held or not. Questions like *"should I
buy INFY?"* trigger fundamentals + technicals fetches and a real,
signal-cited answer.

```bash
pennywise chat                 # resume most recent session
pennywise chat --new           # start fresh
pennywise chat --session <id>  # resume a specific session
pennywise chat --verbose       # trace every tool call
pennywise chat --no-reasoning  # skip extended thinking
```

## Configuration

Only the command line needs settings. They live in `.env` (copy from
`.env.example`):

| Var | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required for `risk`, `recommend`, `chat`. |
| `PENNYWISE_LLM_MODEL` | `claude-opus-4-7` | Claude model id. Sonnet-class models also work and cost ~3× less. |
| `PENNYWISE_REASONING_EFFORT` | `medium` | Adaptive-thinking effort for Synthesizer / Critic (`low` / `medium` / `high`). |
| `PENNYWISE_HHI_FLAG` | `0.25` | HHI threshold for the "concentrated" flag. |
| `PENNYWISE_TOP_NAME_FLAG` | `0.20` | Single-name weight that triggers a TRIM suggestion. |
| `PENNYWISE_LARGE_CAP_FLOOR_CR` | `80000` | Large-cap cut-off for companies outside the Nifty 500 list. |
| `PENNYWISE_MID_CAP_FLOOR_CR` | `28000` | Mid-cap cut-off for companies outside the Nifty 500 list. |

Refresh the market-cap floors biannually from
[amfiindia.com → Categorization of Stocks][amfi].

[amfi]: https://www.amfiindia.com/research-information/other-data

## Tests

```bash
uv run pytest -q
```

All tests run offline, with mocked HTTP responses and inline fixtures.

## Project layout

```
plugin/                    # Claude plugin: two skills, offline script, NSE 500 list
connector/                 # builds both packages; refreshes the NSE list
pennywise/
├── mcp/                   # desktop extension: tools and per-broker sub-servers
├── connectors/
│   ├── broker.py          # the interface every broker implements
│   ├── registry.py        # which brokers exist and which are linked
│   ├── groww_account.py   # Groww browser login
│   ├── groww_import.py    # Groww holdings from a statement
│   ├── kotak.py           # Kotak Neo QR login
│   ├── hosted.py          # client for the brokers' own MCP servers
│   └── …                  # screener / yfinance / moneycontrol
├── research.py            # market screen, stock research, holdings review
├── trades.py              # reads an order history report you share
├── tagging.py             # build_snapshot(): holdings + prices + sectors
├── listings.py            # NSE's sector and size for each company
├── exclusions.py          # holdings you've asked to leave out
├── cards.py               # short summary tables
├── dashboard.py           # the designed page, drawn as plain HTML and SVG
├── tracker.py             # the plan, and trades confirmed by the brokers
├── signin.py              # opens the page, notices when you're done
├── credentials.py · snapshot.py   # what's kept in ~/.pennywise
├── analytics/             # pure-Python maths (risk, charts, tax); copied into the plugin
└── cli.py · chat.py · agents/ · graph/   # command line and its workflow
```

## License

MIT — see [LICENSE](LICENSE).

## Disclaimer

PennyWise is a research prototype. It is **not** investment advice. Read
every recommendation critically before acting on it; the LLM can be
confidently wrong, which is exactly why every claim is wired back to a
tool call you can audit.
