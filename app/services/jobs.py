import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class JobStore:
    """Small SQLite-backed job store; safe for a single application worker."""

    def __init__(self, database_path: str) -> None:
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    request_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    source_type TEXT,
                    videos_found INTEGER NOT NULL DEFAULT 0,
                    videos_processed INTEGER NOT NULL DEFAULT 0,
                    attempt INTEGER NOT NULL DEFAULT 1,
                    cancel_requested INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    results_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.path, timeout=20)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def create(self, request: dict) -> dict:
        job_id = str(uuid4())
        now = utc_now()
        source_url = request["url"]
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO jobs (
                    job_id, request_json, status, source_url, created_at, updated_at
                ) VALUES (?, ?, 'queued', ?, ?, ?)""",
                (job_id, json.dumps(request), source_url, now, now),
            )
        return self.get(job_id)

    def get(self, job_id: str) -> dict | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        return self._decode(row) if row else None

    def list_recoverable(self) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE status IN ('queued', 'running')"
            ).fetchall()
            connection.execute(
                "UPDATE jobs SET status = 'queued', updated_at = ? WHERE status = 'running'",
                (utc_now(),),
            )
        return [self._decode(row) for row in rows]

    def update(self, job_id: str, **fields: object) -> dict | None:
        allowed = {
            "status", "source_type", "videos_found", "videos_processed",
            "attempt", "cancel_requested", "error", "results_json",
        }
        values = {key: value for key, value in fields.items() if key in allowed}
        if not values:
            return self.get(job_id)
        values["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in values)
        params = [
            json.dumps(value) if key == "results_json" and not isinstance(value, str)
            else int(value) if key == "cancel_requested" else value
            for key, value in values.items()
        ]
        with self._connection() as connection:
            connection.execute(
                f"UPDATE jobs SET {assignments} WHERE job_id = ?",
                (*params, job_id),
            )
        return self.get(job_id)

    def request_cancel(self, job_id: str) -> dict | None:
        return self.update(job_id, cancel_requested=True)

    def retry(self, job_id: str) -> dict | None:
        job = self.get(job_id)
        if not job:
            return None
        if job["status"] not in {"failed", "partial", "cancelled"}:
            raise ValueError("Only failed, partial, or cancelled jobs can be retried.")
        return self.update(
            job_id,
            status="queued",
            attempt=job["attempt"] + 1,
            cancel_requested=False,
            error=None,
            videos_found=0,
            videos_processed=0,
            source_type=None,
            results_json=[],
        )

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict:
        result = dict(row)
        result["request"] = json.loads(result.pop("request_json"))
        result["results"] = json.loads(result.pop("results_json"))
        result["cancel_requested"] = bool(result["cancel_requested"])
        return result
