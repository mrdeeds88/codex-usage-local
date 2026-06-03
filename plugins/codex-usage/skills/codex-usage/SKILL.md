---
name: codex-usage
description: Report Codex token usage, estimated Codex credits, and API-dollar equivalent from local session JSONL files. Use when the user asks for Codex cost, usage, tokens, credits, rate card, last request cost, session cost, or per-prompt/request estimates.
---

# Codex Usage

Use this skill when the user asks about Codex token usage or estimated cost.

## What It Can Report

- Latest completed Codex token-count event.
- Latest event for a specific session file.
- Aggregate session totals from `total_token_usage` when available.
- Estimated Codex credits using the token-based Codex rate card.
- Estimated API-dollar equivalent using public API token prices.

## Important Limits

- Codex logs token usage after a request. A message cannot know its own final cost until after it has been written.
- The script only prints token counts, estimates, model, timestamp, and a session filename by default. It does not print prompts, assistant messages, tool outputs, environment variables, or auth data.
- `--session` paths are restricted to files under `~/.codex/sessions`; use `--include-path` only when the user explicitly wants the absolute path.
- Treat reported dollars as API-equivalent estimates, not a bill. Codex subscription/workspace billing is credit-based and plan-dependent.
- Pricing changes over time. Use `scripts/codex_usage.py --show-rates` to see the local rate table, and update it if OpenAI publishes new rates.

## Usage

From the plugin root:

```bash
python3 scripts/codex_usage.py
```

Useful options:

```bash
python3 scripts/codex_usage.py --session latest
python3 scripts/codex_usage.py --session /absolute/path/to/rollout.jsonl
python3 scripts/codex_usage.py --include-path
python3 scripts/codex_usage.py --json
python3 scripts/codex_usage.py --show-rates
```

## Response Guidance

When reporting results, include the model, timestamp, token counts, estimated Codex credits, and estimated API-dollar equivalent. Also mention that the value is based on the latest logged `token_count` event.
