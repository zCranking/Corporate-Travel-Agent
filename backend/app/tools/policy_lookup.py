"""Policy retrieval over seed_data/policy.md.

Phase 1: the policy file is parsed into clauses keyed by ID, and retrieval is
keyword scoring over clause text. Phase 2 swaps the scoring for pgvector
embeddings behind this same interface — callers only ever see clause objects.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..models import PolicyClause

_CLAUSE_RE = re.compile(r"^### (T&E-[\d.]+) (.+)$")


class PolicyStore:
    def __init__(self, policy_path: Path) -> None:
        self.clauses: dict[str, PolicyClause] = {}
        self._parse(policy_path)

    def _parse(self, path: Path) -> None:
        current_id: str | None = None
        current_title = ""
        buf: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            m = _CLAUSE_RE.match(line)
            if m:
                if current_id:
                    self.clauses[current_id] = PolicyClause(
                        clause_id=current_id,
                        title=current_title,
                        text=" ".join(buf).strip(),
                    )
                current_id, current_title = m.group(1), m.group(2)
                buf = []
            elif current_id and not line.startswith("#"):
                buf.append(line.strip())
        if current_id:
            self.clauses[current_id] = PolicyClause(
                clause_id=current_id, title=current_title, text=" ".join(buf).strip()
            )

    def get(self, clause_id: str) -> PolicyClause:
        return self.clauses[clause_id]

    def search(self, query: str, top_k: int = 4) -> list[PolicyClause]:
        """Keyword-overlap retrieval. Interface-compatible with a future
        embedding-based implementation."""
        terms = {t for t in re.findall(r"\w+", query.lower()) if len(t) > 2}
        scored = []
        for clause in self.clauses.values():
            text = f"{clause.title} {clause.text}".lower()
            score = sum(1 for t in terms if t in text)
            if score:
                scored.append((score, clause))
        scored.sort(key=lambda pair: -pair[0])
        return [clause for _, clause in scored[:top_k]]
