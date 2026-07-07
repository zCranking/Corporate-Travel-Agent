"""Structured trace log for the agent loop.

Every retrieval, tool call, conflict, and re-plan is recorded with the loop
iteration that triggered it. This is both the audit trail and the demo
artifact: `Trace.print_summary()` shows the conflict-driven re-planning loop,
and `Trace.to_json()` persists it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TraceEvent:
    iteration: int
    kind: str          # retrieve | tool_call | conflict | replan | state | llm
    name: str          # e.g. "policy_lookup", "fare_search", "CABIN_CLASS_SEGMENT"
    detail: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class Trace:
    def __init__(self) -> None:
        self.events: list[TraceEvent] = []

    def log(self, iteration: int, kind: str, name: str, **detail: Any) -> None:
        self.events.append(TraceEvent(iteration, kind, name, detail))

    def to_json(self) -> str:
        return json.dumps(
            [
                {
                    "iteration": e.iteration,
                    "kind": e.kind,
                    "name": e.name,
                    "detail": e.detail,
                    "ts": e.ts,
                }
                for e in self.events
            ],
            indent=2,
            ensure_ascii=False,
            default=str,
        )

    def print_summary(self) -> None:
        kind_icons = {
            "retrieve": "[R]",
            "tool_call": "[T]",
            "conflict": "[!]",
            "replan": "[~]",
            "state": "[=]",
            "llm": "[AI]",
        }
        current_iteration = None
        for e in self.events:
            if e.iteration != current_iteration:
                current_iteration = e.iteration
                print(f"\n--- iteration {e.iteration} ---")
            icon = kind_icons.get(e.kind, "[.]")
            detail = ", ".join(f"{k}={v}" for k, v in e.detail.items())
            print(f"  {icon} {e.kind:<9} {e.name}" + (f"  ({detail})" if detail else ""))
