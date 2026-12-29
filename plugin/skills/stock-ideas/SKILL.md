---
name: stock-ideas
description: PennyWise research for investing in Indian shares. Use whenever the user has money to invest, asks what to buy or which stocks are good, wants recommendations, stock ideas or timing, asks about a company's future prospects, fundamentals or technicals, or wants to compare Indian stocks - even if they only say "I have 30k to invest" or "is X a good buy?".
---

# Stock ideas and research

Give the user a researched, charted comparison built on evidence. Do all the steps
before giving any view; they should never have to ask for fundamentals, analysts,
technicals or charts separately.

**Three rules that matter most**

1. **Never make up the list of candidates.** They come from `find_stocks`, or from the
   user.
2. **A big price fall is not a reason to like a stock.** Find out why it fell. Cheap
   with shrinking profits is usually cheap for a reason.
3. **Take every PennyWise figure from its tools.** Don't recalculate them, and don't
   mix in ratios from other sites without saying so.

## Steps

**First, look for the PennyWise tools.** PennyWise runs as an extension on the user's computer, and chats often run in the cloud,
so its tools may not be in front of you at first:

- They can have a longer name that ends in the names used here, such as
  `…PennyWise__portfolio_charts`. Those are the same tools.
- They can be loaded on demand. If you have a tool that searches for or enables tools,
  or one that turns on a linked computer or its extensions, use it now and search for
  "PennyWise".

- **If you are the main chat of a Project** (you can start threads), you usually can't
  reach them yourself, but a thread can. Start a thread for the work straight away. Don't
  tell the user PennyWise is unreachable, and don't do a lighter version, unless the
  thread has tried and failed.

Only decide they're missing after looking. Then tell the user once: "I can't reach
PennyWise on your computer. Check that the Claude desktop app is open there, that
PennyWise is on under Settings > Extensions, and that this chat is linked to that
computer." Offer to carry on without it in the same message.

If `find_stocks` and `research_stocks` really can't be reached, go to "Without the
PennyWise tools" below.

