#!/usr/bin/env python3
"""Estimate Codex token usage cost from local session JSONL files."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
SESSIONS_DIR = CODEX_HOME / "sessions"
CONFIG_FILE = CODEX_HOME / "config.toml"

MODEL_RATES: dict[str, dict[str, float]] = {
    "gpt-5.5": {
        "codex_input_credits_per_m": 125.0,
        "codex_cached_input_credits_per_m": 12.5,
        "codex_output_credits_per_m": 750.0,
        "api_input_usd_per_m": 5.0,
        "api_cached_input_usd_per_m": 0.5,
        "api_output_usd_per_m": 30.0,
    },
    "gpt-5.4": {
        "codex_input_credits_per_m": 62.5,
        "codex_cached_input_credits_per_m": 6.25,
        "codex_output_credits_per_m": 375.0,
        "api_input_usd_per_m": 2.5,
        "api_cached_input_usd_per_m": 0.25,
        "api_output_usd_per_m": 15.0,
    },
    "gpt-5.4-mini": {
        "codex_input_credits_per_m": 18.75,
        "codex_cached_input_credits_per_m": 1.875,
        "codex_output_credits_per_m": 113.0,
        "api_input_usd_per_m": 0.75,
        "api_cached_input_usd_per_m": 0.075,
        "api_output_usd_per_m": 4.5,
    },
}


@dataclass
class Usage:
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    reasoning_output_tokens: int
    total_tokens: int

    @classmethod
    def from_payload(cls, data: dict[str, Any]) -> "Usage":
        return cls(
            input_tokens=int(data.get("input_tokens") or 0),
            cached_input_tokens=int(data.get("cached_input_tokens") or 0),
            output_tokens=int(data.get("output_tokens") or 0),
            reasoning_output_tokens=int(data.get("reasoning_output_tokens") or 0),
            total_tokens=int(data.get("total_tokens") or 0),
        )


def latest_session_file() -> Path:
    files = sorted(SESSIONS_DIR.glob("**/*.jsonl"), key=lambda path: path.stat().st_mtime)
    if not files:
        raise SystemExit(f"No Codex session files found under {SESSIONS_DIR}")
    return files[-1]


def resolve_session_path(raw_session: str) -> Path:
    if raw_session == "latest":
        return latest_session_file()

    path = Path(raw_session).expanduser().resolve()
    sessions_root = SESSIONS_DIR.resolve()
    if not path.is_relative_to(sessions_root):
        raise SystemExit(f"Session path must be under {sessions_root}")
    if path.suffix != ".jsonl":
        raise SystemExit("Session path must point to a .jsonl file")
    return path


def iter_jsonl(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                yield {"type": "parse_error", "line_number": line_number}


def find_latest_token_count(path: Path) -> dict[str, Any]:
    latest: dict[str, Any] | None = None
    model = "unknown"
    for record in iter_jsonl(path):
        payload = record.get("payload") or {}
        if record.get("type") == "session_meta":
            model = payload.get("model") or payload.get("model_provider") or model
        if payload.get("type") == "token_count":
            latest = record
            latest.setdefault("payload", {}).setdefault("info", {})
            latest["model"] = model
    if latest is None:
        raise SystemExit(f"No token_count events found in {path}")
    return latest


def current_config_model() -> str | None:
    if not CONFIG_FILE.exists():
        return None
    for line in CONFIG_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("model ="):
            return line.split("=", 1)[1].strip().strip('"')
    return None


def normalize_model(model: str) -> str:
    lowered = model.lower()
    if lowered in MODEL_RATES:
        return lowered
    if lowered.startswith("gpt-5.5"):
        return "gpt-5.5"
    if lowered.startswith("gpt-5.4-mini"):
        return "gpt-5.4-mini"
    if lowered.startswith("gpt-5.4"):
        return "gpt-5.4"
    return "gpt-5.5"


def estimate(usage: Usage, model: str) -> dict[str, float]:
    rates = MODEL_RATES[normalize_model(model)]
    non_cached_input = max(usage.input_tokens - usage.cached_input_tokens, 0)
    credits = (
        non_cached_input * rates["codex_input_credits_per_m"]
        + usage.cached_input_tokens * rates["codex_cached_input_credits_per_m"]
        + usage.output_tokens * rates["codex_output_credits_per_m"]
    ) / 1_000_000
    usd = (
        non_cached_input * rates["api_input_usd_per_m"]
        + usage.cached_input_tokens * rates["api_cached_input_usd_per_m"]
        + usage.output_tokens * rates["api_output_usd_per_m"]
    ) / 1_000_000
    return {
        "codex_credits": credits,
        "api_usd_equivalent": usd,
        "non_cached_input_tokens": float(non_cached_input),
    }


def format_timestamp(raw: str | None) -> str:
    if not raw:
        return "unknown"
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    return dt.astimezone().isoformat(timespec="seconds")


def build_report(path: Path, *, include_path: bool) -> dict[str, Any]:
    event = find_latest_token_count(path)
    info = event["payload"]["info"]
    usage = Usage.from_payload(info.get("last_token_usage") or {})
    total_usage = Usage.from_payload(info.get("total_token_usage") or {})
    model = event.get("model")
    if not model or model == "unknown" or model == "openai":
        model = current_config_model() or "gpt-5.5"
    last_estimate = estimate(usage, model)
    total_estimate = estimate(total_usage, model)
    report = {
        "session_name": path.name,
        "timestamp": format_timestamp(event.get("timestamp")),
        "model": model,
        "rate_model": normalize_model(model),
        "last_token_usage": usage.__dict__,
        "last_estimate": last_estimate,
        "total_token_usage": total_usage.__dict__,
        "total_estimate": total_estimate,
        "note": "Estimates are based on the latest logged token_count event. Dollars are API-equivalent estimates, not a Codex bill.",
    }
    if include_path:
        report["session_file"] = str(path)
    return report


def print_human(report: dict[str, Any]) -> None:
    last = report["last_token_usage"]
    last_estimate = report["last_estimate"]
    total = report["total_token_usage"]
    total_estimate = report["total_estimate"]

    print("Codex usage estimate")
    print(f"Session: {report['session_name']}")
    if "session_file" in report:
        print(f"Session file: {report['session_file']}")
    print(f"Timestamp: {report['timestamp']}")
    print(f"Model: {report['model']} (rates: {report['rate_model']})")
    print()
    print("Latest request:")
    print(f"  Input tokens: {last['input_tokens']:,}")
    print(f"  Cached input tokens: {last['cached_input_tokens']:,}")
    print(f"  Output tokens: {last['output_tokens']:,}")
    print(f"  Reasoning output tokens: {last['reasoning_output_tokens']:,}")
    print(f"  Total tokens: {last['total_tokens']:,}")
    print(f"  Estimated Codex credits: {last_estimate['codex_credits']:.4f}")
    print(f"  Estimated API USD equivalent: ${last_estimate['api_usd_equivalent']:.6f}")
    print()
    print("Session total so far:")
    print(f"  Total tokens: {total['total_tokens']:,}")
    print(f"  Estimated Codex credits: {total_estimate['codex_credits']:.4f}")
    print(f"  Estimated API USD equivalent: ${total_estimate['api_usd_equivalent']:.6f}")
    print()
    print(report["note"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", default="latest", help="'latest' or an absolute session JSONL path")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    parser.add_argument("--include-path", action="store_true", help="Include the absolute session file path")
    parser.add_argument("--show-rates", action="store_true", help="Print the local rate table and exit")
    args = parser.parse_args()

    if args.show_rates:
        print(json.dumps(MODEL_RATES, indent=2, sort_keys=True))
        return

    path = resolve_session_path(args.session)
    report = build_report(path, include_path=args.include_path)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_human(report)


if __name__ == "__main__":
    main()
