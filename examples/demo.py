"""Demo: RiskGuard over a fictional scenario.

Run from the repository root:

    python examples/demo.py

Scenario (all numbers are fictional examples):
  1. A normal entry within every limit        -> allowed
  2. An entry whose risk exceeds the per-action cap -> denied
  3. Exits with accumulating losses            -> kill switch trips
  4. Any entry after the kill switch           -> denied
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import RiskGuard


def show(label: str, decision) -> None:
    mark = "ALLOW" if decision.allowed else "DENY "
    print(f"[{mark}] {label}: {decision.reason}")


def main() -> None:
    guard = RiskGuard(
        initial_balance=10_000.0,
        max_risk_per_trade_pct=1.0,     # at most 1% of balance at risk per action
        max_total_exposure_pct=30.0,    # at most 30% of capital exposed at once
        kill_switch_loss_pct=5.0,       # stop everything at -5% realized (demo value)
        balance_floor_pct=50.0,         # auto-stop if balance halves
        log_path="logs/decisions.jsonl",
    )

    print("=== agent-harness demo (fictional scenario) ===\n")

    # 1. Normal entry: risk 80 (cap is 100), exposure 1,000 -> allowed.
    show("entry #1 risk=80 exposure=1000", guard.request_entry(80, 1_000))

    # 2. Risk 250 exceeds the per-action cap of 100 -> denied.
    show("entry #2 risk=250 exposure=1000", guard.request_entry(250, 1_000))

    # Close entry #1 with a loss, then repeat losing entries.
    # Each round risks the maximum allowed and loses it, so realized
    # losses accumulate toward the kill-switch threshold (-500).
    status = guard.record_exit(1_000, -80)
    print(f"       exit #1 pnl=-80 -> balance={status['balance']:.0f}, "
          f"realized={status['realized_pnl']:.0f}")

    round_no = 2
    while not guard.status()["killed"]:
        cap = guard.balance * guard.max_risk_per_trade_pct / 100.0
        decision = guard.request_entry(cap, 1_000)
        show(f"entry #{round_no} risk={cap:.0f} exposure=1000", decision)
        if not decision.allowed:
            break
        status = guard.record_exit(1_000, -cap)
        print(f"       exit #{round_no} pnl={-cap:.0f} -> "
              f"balance={status['balance']:.0f}, realized={status['realized_pnl']:.0f}, "
              f"killed={status['killed']}")
        round_no += 1

    # 3/4. After the kill switch, even a tiny entry is denied.
    print()
    show("entry after kill switch risk=10", guard.request_entry(10, 100))

    print("\nFinal status:", guard.status())
    print("Audit log appended to logs/decisions.jsonl")


if __name__ == "__main__":
    main()
