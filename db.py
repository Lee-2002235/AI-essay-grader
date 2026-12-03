"""SQLite 存储层：历史记录的增删查、统计。

数据库文件路径可以用环境变量 ESSAY_DB_PATH 覆盖（测试时用得上）。
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager

from core import DIM_ORDER, ModelOutputError, average_score, normalize_result

DB_PATH = os.getenv("ESSAY_DB_PATH") or "essay_history.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    essay TEXT NOT NULL,
    result_json TEXT NOT NULL,
    avg_score REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""


@contextmanager
def _connect(path: str | None = None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(path: str | None = None) -> None:
    """建库建表，启动时调用一次。"""
    with _connect(path) as conn:
        conn.execute(_SCHEMA)


def save_history(essay: str, result: dict, path: str | None = None) -> dict:
    """保存一条记录，返回写入的整行（含 id / avg_score / created_at）。"""
    avg = average_score(result.get("score"))
    with _connect(path) as conn:
        cursor = conn.execute(
            "INSERT INTO history (essay, result_json, avg_score) VALUES (?, ?, ?)",
            (essay, json.dumps(result, ensure_ascii=False), avg),
        )
        new_id = cursor.lastrowid
        row = conn.execute(
            "SELECT id, essay, result_json, avg_score, created_at FROM history WHERE id = ?",
            (new_id,),
        ).fetchone()
    return dict(row) if row else {"id": new_id, "essay": essay, "avg_score": avg, "created_at": ""}


def get_history(limit: int = 20, path: str | None = None) -> list[dict]:
    with _connect(path) as conn:
        rows = conn.execute(
            "SELECT id, essay, result_json, avg_score, created_at "
            "FROM history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_record(record_id: int, path: str | None = None) -> dict | None:
    with _connect(path) as conn:
        row = conn.execute(
            "SELECT id, essay, result_json, avg_score, created_at FROM history WHERE id = ?",
            (record_id,),
        ).fetchone()
    return dict(row) if row else None


def delete_record(record_id: int, path: str | None = None) -> bool:
    with _connect(path) as conn:
        cursor = conn.execute("DELETE FROM history WHERE id = ?", (record_id,))
        return cursor.rowcount > 0


def clear_all(path: str | None = None) -> int:
    with _connect(path) as conn:
        cursor = conn.execute("DELETE FROM history")
        return cursor.rowcount


def export_all(path: str | None = None) -> list[dict]:
    with _connect(path) as conn:
        rows = conn.execute(
            "SELECT id, essay, result_json, avg_score, created_at "
            "FROM history ORDER BY id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def load_result(row: dict) -> dict:
    """把一行记录里的 result_json 解析成归一化结构；坏数据返回空结构。"""
    try:
        raw = json.loads(row.get("result_json") or "{}")
    except (ValueError, TypeError):
        return {"score": {k: None for k in DIM_ORDER}, "error_list": [], "summary_comment": ""}

    try:
        return normalize_result(raw)
    except ModelOutputError:
        return {"score": {k: None for k in DIM_ORDER}, "error_list": [], "summary_comment": ""}


def dimensions_of(row: dict) -> dict[str, float | None]:
    """单独取一行的四维分数，供 CSV 导出使用。"""
    return load_result(row)["score"]


def get_stats(records: list[dict] | None = None, path: str | None = None) -> dict:
    """总记录数、平均/最高/最低总分，以及四维均分。"""
    if records is None:
        records = export_all(path)

    total = len(records)
    empty = {
        "total": 0,
        "avg": None,
        "max": None,
        "min": None,
        "dim_avg": {key: None for key in DIM_ORDER},
        "scored": 0,
    }
    if total == 0:
        return empty

    averages = [
        row["avg_score"]
        for row in records
        if isinstance(row.get("avg_score"), (int, float))
    ]

    buckets: dict[str, list[float]] = {key: [] for key in DIM_ORDER}
    for row in records:
        for key, value in dimensions_of(row).items():
            if isinstance(value, (int, float)):
                buckets[key].append(value)

    return {
        "total": total,
        "avg": round(sum(averages) / len(averages), 1) if averages else None,
        "max": round(max(averages), 1) if averages else None,
        "min": round(min(averages), 1) if averages else None,
        "dim_avg": {
            key: (round(sum(values) / len(values), 1) if values else None)
            for key, values in buckets.items()
        },
        "scored": len(averages),
    }
