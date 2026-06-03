#!/usr/bin/env python3
"""Show the live Codex weekly usage limit from codex app-server."""

from __future__ import annotations

import argparse
import html
import json
import select
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


APP_SERVER_CLIENT_INFO = {
    "name": "codex_limit_meter",
    "title": "Codex Limit Meter",
    "version": "0.1.0",
}
WEEKLY_WINDOW_MINS = 7 * 24 * 60
USAGE_BASED_PLANS = {
    "enterprise_cbp_usage_based",
    "self_serve_business_usage_based",
}


class CodexAppServerError(RuntimeError):
    """Raised when the Codex app-server JSON-RPC boundary fails."""


class AppServerClient:
    def __init__(self, codex_command: str, timeout: float) -> None:
        self.codex_command = codex_command
        self.timeout = timeout
        self.proc: subprocess.Popen[str] | None = None
        self.next_id = 1

    def __enter__(self) -> "AppServerClient":
        self.proc = subprocess.Popen(
            [self.codex_command, "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def initialize(self) -> None:
        self.request(
            "initialize",
            {
                "clientInfo": APP_SERVER_CLIENT_INFO,
                "capabilities": {"experimentalApi": True},
            },
        )
        self.notify("initialized", {})

    def request(self, method: str, params: Any = None) -> Any:
        request_id = self.next_id
        self.next_id += 1
        message: dict[str, Any] = {"id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)
        return self._read_response(request_id)

    def notify(self, method: str, params: Any = None) -> None:
        message: dict[str, Any] = {"method": method}
        if params is not None:
            message["params"] = params
        self._send(message)

    def _send(self, message: dict[str, Any]) -> None:
        if self.proc is None or self.proc.stdin is None:
            raise CodexAppServerError("codex app-server is not running")
        self.proc.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()

    def _read_response(self, request_id: int) -> Any:
        if self.proc is None or self.proc.stdout is None:
            raise CodexAppServerError("codex app-server is not running")
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                stderr = self._read_stderr()
                raise CodexAppServerError(
                    f"codex app-server exited with code {self.proc.returncode}: {stderr}"
                )
            remaining = max(deadline - time.monotonic(), 0.05)
            readable, _, _ = select.select([self.proc.stdout], [], [], remaining)
            if not readable:
                continue
            line = self.proc.stdout.readline()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if payload.get("id") != request_id:
                continue
            if "error" in payload:
                raise CodexAppServerError(json.dumps(payload["error"], sort_keys=True))
            return payload.get("result")
        raise CodexAppServerError(f"timed out waiting for response id {request_id}")

    def _read_stderr(self) -> str:
        if self.proc is None or self.proc.stderr is None:
            return ""
        try:
            return self.proc.stderr.read().strip()
        except OSError:
            return ""


def read_live_payload(codex_command: str = "codex", timeout: float = 15.0) -> dict[str, Any]:
    with AppServerClient(codex_command, timeout) as client:
        client.initialize()
        account = client.request("account/read", {})
        rate_limits = client.request("account/rateLimits/read")
    return {"account": account, "rate_limits": rate_limits}


def normalize_rate_limits(
    payload: dict[str, Any],
    *,
    now: int | None = None,
    limit_id: str = "codex",
) -> dict[str, Any]:
    now = int(time.time() if now is None else now)
    payload = _unwrap_rate_limits_payload(payload)
    snapshot = _select_snapshot(payload, limit_id)
    if snapshot is None:
        return {
            "status": "unavailable",
            "title": "Weekly",
            "used_percent": None,
            "resets_in": None,
            "window_duration_mins": None,
            "plan_type": None,
            "limit_id": limit_id,
            "credits": None,
            "detail": "No Codex rate limit bucket was returned",
        }

    window = _select_window(snapshot)
    credits = snapshot.get("credits")
    plan_type = snapshot.get("planType")
    if window is None:
        credit_based = plan_type in USAGE_BASED_PLANS or credits is not None
        return {
            "status": "credit_based" if credit_based else "unavailable",
            "title": "Weekly",
            "used_percent": None,
            "resets_in": None,
            "window_duration_mins": None,
            "plan_type": plan_type,
            "limit_id": snapshot.get("limitId") or limit_id,
            "limit_name": snapshot.get("limitName"),
            "credits": credits,
            "detail": (
                "Usage scales with workspace credits"
                if credit_based
                else "No weekly usage window was returned"
            ),
        }

    used_percent = int(window.get("usedPercent") or 0)
    resets_at = window.get("resetsAt")
    return {
        "status": "metered",
        "title": "Weekly",
        "used_percent": used_percent,
        "resets_in": format_reset_delta(resets_at, now) if resets_at else None,
        "resets_at": resets_at,
        "window_duration_mins": window.get("windowDurationMins"),
        "plan_type": plan_type,
        "limit_id": snapshot.get("limitId") or limit_id,
        "limit_name": snapshot.get("limitName"),
        "credits": credits,
        "detail": _format_limit_state(snapshot.get("rateLimitReachedType")),
    }


def _unwrap_rate_limits_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if "rate_limits" in payload and isinstance(payload["rate_limits"], dict):
        return payload["rate_limits"]
    if "result" in payload and isinstance(payload["result"], dict):
        return payload["result"]
    return payload


def _select_snapshot(payload: dict[str, Any], limit_id: str) -> dict[str, Any] | None:
    by_id = payload.get("rateLimitsByLimitId")
    if isinstance(by_id, dict):
        exact = by_id.get(limit_id)
        if isinstance(exact, dict):
            return exact
        for snapshot in by_id.values():
            if isinstance(snapshot, dict) and snapshot.get("limitId") == limit_id:
                return snapshot
    fallback = payload.get("rateLimits")
    return fallback if isinstance(fallback, dict) else None


def _select_window(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    windows = []
    for name in ("primary", "secondary"):
        window = snapshot.get(name)
        if isinstance(window, dict) and "usedPercent" in window:
            windows.append(window)
    if not windows:
        return None
    with_duration = [
        window for window in windows if isinstance(window.get("windowDurationMins"), int)
    ]
    if not with_duration:
        return windows[-1]
    return min(
        with_duration,
        key=lambda window: (
            abs(int(window["windowDurationMins"]) - WEEKLY_WINDOW_MINS),
            -int(window["windowDurationMins"]),
        ),
    )


def format_reset_delta(resets_at: int | None, now: int | None = None) -> str:
    if resets_at is None:
        return "unknown"
    now = int(time.time() if now is None else now)
    seconds = max(int(resets_at) - now, 0)
    if seconds == 0:
        return "now"
    days = seconds // 86_400
    hours = (seconds % 86_400) // 3_600
    minutes = (seconds % 3_600) // 60
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _format_limit_state(raw: str | None) -> str | None:
    if not raw:
        return None
    return raw.replace("_", " ")


def render_card(report: dict[str, Any]) -> str:
    title = html.escape(str(report.get("title") or "Weekly"))
    status = report.get("status")
    used_percent = report.get("used_percent")
    if status == "metered" and used_percent is not None:
        used = max(0, min(int(used_percent), 100))
        left_text = f"{used}% used"
        right_text = (
            f"Resets in {report['resets_in']}"
            if report.get("resets_in")
            else "Reset time unavailable"
        )
        bar = f'<div class="meter-fill" style="width: {used}%"></div>'
    else:
        left_text = "Credit-based"
        credits = report.get("credits") or {}
        balance = credits.get("balance") if isinstance(credits, dict) else None
        right_text = f"Credits {balance}" if balance else str(report.get("detail") or "")
        bar = '<div class="meter-fill credit" style="width: 100%"></div>'

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Codex Limit Meter</title>
  <style>
    :root {{
      color-scheme: light;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: transparent;
    }}
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      background: transparent;
    }}
    .usage-card {{
      width: min(436px, calc(100vw - 24px));
      height: 90px;
      box-sizing: border-box;
      padding: 13px 16px 11px;
      background: #d8ccff;
      color: #211b32;
      border-radius: 0;
    }}
    .title {{
      font-size: 18px;
      line-height: 22px;
      font-weight: 700;
      margin: 0 0 9px;
      letter-spacing: 0;
    }}
    .meter-track {{
      width: 100%;
      height: 8px;
      border-radius: 999px;
      background: rgba(134, 125, 181, 0.18);
      overflow: hidden;
    }}
    .meter-fill {{
      height: 100%;
      min-width: 10px;
      border-radius: 999px;
      background: #d28356;
    }}
    .meter-fill.credit {{
      background: #8a74c9;
      opacity: 0.55;
    }}
    .footer {{
      display: flex;
      justify-content: space-between;
      gap: 16px;
      margin-top: 8px;
      font-size: 14px;
      line-height: 18px;
      font-weight: 600;
      color: rgba(33, 27, 50, 0.72);
      letter-spacing: 0;
    }}
    .footer span {{
      min-width: 0;
      white-space: nowrap;
    }}
  </style>
</head>
<body>
  <section class="usage-card" aria-label="Codex weekly usage limit">
    <h1 class="title">{title}</h1>
    <div class="meter-track" aria-hidden="true">{bar}</div>
    <div class="footer">
      <span>{html.escape(left_text)}</span>
      <span>{html.escape(right_text)}</span>
    </div>
  </section>
</body>
</html>
"""


def print_human(report: dict[str, Any]) -> None:
    print(report.get("title") or "Weekly")
    if report.get("status") == "metered":
        print(f"{report.get('used_percent', 0)}% used")
        if report.get("resets_in"):
            print(f"Resets in {report['resets_in']}")
    else:
        print(report.get("detail") or "Usage limit unavailable")
        credits = report.get("credits")
        if isinstance(credits, dict) and credits.get("balance"):
            print(f"Credits: {credits['balance']}")
    if report.get("plan_type"):
        print(f"Plan: {report['plan_type']}")


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise SystemExit(f"{path} must contain a JSON object")
    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, help="Read a saved app-server JSON payload")
    parser.add_argument("--limit-id", default="codex", help="Rate-limit bucket id to display")
    parser.add_argument("--codex-command", default="codex", help="Codex executable to run")
    parser.add_argument("--timeout", type=float, default=15.0, help="app-server RPC timeout seconds")
    parser.add_argument("--json", action="store_true", help="Print normalized JSON")
    parser.add_argument("--html", action="store_true", help="Print the HTML card")
    parser.add_argument("--html-out", type=Path, help="Write the HTML card to a file")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        payload = load_json(args.fixture) if args.fixture else read_live_payload(
            args.codex_command,
            args.timeout,
        )
        report = normalize_rate_limits(payload, limit_id=args.limit_id)
    except (CodexAppServerError, OSError) as exc:
        print(f"Unable to read Codex usage limits: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    elif args.html or args.html_out:
        rendered = render_card(report)
        if args.html_out:
            args.html_out.parent.mkdir(parents=True, exist_ok=True)
            args.html_out.write_text(rendered, encoding="utf-8")
            print(args.html_out)
        else:
            print(rendered)
    else:
        print_human(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
