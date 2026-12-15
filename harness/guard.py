"""RiskGuard: a deterministic guard layer for autonomous agents.

An autonomous agent proposes actions; the guard decides whether each
action is allowed *before* it is executed. The rules are designed by a
human in advance and enforced mechanically:

- per-action risk cap (as a percentage of current balance)
- total concurrent exposure cap
- kill switch: once cumulative realized losses reach a threshold,
  all new entries are rejected permanently
- balance floor: once the balance falls to a floor, the guard stops
  accepting new entries automatically

Every decision is returned as allow/deny with a human-readable reason,
and optionally appended to a JSON Lines audit log.

Standard library only. No external dependencies.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Decision:
    """Result of a guard evaluation."""

    allowed: bool
    reason: str

    def __bool__(self) -> bool:  # allows `if guard.request_entry(...):`
        return self.allowed


@dataclass
class RiskGuard:
    """Stateful guard that enforces pre-designed risk rules.

    Parameters are percentages of the *initial* balance unless noted:

    - ``max_risk_per_trade_pct``: maximum risk allowed for one action,
      measured against the *current* balance.
    - ``max_total_exposure_pct``: maximum total open exposure,
      measured against the initial balance.
    - ``kill_switch_loss_pct``: cumulative realized loss (as a
      percentage of the initial balance) that triggers the kill switch.
    - ``balance_floor_pct``: balance level (as a percentage of the
      initial balance) at or below which new entries stop.
    """

    initial_balance: float
    max_risk_per_trade_pct: float = 1.0
    max_total_exposure_pct: float = 30.0
    kill_switch_loss_pct: float = 20.0
    balance_floor_pct: float = 50.0
    log_path: Optional[str] = None

    balance: float = field(init=False)
    realized_pnl: float = field(init=False, default=0.0)
    open_exposure: float = field(init=False, default=0.0)
    killed: bool = field(init=False, default=False)
    stopped: bool = field(init=False, default=False)
    decisions: list = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        if self.initial_balance <= 0:
            raise ValueError("initial_balance must be positive")
        self.balance = float(self.initial_balance)

    # ------------------------------------------------------------------
    # internal helpers
    # ------------------------------------------------------------------
    @property
    def kill_switch_loss_amount(self) -> float:
        return self.initial_balance * self.kill_switch_loss_pct / 100.0

    @property
    def balance_floor_amount(self) -> float:
        return self.initial_balance * self.balance_floor_pct / 100.0

    @property
    def max_total_exposure_amount(self) -> float:
        return self.initial_balance * self.max_total_exposure_pct / 100.0

    def _log(self, event: str, payload: dict) -> None:
        record = {"ts": time.time(), "event": event, **payload}
        self.decisions.append(record)
        if self.log_path:
            path = Path(self.log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _refresh_stop_conditions(self) -> None:
        """Re-evaluate kill switch / floor after state changes."""
        if self.realized_pnl <= -self.kill_switch_loss_amount:
            self.killed = True
        if self.balance <= self.balance_floor_amount:
            self.stopped = True

    # ------------------------------------------------------------------
    # public API
    # ------------------------------------------------------------------
    def request_entry(self, risk_amount: float, exposure_amount: float) -> Decision:
        """Evaluate a proposed new action.

        ``risk_amount`` is the maximum loss the action can produce;
        ``exposure_amount`` is the capital the action ties up while open.
        If the decision allows the entry, the exposure is registered
        immediately; pair it with :meth:`record_exit` when it closes.
        """
        if risk_amount < 0 or exposure_amount < 0:
            decision = Decision(False, "risk and exposure must be non-negative")
        elif self.killed:
            decision = Decision(
                False,
                "kill switch is active: cumulative realized loss reached "
                f"the threshold ({self.kill_switch_loss_pct}% of initial balance)",
            )
        elif self.stopped:
            decision = Decision(
                False,
                "balance floor reached: balance is at or below "
                f"{self.balance_floor_pct}% of initial balance",
            )
        elif risk_amount > self.balance * self.max_risk_per_trade_pct / 100.0:
            decision = Decision(
                False,
                f"per-action risk {risk_amount:.2f} exceeds cap "
                f"{self.max_risk_per_trade_pct}% of current balance "
                f"({self.balance * self.max_risk_per_trade_pct / 100.0:.2f})",
            )
        elif self.open_exposure + exposure_amount > self.max_total_exposure_amount:
            decision = Decision(
                False,
                f"total exposure would reach "
                f"{self.open_exposure + exposure_amount:.2f}, above cap "
                f"{self.max_total_exposure_amount:.2f} "
                f"({self.max_total_exposure_pct}% of initial balance)",
            )
        else:
            self.open_exposure += exposure_amount
            decision = Decision(True, "within all limits")

        self._log(
            "entry_request",
            {
                "risk_amount": risk_amount,
                "exposure_amount": exposure_amount,
                "allowed": decision.allowed,
                "reason": decision.reason,
                "balance": self.balance,
                "open_exposure": self.open_exposure,
            },
        )
        return decision

    def record_exit(self, exposure_amount: float, pnl: float) -> dict:
        """Register the closing of a previously allowed action.

        Applies ``pnl`` to the balance and realized PnL, releases the
        exposure, then re-evaluates the kill switch and balance floor.
        Returns the guard status after the exit.
        """
        self.open_exposure = max(0.0, self.open_exposure - exposure_amount)
        self.balance += pnl
        self.realized_pnl += pnl
        self._refresh_stop_conditions()

        status = self.status()
        self._log(
            "exit_recorded",
            {
                "exposure_amount": exposure_amount,
                "pnl": pnl,
                **status,
            },
        )
        return status

    def status(self) -> dict:
        """Current guard state as a plain dict."""
        return {
            "balance": self.balance,
            "realized_pnl": self.realized_pnl,
            "open_exposure": self.open_exposure,
            "killed": self.killed,
            "stopped": self.stopped,
            "accepting_entries": not (self.killed or self.stopped),
        }
