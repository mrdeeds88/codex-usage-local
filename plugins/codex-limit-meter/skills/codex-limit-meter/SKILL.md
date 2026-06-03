---
name: codex-limit-meter
description: Show the live Codex weekly usage limit, percent used, and reset countdown for the signed-in ChatGPT account.
---

# Codex Limit Meter

Use this skill when the user asks for their Codex app usage limit, weekly reset period, enterprise seat usage meter, or a compact usage-limit card.

## What It Does

- Reads live rate-limit data from `codex app-server`.
- Calls `account/rateLimits/read`.
- Selects the `codex` bucket from `rateLimitsByLimitId` when present.
- Chooses the weekly window from `primary` or `secondary` by preferring a 10,080 minute window, then falling back to the longest returned window.
- Renders the compact weekly card when HTML is requested.

## Usage

From the plugin root:

```bash
python3 scripts/codex_limit_meter.py
python3 scripts/codex_limit_meter.py --json
python3 scripts/codex_limit_meter.py --html-out /tmp/codex-limit-meter.html
```

From this repository root:

```bash
python3 plugins/codex-limit-meter/scripts/codex_limit_meter.py
```

## Response Guidance

When reporting results, include:

- Percent used.
- Reset countdown.
- Plan type when returned.
- A note if the account is credit-based instead of fixed weekly-limit based.

Do not claim the value is a bill or invoice. It is the live app-server rate-limit snapshot for the signed-in Codex account.
