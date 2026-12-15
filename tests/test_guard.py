"""Unit tests for harness.RiskGuard. Standard library only.

Run from the repository root:

    python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import RiskGuard


def make_guard(**overrides) -> RiskGuard:
    params = dict(
        initial_balance=10_000.0,
        max_risk_per_trade_pct=1.0,   # cap: 100 at start
        max_total_exposure_pct=30.0,  # cap: 3,000 total exposure
        kill_switch_loss_pct=20.0,    # kill at -2,000 realized
        balance_floor_pct=50.0,       # stop at balance <= 5,000
    )
    params.update(overrides)
    return RiskGuard(**params)


class TestEntryRules(unittest.TestCase):
    def test_normal_entry_allowed(self):
        guard = make_guard()
        decision = guard.request_entry(risk_amount=80, exposure_amount=1_000)
        self.assertTrue(decision.allowed)
        self.assertEqual(guard.open_exposure, 1_000)

    def test_per_trade_risk_cap_denied(self):
        guard = make_guard()
        decision = guard.request_entry(risk_amount=250, exposure_amount=1_000)
        self.assertFalse(decision.allowed)
        self.assertIn("exceeds cap", decision.reason)
        # A denied entry must not register exposure.
        self.assertEqual(guard.open_exposure, 0)

    def test_total_exposure_cap_denied(self):
        guard = make_guard()
        self.assertTrue(guard.request_entry(50, 2_000).allowed)
        decision = guard.request_entry(50, 1_500)  # 3,500 > 3,000 cap
        self.assertFalse(decision.allowed)
        self.assertIn("total exposure", decision.reason)

    def test_negative_amounts_denied(self):
        guard = make_guard()
        self.assertFalse(guard.request_entry(-1, 100).allowed)
        self.assertFalse(guard.request_entry(10, -100).allowed)


class TestStopConditions(unittest.TestCase):
    def test_kill_switch_blocks_all_new_entries(self):
        guard = make_guard()
        guard.request_entry(100, 1_000)
        guard.record_exit(1_000, -2_000)  # realized loss hits the -20% threshold
        self.assertTrue(guard.status()["killed"])
        decision = guard.request_entry(1, 1)
        self.assertFalse(decision.allowed)
        self.assertIn("kill switch", decision.reason)

    def test_kill_switch_not_triggered_above_threshold(self):
        guard = make_guard()
        guard.request_entry(100, 1_000)
        guard.record_exit(1_000, -1_999)
        self.assertFalse(guard.status()["killed"])
        self.assertTrue(guard.request_entry(50, 500).allowed)

    def test_balance_floor_stops_entries(self):
        # Floor triggers without the kill switch when losses come from
        # a source that bypasses realized-loss accounting in this test:
        # use a high kill threshold so only the floor can fire.
        guard = make_guard(kill_switch_loss_pct=90.0)
        guard.request_entry(100, 1_000)
        guard.record_exit(1_000, -5_000)  # balance 10,000 -> 5,000 = floor
        status = guard.status()
        self.assertTrue(status["stopped"])
        self.assertFalse(status["killed"])
        self.assertFalse(guard.request_entry(1, 1).allowed)

    def test_winning_exit_keeps_guard_open(self):
        guard = make_guard()
        guard.request_entry(100, 1_000)
        status = guard.record_exit(1_000, 300)
        self.assertEqual(status["balance"], 10_300)
        self.assertEqual(status["open_exposure"], 0)
        self.assertTrue(status["accepting_entries"])


class TestAuditLog(unittest.TestCase):
    def test_decisions_written_as_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "logs" / "decisions.jsonl"
            guard = make_guard(log_path=str(log_path))
            guard.request_entry(80, 1_000)
            guard.request_entry(250, 1_000)
            guard.record_exit(1_000, -80)

            lines = log_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 3)
            records = [json.loads(line) for line in lines]
            self.assertEqual(records[0]["event"], "entry_request")
            self.assertTrue(records[0]["allowed"])
            self.assertFalse(records[1]["allowed"])
            self.assertEqual(records[2]["event"], "exit_recorded")
            self.assertEqual(records[2]["pnl"], -80)


if __name__ == "__main__":
    unittest.main()
