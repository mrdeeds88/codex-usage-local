from __future__ import annotations

import sys
import unittest
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import codex_limit_meter


class CodexLimitMeterTests(unittest.TestCase):
    def test_normalize_selects_codex_weekly_window(self) -> None:
        payload = {
            "rateLimits": {
                "limitId": "legacy",
                "primary": {
                    "usedPercent": 8,
                    "windowDurationMins": 300,
                    "resetsAt": 1_800_001_000,
                },
            },
            "rateLimitsByLimitId": {
                "codex": {
                    "limitId": "codex",
                    "planType": "enterprise",
                    "primary": {
                        "usedPercent": 12,
                        "windowDurationMins": 300,
                        "resetsAt": 1_800_001_000,
                    },
                    "secondary": {
                        "usedPercent": 3,
                        "windowDurationMins": 10_080,
                        "resetsAt": 1_800_331_200,
                    },
                }
            },
        }

        report = codex_limit_meter.normalize_rate_limits(payload, now=1_800_000_000)

        self.assertEqual(report["title"], "Weekly")
        self.assertEqual(report["used_percent"], 3)
        self.assertEqual(report["resets_in"], "3d 20h")
        self.assertEqual(report["window_duration_mins"], 10_080)
        self.assertEqual(report["plan_type"], "enterprise")

    def test_normalize_falls_back_to_longest_window_when_weekly_is_absent(self) -> None:
        payload = {
            "rateLimits": {
                "limitId": "codex",
                "primary": {
                    "usedPercent": 30,
                    "windowDurationMins": 300,
                    "resetsAt": 1_800_018_000,
                },
                "secondary": {
                    "usedPercent": 41,
                    "windowDurationMins": 1_440,
                    "resetsAt": 1_800_086_400,
                },
            }
        }

        report = codex_limit_meter.normalize_rate_limits(payload, now=1_800_000_000)

        self.assertEqual(report["used_percent"], 41)
        self.assertEqual(report["window_duration_mins"], 1_440)
        self.assertEqual(report["resets_in"], "1d 0h")

    def test_normalize_reports_credit_based_enterprise_state(self) -> None:
        payload = {
            "rateLimits": {
                "limitId": "codex",
                "planType": "enterprise_cbp_usage_based",
                "credits": {
                    "balance": "1250",
                    "hasCredits": True,
                    "unlimited": False,
                },
                "primary": None,
                "secondary": None,
            }
        }

        report = codex_limit_meter.normalize_rate_limits(payload, now=1_800_000_000)

        self.assertEqual(report["status"], "credit_based")
        self.assertEqual(report["title"], "Weekly")
        self.assertIsNone(report["used_percent"])
        self.assertEqual(report["credits"]["balance"], "1250")
        self.assertEqual(report["detail"], "Usage scales with workspace credits")

    def test_render_card_matches_compact_weekly_layout(self) -> None:
        report = {
            "status": "metered",
            "title": "Weekly",
            "used_percent": 3,
            "resets_in": "3d 20h",
            "window_duration_mins": 10_080,
            "plan_type": "enterprise",
            "limit_id": "codex",
            "detail": None,
        }

        html = codex_limit_meter.render_card(report)

        self.assertIn("Weekly", html)
        self.assertIn("3% used", html)
        self.assertIn("Resets in 3d 20h", html)
        self.assertIn("width: 3%", html)
        self.assertIn("background: #d28356", html)


if __name__ == "__main__":
    unittest.main()
