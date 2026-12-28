"""
Pure-Python Turso (libSQL) Hrana HTTP /v2/pipeline adapter.

Provides a drop-in sqlite3-compatible Connection, Cursor, and Row interface so all
existing parameterized queries, transactions, executescript DDL, lastrowid, rowcount,
and `row["col"]` / `row[0]` accesses work identically on Vercel Serverless & Windows.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import threading
import urllib.parse
from typing import Any, Iterable, Iterator

import requests


def _normalize_http_url(raw_url: str) -> str:
    u = (raw_url or "").strip().rstrip("/")
    if u.startswith("libsql://"):
        u = "https://" + u[len("libsql://") :]
    elif u.startswith("ws://"):
        u = "http://" + u[len("ws://") :]
    elif u.startswith("wss://"):
        u = "https://" + u[len("wss://") :]
    return u


def _encode_arg(val: Any) -> dict[str, Any]:
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, (bytes, bytearray, memoryview)):
        return {"type": "blob", "base64": base64.b64encode(bytes(val)).decode("ascii")}
    return {"type": "text", "value": str(val)}


def _decode_cell(cell: dict[str, Any]) -> Any:
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell.get("base64") or "")
    return cell.get("value")


def _split_sql_script(script: str) -> list[str]:
    """Split a multi-statement SQL script on top-level semicolons safely."""
    stmts: list[str] = []
    buf: list[str] = []
    n = len(script)
    i = 0
    in_sq = False
    in_dq = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = script[i]
        nxt = script[i + 1] if i + 1 < n else ""

        if in_line_comment:
            buf.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_block_comment:
            buf.append(ch)
            if ch == "*" and nxt == "/":
                buf.append("/")
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if not in_sq and not in_dq:
            if ch == "-" and nxt == "-":
                in_line_comment = True
                buf.append("--")
                i += 2
                continue
            if ch == "/" and nxt == "*":
                in_block_comment = True
                buf.append("/*")
                i += 2
                continue

        if ch == "'" and not in_dq:
            if in_sq and nxt == "'":
                buf.append("''")
                i += 2
                continue
            in_sq = not in_sq
            buf.append(ch)
            i += 1
            continue

        if ch == '"' and not in_sq:
            if in_dq and nxt == '"':
                buf.append('""')
                i += 2
                continue
            in_dq = not in_dq
            buf.append(ch)
            i += 1
            continue

        if ch == ";" and not in_sq and not in_dq:
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf.clear()
            i += 1
            continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class TursoRow:
    """Drop-in replacement for sqlite3.Row (supports row['col'], row[0], dict(row), row.keys())."""

    __slots__ = ("_cols", "_vals", "_map")

    def __init__(self, cols: list[str], vals: list[Any]) -> None:
        self._cols = cols
        self._vals = vals
        self._map = {c: v for c, v in zip(cols, vals)}

    def keys(self) -> list[str]:
        return list(self._cols)

    def get(self, key: str, default: Any = None) -> Any:
        return self._map.get(key, default)

    def __getitem__(self, key: str | int) -> Any:
        if isinstance(key, int):
            return self._vals[key]
        if key in self._map:
            return self._map[key]
        raise IndexError(f"No column named {key!r}")

    def __contains__(self, key: object) -> bool:
        return key in self._map

    def __len__(self) -> int:
        return len(self._vals)

    def __iter__(self) -> Iterator[Any]:
        # Matches sqlite3.Row iteration behavior when coerced or unpacked;
        # use keys() for dict(row) via MutableMapping protocol below? Wait:
        # In Python `dict(sqlite3.Row)` raises TypeError unless mapping, `sqlite3.Row` iterates VALUES.
        # cms/db.py row_to_dict uses `{k: row[k] for k in row.keys()}`.
        return iter(self._vals)

    def __repr__(self) -> str:
        return f"TursoRow({self._map!r})"


class TursoCursor:
    def __init__(self, cols: list[str], rows: list[TursoRow], rowcount: int, lastrowid: int | None) -> None:
        self._cols = cols
        self._rows = rows
        self._pos = 0
        self.rowcount = rowcount
        self.lastrowid = lastrowid
        self.description = [(c, None, None, None, None, None, None) for c in cols] if cols else None

    def fetchone(self) -> TursoRow | None:
        if self._pos >= len(self._rows):
            return None
        r = self._rows[self._pos]
        self._pos += 1
        return r

    def fetchall(self) -> list[TursoRow]:
        rem = self._rows[self._pos :]
        self._pos = len(self._rows)
        return rem

    def fetchmany(self, size: int = 1) -> list[TursoRow]:
        end = min(len(self._rows), self._pos + max(0, size))
        out = self._rows[self._pos : end]
        self._pos = end
        return out

    def __iter__(self) -> Iterator[TursoRow]:
        return iter(self._rows[self._pos :])


_SESSION_LOCK = threading.Lock()
_SESSION: requests.Session | None = None


def _shared_session() -> requests.Session:
    """One keep-alive HTTP session for the whole process (avoids a new TLS handshake per DB session)."""
    global _SESSION
    with _SESSION_LOCK:
        if _SESSION is None:
            s = requests.Session()
            adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=32)
            s.mount("https://", adapter)
            s.mount("http://", adapter)
            _SESSION = s
        return _SESSION


class TursoConnection:
    """Thread-safe SQLite-compatible connection backed by Turso Hrana HTTP v2."""

    def __init__(self, db_url: str, auth_token: str, timeout: float = 30.0) -> None:
        self.base_url = _normalize_http_url(db_url)
        self.pipeline_url = f"{self.base_url}/v2/pipeline"
        self.auth_token = auth_token.strip()
        self.timeout = timeout
        self.row_factory: Any = sqlite3.Row
        self._lock = threading.RLock()
        self._baton: str | None = None
        self._in_tx: bool = False
        self._closed: bool = False
        self._fk: bool = False
        self._deferred: list[dict[str, Any]] = []
        self._session = _shared_session()
        self._headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }

    def _pipeline(self, reqs: list[dict[str, Any]], close_after: bool = False) -> list[dict[str, Any]]:
        if self._closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")
        payload_reqs = list(reqs)
        if close_after:
            payload_reqs.append({"type": "close"})
        body = {"baton": self._baton, "requests": payload_reqs}
        resp = self._session.post(self.pipeline_url, data=json.dumps(body), headers=self._headers, timeout=self.timeout)
        if resp.status_code >= 400:
            raise sqlite3.OperationalError(f"Turso HTTP {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        self._baton = None if close_after else data.get("baton")
        if data.get("base_url"):
            # Sticky routing URL if Turso returns replica/primary edge url
            new_base = data["base_url"].rstrip("/")
            self.base_url = new_base
            self.pipeline_url = f"{new_base}/v2/pipeline"

        results = data.get("results") or []
        out: list[dict[str, Any]] = []
        for idx, item in enumerate(results):
            if idx >= len(reqs):
                continue  # skip close response
            if item.get("type") == "error":
                err = item.get("error") or {}
                msg = err.get("message") or str(err)
                if "UNIQUE constraint" in msg or "FOREIGN KEY constraint" in msg or "NOT NULL constraint" in msg:
                    raise sqlite3.IntegrityError(msg)
                raise sqlite3.OperationalError(msg)
            out.append((item.get("response") or {}).get("result") or {})
        return out

    def _parse_cursor(self, res: dict[str, Any]) -> TursoCursor:
        cols = [c.get("name") or f"col_{i}" for i, c in enumerate(res.get("cols") or [])]
        raw_rows = res.get("rows") or []
        parsed_rows: list[TursoRow] = []
        for rr in raw_rows:
            vals = [_decode_cell(cell) for cell in rr]
            parsed_rows.append(TursoRow(cols, vals))
        rc = int(res.get("affected_row_count") or 0)
        lrid_raw = res.get("last_insert_rowid")
        lrid = int(lrid_raw) if lrid_raw not in (None, "") else None
        return TursoCursor(cols, parsed_rows, rc, lrid)

    def _tx_prefix(self) -> list[dict[str, Any]]:
        """Statements that must precede the first write of a fresh stream (sent in the SAME HTTP request)."""
        reqs: list[dict[str, Any]] = []
        if self._fk:
            reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys = ON"}})
        reqs.append({"type": "execute", "stmt": {"sql": "BEGIN IMMEDIATE"}})
        return reqs

    @staticmethod
    def _is_read(sql_upper: str) -> bool:
        return sql_upper.startswith(("SELECT", "EXPLAIN", "WITH", "PRAGMA"))

    def _ensure_tx_started(self, sql_upper: str) -> None:
        if not self._in_tx and not sql_upper.startswith(("BEGIN", "COMMIT", "ROLLBACK")) and not self._is_read(sql_upper):
            self._pipeline(self._tx_prefix(), close_after=False)
            self._in_tx = True

    def execute(self, sql: str, parameters: Iterable[Any] = ()) -> TursoCursor:
        with self._lock:
            cleaned = (sql or "").strip()
            low = cleaned.lower()
            # Ignore local-file SQLite PRAGMAs that aren't applicable or fail in remote Hrana
            if low.startswith("pragma journal_mode") or low.startswith("pragma synchronous") or low.startswith("pragma busy_timeout"):
                return TursoCursor([], [], 0, None)
            if low.startswith("pragma foreign_keys"):
                # Deferred: applied inside the first write request (no extra network round trip).
                self._fk = "on" in low or "= 1" in low or "=1" in low
                return TursoCursor([], [], 0, None)
            if low.startswith("begin"):
                if not self._in_tx:
                    self._pipeline(self._tx_prefix(), close_after=False)
                    self._in_tx = True
                return TursoCursor([], [], 0, None)

            args = [_encode_arg(v) for v in (parameters or ())]
            stmt = {"sql": cleaned}
            if args:
                stmt["args"] = args
            upper = cleaned.upper()
            exec_req = {"type": "execute", "stmt": stmt}
            if self._in_tx and upper.startswith("INSERT INTO AUDIT_LOGS"):
                # Fire-and-forget log row: sent together with COMMIT (saves one network round trip).
                self._deferred.append(exec_req)
                return TursoCursor([], [], 1, None)
            if self._in_tx:
                results = self._pipeline([exec_req], close_after=False)
            elif self._is_read(upper) and not self._baton:
                # Stateless read: execute + close the stream in ONE request.
                results = self._pipeline([exec_req], close_after=True)
            elif self._is_read(upper):
                results = self._pipeline([exec_req], close_after=False)
            else:
                # First write: [PRAGMA fk, BEGIN IMMEDIATE, statement] in ONE request.
                prefix = self._tx_prefix()
                results = self._pipeline(prefix + [exec_req], close_after=False)
                self._in_tx = True
                results = results[len(prefix):]
            return self._parse_cursor(results[0] if results else {})

    def executemany(self, sql: str, seq_of_parameters: Iterable[Iterable[Any]]) -> TursoCursor:
        with self._lock:
            cleaned = (sql or "").strip()
            self._ensure_tx_started(cleaned.upper())
            reqs = []
            for params in seq_of_parameters:
                args = [_encode_arg(v) for v in params]
                stmt: dict[str, Any] = {"sql": cleaned}
                if args:
                    stmt["args"] = args
                reqs.append({"type": "execute", "stmt": stmt})
            if not reqs:
                return TursoCursor([], [], 0, None)
            total_rc = 0
            last_id = None
            for i in range(0, len(reqs), 200):
                chunk = reqs[i : i + 200]
                results = self._pipeline(chunk, close_after=False)
                for res in results:
                    total_rc += int(res.get("affected_row_count") or 0)
                    if res.get("last_insert_rowid") not in (None, ""):
                        last_id = int(res["last_insert_rowid"])
            return TursoCursor([], [], total_rc, last_id)

    def executescript(self, sql_script: str) -> None:
        with self._lock:
            stmts = _split_sql_script(sql_script)
            reqs = [{"type": "execute", "stmt": {"sql": s}} for s in stmts if s]
            if not reqs:
                return
            for i in range(0, len(reqs), 100):
                self._pipeline(reqs[i : i + 100], close_after=False)

    def cursor(self) -> "TursoConnection":
        return self

    def commit(self) -> None:
        with self._lock:
            if self._in_tx:
                pending, self._deferred = self._deferred, []
                self._pipeline(pending + [{"type": "execute", "stmt": {"sql": "COMMIT"}}], close_after=True)
                self._in_tx = False
            elif self._baton:
                self._pipeline([], close_after=True)

    def rollback(self) -> None:
        with self._lock:
            self._deferred = []
            if self._in_tx:
                try:
                    self._pipeline([{"type": "execute", "stmt": {"sql": "ROLLBACK"}}], close_after=True)
                except Exception:
                    self._baton = None
                self._in_tx = False
            elif self._baton:
                try:
                    self._pipeline([], close_after=True)
                except Exception:
                    self._baton = None

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._baton:
                try:
                    self._pipeline([], close_after=True)
                except Exception:
                    pass
            self._closed = True
