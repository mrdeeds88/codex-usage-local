# Codex Limit Meter

Codex Limit Meter is a local Codex plugin that shows the live weekly Codex usage limit for the signed-in ChatGPT account.

It reads the documented local `codex app-server` JSON-RPC API:

- `account/read` for account context.
- `account/rateLimits/read` for live rate-limit buckets.

The meter selects the `codex` bucket from `rateLimitsByLimitId` when available, chooses the weekly window, and renders a compact card matching the provided reference: title, progress bar, percent used, and reset countdown.

## Run Directly

From this repository root:

```bash
python3 plugins/codex-limit-meter/scripts/codex_limit_meter.py
python3 plugins/codex-limit-meter/scripts/codex_limit_meter.py --json
python3 plugins/codex-limit-meter/scripts/codex_limit_meter.py --html-out /tmp/codex-limit-meter.html
```

Use a fixture without starting `codex app-server`:

```bash
python3 plugins/codex-limit-meter/scripts/codex_limit_meter.py \
  --fixture plugins/codex-limit-meter/tests/fixtures/weekly-rate-limits.json
```

## Install On Another Mac

Prerequisites:

- Codex CLI is installed and available as `codex`.
- The user is signed in to Codex with ChatGPT, not only an API key.
- This repository is cloned on the Mac.

From this repository root:

```bash
codex plugin marketplace add .
codex plugin add codex-limit-meter@codex-usage-local
```

Start a new Codex thread after installing so Codex picks up the plugin skill.

## Notes

- Enterprise Analytics API is not used for the live card because it returns historical daily or weekly reporting buckets and can lag.
- For usage-based Enterprise or Business seats where no fixed weekly window is returned, the plugin shows a credit-based state instead of inventing a quota.
- The script does not read prompts, assistant messages, tool outputs, environment variables, or browser cookies.
- The card HTML is written only when `--html` or `--html-out` is requested.
