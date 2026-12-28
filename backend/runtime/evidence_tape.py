"""SHA-256 hash-chained, append-only Evidence Tape over the ``evidence_tape`` table.

``entry_hash = SHA256(prev_hash + "|" + canonical_json(entry fields except entry_hash))``.
The first entry of every run links to ``"GENESIS"``; ``step_idx`` is ``0, 1, 2, ...`` per run.

Each append reads the chain head and inserts the next entry inside one ``Storage.transaction()``
(``BEGIN IMMEDIATE`` under the storage lock), so concurrent appends are serialized and a failed
insert rolls back without leaving a gap. Because ``Storage.transaction()`` is re-entrant within a
task, callers may wrap an append and a run-row update in one enclosing transaction.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from ..core.contracts import EvidenceEntry, MASTCode, PolicyVerdict
from ..core.storage import Storage, canonical_json, utc_now_iso

__all__ = ["GENESIS_HASH", "EvidenceTape", "EvidenceTapeError", "compute_entry_hash"]

GENESIS_HASH = "GENESIS"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class EvidenceTapeError(RuntimeError):
    """Raised when an append cannot be performed safely."""


def compute_entry_hash(entry: EvidenceEntry | dict[str, Any]) -> str:
    """Recompute the hash of an entry from its fields (``entry_hash`` itself is excluded)."""
    data = entry.model_dump(mode="json") if isinstance(entry, EvidenceEntry) else dict(entry)
    data.pop("entry_hash", None)
    material = f"{data['prev_hash']}|{canonical_json(data)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class EvidenceTape:
    """Append-only audit ledger with full-chain verification."""

    def __init__(self, storage: Storage, *, now: Callable[[], str] = utc_now_iso) -> None:
        self._storage = storage
        self._now = now

    async def append(
        self,
        run_id: str,
        *,
        node_id: str,
        operator_type: str,
        payload_summary: str,
        model_used: str = "none",
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        tool_name: str | None = None,
        tool_hash: str | None = None,
        policy_verdict: PolicyVerdict | None = None,
        mast_flags: list[MASTCode] | None = None,
    ) -> EvidenceEntry:
        """Append the next entry of ``run_id``'s chain and return it."""
        async with self._storage.transaction() as conn:
            cur = await conn.execute(
                "SELECT step_idx, entry_hash FROM evidence_tape WHERE run_id = ? "
                "ORDER BY entry_id DESC LIMIT 1",
                (run_id,),
            )
            head = await cur.fetchone()
            if head is None:
                step_idx, prev_hash = 0, GENESIS_HASH
            else:
                if not isinstance(head["step_idx"], int) or not isinstance(head["entry_hash"], str):
                    raise EvidenceTapeError(f"chain head of run {run_id!r} is corrupted")
                step_idx, prev_hash = head["step_idx"] + 1, head["entry_hash"]
            draft = {
                "step_idx": step_idx,
                "timestamp": self._now(),
                "node_id": node_id,
                "operator_type": operator_type,
                "model_used": model_used,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "cost_usd": float(cost_usd),
                "latency_ms": float(latency_ms),
                "tool_name": tool_name,
                "tool_hash": tool_hash,
                "policy_verdict": policy_verdict,
                "mast_flags": list(mast_flags or []),
                "payload_summary": payload_summary,
                "prev_hash": prev_hash,
                "entry_hash": "",
            }
            entry = EvidenceEntry.model_validate(draft)
            entry = entry.model_copy(update={"entry_hash": compute_entry_hash(entry)})
            await self._storage.append_evidence(run_id, entry)
            return entry

    async def entries(self, run_id: str) -> list[EvidenceEntry]:
        return await self._storage.list_evidence(run_id)

    async def head_hash(self, run_id: str) -> str:
        entries = await self._storage.list_evidence(run_id)
        return entries[-1].entry_hash if entries else GENESIS_HASH

    async def verify_chain(
        self,
        run_id: str,
        *,
        expected_head_hash: str | None = None,
        expected_count: int | None = None,
    ) -> tuple[bool, str | None]:
        """Recompute the whole chain from SQLite. Never repairs anything.

        ``expected_head_hash`` / ``expected_count`` (optional, from an external anchor) also
        detect tail truncation, which a self-contained hash chain cannot detect on its own.
        """
        try:
            entries = await self._storage.list_evidence(run_id)
        except (ValidationError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return False, f"evidence row fails schema validation: {type(exc).__name__}"
        if not entries:
            return False, f"no evidence entries for run {run_id!r}"
        prev = GENESIS_HASH
        for position, entry in enumerate(entries):
            if entry.step_idx != position:
                return False, (
                    f"entry at position {position} has step_idx {entry.step_idx} "
                    "(missing, duplicated or reordered entry)"
                )
            if entry.prev_hash != prev:
                expected = "GENESIS" if position == 0 else "the previous entry_hash"
                return False, f"step {position}: prev_hash does not match {expected}"
            if not _SHA256_RE.fullmatch(entry.entry_hash):
                return False, f"step {position}: entry_hash is not a SHA-256 hex digest"
            if compute_entry_hash(entry) != entry.entry_hash:
                return False, f"step {position}: entry_hash does not match the entry contents"
            prev = entry.entry_hash
        if expected_count is not None and len(entries) != expected_count:
            return False, f"chain has {len(entries)} entries, expected {expected_count}"
        if expected_head_hash is not None and prev != expected_head_hash:
            return False, "chain head does not match the expected head hash"
        return True, None
