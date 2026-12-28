"""Async SQLite (WAL) persistence for the five canonical tables.

Design notes
------------
* One ``aiosqlite`` connection, autocommit mode, explicit ``BEGIN IMMEDIATE`` transactions.
* All operations are serialized by a single ``asyncio.Lock`` (SQLite is single-writer, and one
  connection cannot interleave transactions). ``transaction()`` is re-entrant within a task via
  a ``ContextVar`` so multi-statement units commit or roll back atomically.
* All SQL is parameterized; table/column names come only from module constants.
* JSON is serialized deterministically by :func:`canonical_json`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

import aiosqlite
from pydantic import BaseModel

from .contracts import (
    EvidenceEntry,
    MCTSNodeRecord,
    ProgressLedger,
    TaskLedger,
    TaskSpec,
)

__all__ = [
    "CANONICAL_TABLES",
    "SCHEMA_SQL",
    "Storage",
    "StorageError",
    "canonical_json",
    "utc_now_iso",
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS compile_sessions (
    session_id TEXT PRIMARY KEY,
    task_spec_json TEXT,
    status TEXT,
    best_node_id TEXT,
    pareto_json TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS mcts_nodes (
    node_id TEXT PRIMARY KEY,
    session_id TEXT,
    parent_id TEXT,
    round_idx INTEGER,
    mutation_summary TEXT,
    targeted_mast_codes_json TEXT,
    workflow_spec_json TEXT,
    pass_rate REAL,
    total_cost_usd REAL,
    mast_violation_rate REAL,
    composite_score REAL,
    is_pareto_optimal INTEGER,
    scenario_results_json TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS execution_runs (
    run_id TEXT PRIMARY KEY,
    workflow_id TEXT,
    scenario_id TEXT,
    mode TEXT,
    status TEXT,
    task_ledger_json TEXT,
    progress_ledger_json TEXT,
    artifacts_json TEXT,
    total_tokens INTEGER,
    total_cost_usd REAL,
    latency_ms REAL,
    mast_flags_json TEXT,
    pending_approval_json TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS evidence_tape (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    step_idx INTEGER,
    timestamp TEXT,
    node_id TEXT,
    operator_type TEXT,
    model_used TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost_usd REAL,
    latency_ms REAL,
    tool_name TEXT,
    tool_hash TEXT,
    policy_verdict TEXT,
    mast_flags_json TEXT,
    payload_summary TEXT,
    prev_hash TEXT,
    entry_hash TEXT
);
CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key TEXT PRIMARY KEY,
    model TEXT,
    response_json TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    created_at TEXT
);
"""

CANONICAL_TABLES = (
    "compile_sessions",
    "mcts_nodes",
    "execution_runs",
    "evidence_tape",
    "llm_cache",
)

_RUN_UPDATABLE = {
    "workflow_id",
    "scenario_id",
    "mode",
    "status",
    "task_ledger",
    "progress_ledger",
    "artifacts",
    "total_tokens",
    "total_cost_usd",
    "latency_ms",
    "mast_flags",
    "pending_approval",
}

_UNSET: Any = object()


class StorageError(RuntimeError):
    """Raised for storage misuse (not connected, duplicate key, unknown field)."""


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    raise TypeError(f"object of type {type(obj).__name__} is not JSON serializable")