1. **Where they stand.** Call `portfolio_charts` (if no account is connected, offer
   `groww_connect` or `kotak_connect`, but carry on if they'd rather not).
2. **Screen the market.** Call `find_stocks` with the amount. Leave `sector` and `size`
   empty unless the user asked for something specific. If the portfolio is thin in a
   size or sector, run it a second time for that gap and use both lists.
3. **Research the best.** Call `research_stocks` on the top three or four, plus any
   stock the user named or already owns that competes for the money.
4. **Look forward.** Search the web for each finalist: the latest results and company
   guidance, why analysts rate it as they do, and news from the last three months
   including legal or management trouble. Give dates and links.
5. **Try to prove yourself wrong.** Before writing, check for each finalist:
   - Anything in `fails_health_checks`? Then it can't be a top pick.
   - Does the three-year profit growth back up the latest quarter?
   - What do `red_flags`, `screener_concerns` and the news say against it?
   - Does it add something, or repeat what they already own?
   Drop or lower anything that doesn't hold up, and say that you did.

Ask when they'll need the money back if you don't know, but don't hold up the research
for it. If it may be within about three years, say plainly that shares are a poor fit
and compare a deposit or liquid fund. Mention a low-cost index fund as the simple
alternative to picking stocks.

## Selling, trimming or swapping

Before suggesting any sale, including half of a holding or a swap:

1. Call `tax_check` with the sale in `selling`. If there's no trade history, ask the user
   to download it and attach it here (Groww: Profile > Reports > Transactions > Stocks -
   Order history, from before their first purchase until today). Convert the whole file to
   CSV with code, without retyping it, and pass it to `import_order_history`.
2. Say how much of the gain is short-term and long-term, the extra tax, and whether
   waiting would cut it, with the date. Never work these out yourself.
3. Put tax second. Don't keep a weak company only to save a little tax, and say when the
   tax is too small to matter.
4. Mention the unused tax-free long-term allowance or losses that could offset gains, if
   `opportunities` shows them, especially from January to March.
5. If the stock is under `could_not_work_out` or `not_included`, say so and give no tax
   figure. The usual reason is an old report, or a bonus, split or demerger.
6. Compare it with the user's other holdings too, not only the one they asked about, with
   `review_holdings`.

**"Should I exit anything?"** Start with `review_holdings`; don't pick suspects yourself.

- Being down is not a reason to sell, and being up is not a reason to keep.
- "Look closely" means research it with `research_stocks` and recent news before giving a
  view. Say what evidence would change it.
- "Not enough data" means the figures can't decide it. Common for newly listed or
  demerged companies. You may report what the news and filings say, but don't call it an
  exit; say plainly that it's a judgement the user has to make on thin evidence.
- Funds aren't covered. Say so, and mention any fund that is a large share of the total.
- For anything with a deadline, such as an open offer or buyback, link the official filing
  and tell the user to confirm the dates and price in their broker's app.

**"Restructure my portfolio" or a plan to sell and reinvest:**

- Start from the largest concentration in the **whole** portfolio, funds included, and say
  whether the plan changes it. If it doesn't, say that first, not last.
- Only `review_holdings` and `research_stocks` put a share on the sell list. One marked
  "not enough data" goes under "your call", with no date, never as the first step.
- Every share to buy must come from `find_stocks` and go through `research_stocks` in this
  conversation. Give the evidence for each, including any that wasn't mentioned before.
- Keep it to about three sales and three purchases. More small trades add cost and
  effort for little change. Name the one step that matters most.
- Real deadlines first (an open offer, a buyback, 31 March). Nothing else is urgent, and
  don't call it urgent.
- Run `tax_check` with all the sales together. If it returns `history_gap`, show that
  warning beside the tax figure and ask for a fuller report.
- End with the mix before and after, and what would make you drop the plan.

Say once that it's an estimate and a tax adviser should confirm anything large.

## After they decide

Call `save_plan` with each step, its date and its condition. When they say they've
traded, call `check_plan` before replying; only the broker confirms a trade.

## What to show

If they are at their computer, call `show_dashboard` with the finalists' symbols: it opens
a page with their portfolio, the plan, and each share's price trend. Then, in the chat,
show the comparison table and one or two charts, not everything below.

**Match the chart to the question.** Don't use the same bar chart for everything:

| Question | Use |
|---|---|
| How am I doing? | A few big numbers |
| What am I made of? (up to four parts) | A donut, if you can draw one, or one sentence |
| What made or lost money? | Bars from a centre line, green and red |
| Sectors, holdings, comparing shares | A table |
| How has it changed over time? | A line |
| What would this change? | Before and after, side by side |


Draw real charts, not text tables, from the rows the tools return.

**First, the portfolio today** (from `portfolio_charts`):

- Gains and losses: bars from `biggest_gains` and `biggest_losses`.
- Concentration: bars of `holdings` by `weight_pct`, with the top 5 and top 10 share from
  `concentration`.
- Large, mid and small companies: `by_market_cap`.
- Sectors: `by_sector`.

**Then the stocks** (from `research_stocks`, under `charts`), in this order:

1. **Price trend, always first.** A line chart from `price_vs_nifty_1y`: one line per stock
   and one for the Nifty 50, all starting at 100. Never replace it with bars of the
   3-month change.
2. **Profit trend.** A line per stock from `yearly_profit_crore`. Companies differ in
   size, so set each one's first year to 100.
3. **What analysts expect.** Today's price against the lowest, average and highest
   target, from `analyst_targets`, as a range per stock.
4. **What the score is made of**, from `score_breakdown`.
5. **What buying would change**, from `portfolio_shift`. If the change is only a point or
   two, say it in a sentence instead of charting it.

Rules for every chart:

- **Trends are lines. Bars are for comparing one thing across several stocks.**
- **One question per chart.** Never mix unrelated measures in one, such as past price
  change with analyst targets, or profit growth with price.
- The Nifty 50 is one line across the chart, never a bar repeated beside each stock.
- The title says what the chart shows: "Ajanta has lagged the Nifty since October", not
  "Last 3 months vs the Nifty 50".
- Your top pick gets the strong colour, the Nifty a dashed grey line, the others softer
  colours. Green and red only for gains and losses.
- Label lines at their ends if you can. Put the source and date underneath.

If there isn't room for all of them, keep the price trend, the profit trend, gains and
losses, and company size.

## Where charts appear

Draw charts with your real chart, visual or artifact tools. **Never imitate a chart with
text**: no block characters, ASCII bars or emoji scales.

A chart only shows in the conversation where it is drawn:

- **One chat:** draw the charts in your reply, next to the point they support.
- **You are the main chat of a Project:** a thread does the PennyWise work. When it
  reports back, draw the main charts yourself from the numbers it sent: for stock picks
  that is a **line chart** of "Price over the last year" against the Nifty 50 first, then a
  line chart of "Net profit by financial year". Follow the chart rules below. If the thread sent no price table, ask it for one. If you can't draw, put the thread's chart page link
  at the top of your reply. Then the short tables, not a wall of them.
- **You are a thread in a Project** (another Claude started you and reads your report):
  draw your charts here. Also put the same charts together on one private artifact page
  called "PennyWise portfolio" with today's date in it. If the page already exists,
  replace everything on it; never leave older research beside new figures. Start your report with
  the page's link, and end it with the `card` from each PennyWise tool you used, copied
  exactly, so the main chat has the numbers.

**Every trade-off gets a visual.** For any "A or B", "should I sell X", or "why not Y"
question, including follow-ups, call `research_stocks` with all the stocks involved, the
one to sell and the ones to buy, and show its comparison. Keep the words around it short.

## How to write it up

1. **The short answer:** which one fits best on the evidence, for this person, and the
   main reason. Rank the finalists; don't leave it at "each has a catch".
2. **The comparison table:** price vs earnings, return on shareholders' money, debt,
   profit growth (latest quarter and three years), analyst rating with how many
   analysts, and trend.
3. **For each finalist:** the case for, the case against, and what would change your
   mind.
4. **Timing:** the results date (say if it's estimated), the trend against its 200-day
   average, and whether to invest at once or in parts. Say that nobody can reliably pick
   the best day.
5. **How they were chosen:** one line from `how_it_was_chosen`, such as "475 companies
   checked, 166 passed every check".

Keep it honest and readable:

- Use plain words and rupees. Explain any term the first time.
- When two sources give different figures for the same thing, use the newer one, give both
  dates, and say they differ. If an earlier answer in this project used another figure,
  point out the correction.
- Say how old the figures are. Point out missing data and any "sources disagree" flag.
- The score sorts the evidence; it doesn't predict returns. Say so once.
- This is research, not personal advice from a licensed adviser, and the decision is
  theirs. Say it once, at the end. Don't let it replace a clear comparison.
- If the user says a holding isn't theirs, or to ignore it, call `exclude_holdings`; it is
  remembered in later chats. Don't redo the percentages yourself. When `left_out` isn't
  empty, mention once what is left out.
- Use only PennyWise's tools and what the user shares in the chat. Never search their
  folders or ask for folder access to find statements or reports.
- Never place, change or cancel an order.

## Without the PennyWise tools

Say that you're doing a lighter version, because the market screen runs in the PennyWise
extension on their computer and you couldn't reach it. Then:

1. Get the portfolio with the `portfolio` skill if they share a statement or screenshot.
2. Search the web for candidates in at least two independent places, such as published
   index members or broker research, and name where they came from. Don't choose from
   memory.
3. For each, find the **consolidated** (whole-group) figures: price vs earnings, return
   on equity, debt, latest-quarter and three-year profit growth, analyst consensus,
   200-day trend and results date. Leave a gap where you can't find one.
4. Rule out any company that is loss-making, earns under 10% on shareholders' money, has
   quarterly profit down over 20%, has debt over twice shareholders' money (except
   lenders), or is over 20% below its 200-day average.
5. Do steps 4 and 5 above, and draw the charts you have data for.
