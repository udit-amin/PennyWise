# Contributing to PennyWise

Thanks for considering a contribution. PennyWise is a small project with
a few conventions worth knowing before opening a PR.

## Setup

```bash
git clone https://github.com/udit-amin/PennyWise.git
cd PennyWise
uv sync
uv run pytest -q          # needs no keys, logins or network
```

## Architecture rules of thumb

- **Tests must not hit the network, open a browser or touch real logins.**
  `tests/conftest.py` gives every test a throwaway home folder. Fake replies should copy
  the shape of real ones, with invented values. Never commit someone's real holdings,
  client codes or tokens.
- **Read-only, always.** No tool may place, change or cancel an order, even where a
  broker's login would allow it.
- **Fail loudly, never guess.** If a broker's reply or a report isn't recognised, raise a
  clear error that names fields, not values. A wrong portfolio is worse than none.
- **Only use what the user hands over.** Never search their computer for files.
- **Keep broker replies away from the assistant.** Their MCP servers send instructions
  and session ids along with data. Parse, rename and return only the data.
- **One concern per agent node.** If a node grows to do two things
  (e.g. fetch + transform), split it. The graph in
  `pennywise/graph/workflow.py` should read like a sentence.
- **Pure Python over LLM for math.** Numbers (HHI, weights, P&L) are
  computed in `analytics/`. The LLM only writes prose and picks actions.
- **Structured outputs only.** Every Claude call goes through
  `agents/_llm.py::structured_call`, which uses tool-use to guarantee
  parseable output. No regex on raw model text.

## Coding style

- Type hints everywhere except trivial locals.
- Docstrings explain *why*, not *what* (the code already says what).
- `from __future__ import annotations` at the top of new modules.
- Imports sorted: stdlib, third-party, local — blank lines between.

## Adding a broker

1. Subclass `Broker` in `pennywise/connectors/<name>.py`: `is_linked`, `holdings`,
   `positions`, `ltp`, `close`. Raise `BrokerLoginRequired` when a session ends.
2. List it in `BROKERS` in `registry.py`, and say how to link it in `_HOW_TO_LINK`.
3. Add its sign-in tools in `mcp/broker_server.py`. The data tools come for free.
4. Test sign-in, expiry, an empty account and an unrecognised reply.

## Changing what Claude does

- Tools and their descriptions are in `pennywise/mcp/`; the steps Claude follows are in
  `plugin/skills/*/SKILL.md`; the short nudge is in `PROJECT_INSTRUCTIONS.md`. Keep all
  three in step. A test checks that every tool they name exists.
- After changing `pennywise/analytics/` or the NSE list, run
  `python connector/build.py`, which refreshes the plugin's copy. A test fails if you
  forget.
- Try the change in a real Claude chat, and paste a before/after in the PR.

## Adding a command-line chat tool

1. Define a `tool_<name>(...)` pure function in `pennywise/chat.py`.
2. Add a matching entry to `TOOL_SPECS` (JSONSchema for inputs) and
   `TOOL_IMPLS` (callable).
3. Add a test in `tests/test_chat.py` patching `_snapshot` if the tool
   reads from the snapshot.
4. The system prompt in `chat.py::SYSTEM` already tells Claude to call a
   tool before stating numbers — no prompt edit needed unless the new
   tool is non-obvious to use.

## Yearly and half-yearly upkeep

- **March and September:** NSE rebalances its indices. Run
  `python connector/update_nse500.py`, then `python connector/build.py`.
- **After each Budget:** check the rates, allowance and holding period in
  `pennywise/analytics/tax.py`.

## Pull requests

- One logical change per PR.
- `uv run pytest -q` must pass.
- Update the README if user-visible behaviour changes.
- For LLM prompt changes, paste a before/after sample in the PR
  description so reviewers can sanity-check the new output shape.