def canonical_json(obj: Any) -> str:
    """Deterministic JSON: sorted keys, compact separators, UTF-8 text, no NaN/Infinity."""
    return json.dumps(
        obj,
        default=_jsonable,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def _loads(text: str | None) -> Any:
    return None if text is None else json.loads(text)


def _dumps_opt(obj: Any) -> str | None:
    return None if obj is None else canonical_json(obj)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Storage:
    """Async persistence facade over a single SQLite WAL database."""

    def __init__(
        self,
        db_path: str,
        *,
        busy_timeout_ms: int = 5000,
        now: Callable[[], str] = utc_now_iso,
    ) -> None:
        self._db_path = db_path
        self._busy_timeout_ms = busy_timeout_ms
        self._now = now
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()
        self._in_tx: ContextVar[bool] = ContextVar(f"storage_in_tx_{id(self)}", default=False)

    # ------------------------------------------------------------------ lifecycle
    async def connect(self) -> None:
        """Open the connection, apply PRAGMAs and create the five tables (idempotent)."""
        if self._conn is not None:
            return
        conn = await aiosqlite.connect(self._db_path, isolation_level=None)
        conn.row_factory = aiosqlite.Row
        try:
            await conn.execute("PRAGMA journal_mode = WAL")
            await conn.execute("PRAGMA foreign_keys = ON")
            await conn.execute(f"PRAGMA busy_timeout = {int(self._busy_timeout_ms)}")
            await conn.executescript(SCHEMA_SQL)
        except BaseException:
            await conn.close()
            raise
        self._conn = conn

    init = connect

    async def close(self) -> None:
        if self._conn is None:
            return
        async with self._lock:
            conn, self._conn = self._conn, None
            await conn.close()

    async def __aenter__(self) -> Storage:
        await self.connect()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    # ------------------------------------------------------------------ transactions
    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Atomic unit of work: commit on success, roll back on any exception."""
        if self._conn is None:
            raise StorageError("storage is not connected")
        if self._in_tx.get():
            yield self._conn  # re-entrant: join the enclosing transaction
            return
        async with self._lock:
            conn = self._conn
            if conn is None:
                raise StorageError("storage is not connected")
            await conn.execute("BEGIN IMMEDIATE")
            token = self._in_tx.set(True)
            try:
                yield conn
            except BaseException:
                await conn.execute("ROLLBACK")
                raise
            else:
                await conn.execute("COMMIT")
            finally:
                self._in_tx.reset(token)

    async def table_names(self) -> list[str]:
        rows = await self._fetchall(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        )
        return [r["name"] for r in rows]

    async def journal_mode(self) -> str:
        row = await self._fetchone("PRAGMA journal_mode")
        return str(row[0]) if row else ""

    async def foreign_keys_enabled(self) -> bool:
        row = await self._fetchone("PRAGMA foreign_keys")
        return bool(row and row[0])

    async def ping(self) -> bool:
        row = await self._fetchone("SELECT 1")
        return bool(row and row[0] == 1)

    # ------------------------------------------------------------------ primitives
    async def _execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        async with self.transaction() as conn:
            cur = await conn.execute(sql, params)
            return cur.rowcount

    async def _fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> aiosqlite.Row | None:
        async with self.transaction() as conn:
            cur = await conn.execute(sql, params)
            return await cur.fetchone()

    async def _fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[aiosqlite.Row]:
        async with self.transaction() as conn:
            cur = await conn.execute(sql, params)
            return list(await cur.fetchall())

    # ------------------------------------------------------------------ compile_sessions
    async def create_compile_session(
        self,
        session_id: str,
        *,
        task_spec: TaskSpec | None = None,
        status: str = "PENDING",
        best_node_id: str | None = None,
        pareto: Any = None,
    ) -> None:
        now = self._now()
        async with self.transaction() as conn:
            try:
                await conn.execute(
                    "INSERT INTO compile_sessions (session_id, task_spec_json, status, "
                    "best_node_id, pareto_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                    (session_id, _dumps_opt(task_spec), status, best_node_id,
                     _dumps_opt(pareto), now, now),
                )  # fmt: skip
            except aiosqlite.IntegrityError as exc:
                raise StorageError(f"compile session {session_id!r} already exists") from exc

    @staticmethod
    def _session_row(row: aiosqlite.Row) -> dict[str, Any]:
        raw_spec = row["task_spec_json"]
        return {
            "session_id": row["session_id"],
            "task_spec": None if raw_spec is None else TaskSpec.model_validate_json(raw_spec),
            "status": row["status"],
            "best_node_id": row["best_node_id"],
            "pareto": _loads(row["pareto_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    async def get_compile_session(self, session_id: str) -> dict[str, Any] | None:
        row = await self._fetchone(
            "SELECT * FROM compile_sessions WHERE session_id = ?", (session_id,)
        )
        return None if row is None else self._session_row(row)

    async def list_compile_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM compile_sessions ORDER BY created_at DESC, session_id LIMIT ?",
            (limit,),
        )
        return [self._session_row(r) for r in rows]

    async def update_compile_session(
        self,
        session_id: str,
        *,
        task_spec: TaskSpec | None = _UNSET,
        status: str = _UNSET,
        best_node_id: str | None = _UNSET,
        pareto: Any = _UNSET,
    ) -> bool:
        """Update given fields. Returns ``False`` if the session does not exist."""
        given = {
            "task_spec": task_spec,
            "status": status,
            "best_node_id": best_node_id,
            "pareto": pareto,
        }
        sets: list[str] = []
        params: list[Any] = []
        for name, value in given.items():
            if value is _UNSET:
                continue
            if name in ("task_spec", "pareto"):
                sets.append(f"{name}_json = ?")
                params.append(_dumps_opt(value))
            else:
                sets.append(f"{name} = ?")
                params.append(value)
        sets.append("updated_at = ?")
        params.extend([self._now(), session_id])
        count = await self._execute(
            f"UPDATE compile_sessions SET {', '.join(sets)} WHERE session_id = ?",  # noqa: S608
            tuple(params),
        )
        return count > 0

    async def delete_compile_session(self, session_id: str) -> bool:
        """Delete a session and its MCTS nodes atomically."""
        async with self.transaction() as conn:
            await conn.execute("DELETE FROM mcts_nodes WHERE session_id = ?", (session_id,))
            cur = await conn.execute(
                "DELETE FROM compile_sessions WHERE session_id = ?", (session_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------ mcts_nodes
    async def save_mcts_node(self, node: MCTSNodeRecord) -> None:
        """Insert or replace an MCTS node (``created_at`` is preserved on replace)."""
        async with self.transaction() as conn:
            cur = await conn.execute(
                "SELECT created_at FROM mcts_nodes WHERE node_id = ?", (node.node_id,)
            )
            existing = await cur.fetchone()
            created_at = existing["created_at"] if existing else self._now()
            await conn.execute(
                "INSERT OR REPLACE INTO mcts_nodes (node_id, session_id, parent_id, round_idx, "
                "mutation_summary, targeted_mast_codes_json, workflow_spec_json, pass_rate, "
                "total_cost_usd, mast_violation_rate, composite_score, is_pareto_optimal, "
                "scenario_results_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    node.node_id,
                    node.session_id,
                    node.parent_id,
                    node.round_idx,
                    node.mutation_summary,
                    canonical_json(node.targeted_mast_codes),
                    canonical_json(node.workflow_spec),
                    node.pass_rate,
                    node.total_cost_usd,
                    node.mast_violation_rate,
                    node.composite_score,
                    1 if node.is_pareto_optimal else 0,
                    canonical_json(node.scenario_results),
                    created_at,
                ),
            )

    @staticmethod
    def _node_from_row(row: aiosqlite.Row) -> MCTSNodeRecord:
        return MCTSNodeRecord.model_validate(
            {
                "node_id": row["node_id"],
                "session_id": row["session_id"],
                "parent_id": row["parent_id"],
                "round_idx": row["round_idx"],
                "mutation_summary": row["mutation_summary"],
                "targeted_mast_codes": json.loads(row["targeted_mast_codes_json"]),
                "workflow_spec": json.loads(row["workflow_spec_json"]),
                "pass_rate": row["pass_rate"],
                "total_cost_usd": row["total_cost_usd"],
                "mast_violation_rate": row["mast_violation_rate"],
                "composite_score": row["composite_score"],
                "is_pareto_optimal": bool(row["is_pareto_optimal"]),
                "scenario_results": json.loads(row["scenario_results_json"]),
            }
        )

    async def get_mcts_node(self, node_id: str) -> MCTSNodeRecord | None:
        row = await self._fetchone("SELECT * FROM mcts_nodes WHERE node_id = ?", (node_id,))
        return None if row is None else self._node_from_row(row)

    async def list_mcts_nodes(self, session_id: str) -> list[MCTSNodeRecord]:
        rows = await self._fetchall(
            "SELECT * FROM mcts_nodes WHERE session_id = ? ORDER BY round_idx, created_at, node_id",
            (session_id,),
        )
        return [self._node_from_row(r) for r in rows]

    async def set_pareto_optimal(self, session_id: str, node_ids: list[str]) -> None:
        """Atomically mark exactly ``node_ids`` as Pareto-optimal within a session."""
        async with self.transaction() as conn:
            await conn.execute(
                "UPDATE mcts_nodes SET is_pareto_optimal = 0 WHERE session_id = ?", (session_id,)
            )
            for node_id in node_ids:
                await conn.execute(
                    "UPDATE mcts_nodes SET is_pareto_optimal = 1 "
                    "WHERE session_id = ? AND node_id = ?",
                    (session_id, node_id),
                )

    async def delete_mcts_node(self, node_id: str) -> bool:
        return await self._execute("DELETE FROM mcts_nodes WHERE node_id = ?", (node_id,)) > 0

    # ------------------------------------------------------------------ execution_runs
    async def create_execution_run(
        self,
        run_id: str,
        *,
        workflow_id: str | None,
        scenario_id: str,
        mode: str = "governed",
        status: str = "PENDING",
        task_ledger: TaskLedger | None = None,
        progress_ledger: ProgressLedger | None = None,
        artifacts: dict[str, Any] | None = None,
        total_tokens: int = 0,
        total_cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        mast_flags: list[str] | None = None,
        pending_approval: dict[str, Any] | None = None,
    ) -> None:
        now = self._now()
        async with self.transaction() as conn:
            try:
                await conn.execute(
                    "INSERT INTO execution_runs (run_id, workflow_id, scenario_id, mode, status, "
                    "task_ledger_json, progress_ledger_json, artifacts_json, total_tokens, "
                    "total_cost_usd, latency_ms, mast_flags_json, pending_approval_json, "
                    "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        run_id, workflow_id, scenario_id, mode, status,
                        canonical_json(task_ledger or TaskLedger()),
                        canonical_json(progress_ledger or ProgressLedger()),
                        canonical_json(artifacts or {}),
                        total_tokens, total_cost_usd, latency_ms,
                        canonical_json(mast_flags or []),
                        _dumps_opt(pending_approval),
                        now, now,
                    ),
                )  # fmt: skip
            except aiosqlite.IntegrityError as exc:
                raise StorageError(f"execution run {run_id!r} already exists") from exc

    @staticmethod
    def _run_row(row: aiosqlite.Row) -> dict[str, Any]:
        return {
            "run_id": row["run_id"],
            "workflow_id": row["workflow_id"],
            "scenario_id": row["scenario_id"],
            "mode": row["mode"],
            "status": row["status"],
            "task_ledger": TaskLedger.model_validate_json(row["task_ledger_json"]),
            "progress_ledger": ProgressLedger.model_validate_json(row["progress_ledger_json"]),
            "artifacts": json.loads(row["artifacts_json"]),
            "total_tokens": row["total_tokens"],
            "total_cost_usd": row["total_cost_usd"],
            "latency_ms": row["latency_ms"],
            "mast_flags": json.loads(row["mast_flags_json"]),
            "pending_approval": _loads(row["pending_approval_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    async def get_execution_run(self, run_id: str) -> dict[str, Any] | None:
        row = await self._fetchone("SELECT * FROM execution_runs WHERE run_id = ?", (run_id,))
        return None if row is None else self._run_row(row)

    async def list_execution_runs(
        self, workflow_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if workflow_id is None:
            rows = await self._fetchall(
                "SELECT * FROM execution_runs ORDER BY created_at DESC, run_id LIMIT ?", (limit,)
            )
        else:
            rows = await self._fetchall(
                "SELECT * FROM execution_runs WHERE workflow_id = ? "
                "ORDER BY created_at DESC, run_id LIMIT ?",
                (workflow_id, limit),
            )
        return [self._run_row(r) for r in rows]

    async def update_execution_run(self, run_id: str, **fields: Any) -> bool:
        """Update run fields by name (see ``_RUN_UPDATABLE``). ``False`` if run is missing."""
        unknown = set(fields) - _RUN_UPDATABLE
        if unknown:
            raise StorageError(f"unknown execution_runs fields: {sorted(unknown)}")
        sets: list[str] = []
        params: list[Any] = []
        for name, value in fields.items():
            if name in ("task_ledger", "progress_ledger", "artifacts", "mast_flags",
                        "pending_approval"):  # fmt: skip
                sets.append(f"{name}_json = ?")
                params.append(_dumps_opt(value))
            else:
                sets.append(f"{name} = ?")
                params.append(value)
        sets.append("updated_at = ?")
        params.extend([self._now(), run_id])
        count = await self._execute(
            f"UPDATE execution_runs SET {', '.join(sets)} WHERE run_id = ?",  # noqa: S608
            tuple(params),
        )
        return count > 0

    async def delete_execution_run(self, run_id: str) -> bool:
        """Delete a run row. The append-only evidence tape is intentionally left intact."""
        return await self._execute("DELETE FROM execution_runs WHERE run_id = ?", (run_id,)) > 0

    # ------------------------------------------------------------------ evidence_tape
    async def append_evidence(self, run_id: str, entry: EvidenceEntry) -> int:
        """Append one entry (append-only; no update/delete API). Returns ``entry_id``."""
        async with self.transaction() as conn:
            cur = await conn.execute(
                "INSERT INTO evidence_tape (run_id, step_idx, timestamp, node_id, operator_type, "
                "model_used, tokens_in, tokens_out, cost_usd, latency_ms, tool_name, tool_hash, "
                "policy_verdict, mast_flags_json, payload_summary, prev_hash, entry_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id, entry.step_idx, entry.timestamp, entry.node_id, entry.operator_type,
                    entry.model_used, entry.tokens_in, entry.tokens_out, entry.cost_usd,
                    entry.latency_ms, entry.tool_name, entry.tool_hash, entry.policy_verdict,
                    canonical_json(entry.mast_flags), entry.payload_summary, entry.prev_hash,
                    entry.entry_hash,
                ),
            )  # fmt: skip
            row_id = cur.lastrowid
            if row_id is None:
                raise StorageError("evidence insert returned no row id")
            return row_id

    async def list_evidence(self, run_id: str) -> list[EvidenceEntry]:
        rows = await self._fetchall(
            "SELECT * FROM evidence_tape WHERE run_id = ? ORDER BY entry_id", (run_id,)
        )
        return [
            EvidenceEntry.model_validate(
                {
                    "step_idx": r["step_idx"],
                    "timestamp": r["timestamp"],
                    "node_id": r["node_id"],
                    "operator_type": r["operator_type"],
                    "model_used": r["model_used"],
                    "tokens_in": r["tokens_in"],
                    "tokens_out": r["tokens_out"],
                    "cost_usd": r["cost_usd"],
                    "latency_ms": r["latency_ms"],
                    "tool_name": r["tool_name"],
                    "tool_hash": r["tool_hash"],
                    "policy_verdict": r["policy_verdict"],
                    "mast_flags": json.loads(r["mast_flags_json"]),
                    "payload_summary": r["payload_summary"],
                    "prev_hash": r["prev_hash"],
                    "entry_hash": r["entry_hash"],
                }
            )
            for r in rows
        ]

    async def count_evidence(self, run_id: str) -> int:
        row = await self._fetchone(
            "SELECT COUNT(*) AS n FROM evidence_tape WHERE run_id = ?", (run_id,)
        )
        return int(row["n"]) if row else 0

    # ------------------------------------------------------------------ llm_cache
    async def get_cache(self, cache_key: str) -> dict[str, Any] | None:
        row = await self._fetchone("SELECT * FROM llm_cache WHERE cache_key = ?", (cache_key,))
        if row is None:
            return None
        return {
            "cache_key": row["cache_key"],
            "model": row["model"],
            "response": json.loads(row["response_json"]),
            "tokens_in": row["tokens_in"],
            "tokens_out": row["tokens_out"],
            "created_at": row["created_at"],
        }

    async def put_cache(
        self,
        cache_key: str,
        *,
        model: str,
        response: Any,
        tokens_in: int,
        tokens_out: int,
    ) -> None:
        await self._execute(
            "INSERT OR REPLACE INTO llm_cache (cache_key, model, response_json, tokens_in, "
            "tokens_out, created_at) VALUES (?,?,?,?,?,?)",
            (cache_key, model, canonical_json(response), tokens_in, tokens_out, self._now()),
        )

    async def delete_cache(self, cache_key: str) -> bool:
        return await self._execute("DELETE FROM llm_cache WHERE cache_key = ?", (cache_key,)) > 0

    async def count_cache(self) -> int:
        row = await self._fetchone("SELECT COUNT(*) AS n FROM llm_cache")
        return int(row["n"]) if row else 0
