# Codex Usage

Codex Usage is a local Codex plugin that estimates token usage, Codex credits, and API-dollar equivalent cost from Codex session JSONL files.

It reads the latest `token_count` event under `~/.codex/sessions`.

It does not print prompts, assistant messages, tool outputs, environment variables, or auth data.
By default it prints only the session filename, not the absolute path.

## Run Directly

```bash
python3 plugins/codex-usage/scripts/codex_usage.py
```

## Install Locally

This repository includes a shareable marketplace file at `.agents/plugins/marketplace.json`.

From this repository root:

```bash
codex plugin marketplace add .
codex plugin add codex-usage@codex-usage-local
```

Start a new Codex thread after installing so Codex picks up the plugin skill.

## Notes

- The exact cost of an assistant answer is only available after that answer is written.
- Reported dollars are API-equivalent estimates, not a Codex invoice.
- Codex subscription/workspace usage is credit-based and plan-dependent.
- `--session` paths are restricted to `~/.codex/sessions` to avoid using the tool as a general file reader.
- Update `scripts/codex_usage.py` if OpenAI publishes new pricing.
