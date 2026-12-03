"""HTTP 服务层：给前端提供 JSON 接口，并托管 static/ 里的静态页面。

    python -m uvicorn server:app --reload
    # 或者
    python server.py

密钥只在这一层读取（环境变量 / .env），永远不会下发给浏览器。
"""

from __future__ import annotations

import csv
import io
import os
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import db
from core import DIM_LABELS, DIM_ORDER, average_score
from grader import GradeError, grade_essay

try:  # 本地开发时读 .env；线上用平台注入的环境变量
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DEFAULT_MODEL = "qwen3.6-flash"
MAX_ESSAY = 20000

app = FastAPI(title="Redline · AI 英文作文批改", docs_url="/api/docs", openapi_url="/api/openapi.json")

# 不管用 uvicorn 还是 python server.py 启动，都要保证表存在（建表是幂等的）
db.init_db()


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #
def model_name() -> str:
    return os.getenv("DASHSCOPE_MODEL") or DEFAULT_MODEL


def api_key() -> str:
    return (os.getenv("DASHSCOPE_API_KEY") or "").strip()


class GradeRequest(BaseModel):
    essay: str = Field(min_length=1, max_length=MAX_ESSAY)


def to_row(row: dict) -> dict:
    """数据库一行 -> 前端要用的结构。"""
    result = db.load_result(row)
    return {
        "id": row.get("id"),
        "essay": row.get("essay") or "",
        "score": result["score"],
        "average": row.get("avg_score") if isinstance(row.get("avg_score"), (int, float)) else None,
        "error_list": result["error_list"],
        "summary_comment": result["summary_comment"],
        "created_at": str(row.get("created_at") or ""),
    }


@app.get("/api/config")
def get_config() -> dict:
    return {
        "model": model_name(),
        "configured": bool(api_key()),
        "dimensions": [{"key": key, "label": DIM_LABELS[key]} for key in DIM_ORDER],
        "max_essay": MAX_ESSAY,
    }


# --------------------------------------------------------------------------- #
# 批改
# --------------------------------------------------------------------------- #
@app.post("/api/grade")
def create_grade(payload: GradeRequest) -> dict:
    essay = payload.essay.strip()
    if not essay:
        raise HTTPException(status_code=400, detail="作文内容不能为空")
    if len(essay) > MAX_ESSAY:
        raise HTTPException(status_code=400, detail=f"作文太长了，请控制在 {MAX_ESSAY} 字符以内")

    key = api_key()
    if not key:
        raise HTTPException(
            status_code=400,
            detail="服务端还没配置 DASHSCOPE_API_KEY，请检查 .env 或部署平台的环境变量",
        )

    try:
        result = grade_essay(key, essay, model_name())
    except GradeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    saved = db.save_history(essay, result)

    return {
        "id": saved.get("id"),
        "essay": essay,
        "score": result["score"],
        "average": average_score(result["score"]),
        "error_list": result["error_list"],
        "summary_comment": result["summary_comment"],
        "created_at": str(saved.get("created_at") or ""),
    }


# --------------------------------------------------------------------------- #
# 历史 / 统计 / 导出
# --------------------------------------------------------------------------- #
@app.get("/api/history")
def list_history(limit: int = Query(default=20, ge=1, le=200)) -> dict:
    rows = [to_row(row) for row in db.get_history(limit=limit)]
    return {"items": rows, "count": len(rows)}


@app.delete("/api/history/{record_id}")
def delete_one(record_id: int) -> dict:
    if not db.delete_record(record_id):
        raise HTTPException(status_code=404, detail="记录不存在")
    return {"deleted": True, "id": record_id}


@app.delete("/api/history")
def delete_all() -> dict:
    return {"deleted": db.clear_all()}


@app.get("/api/stats")
def get_stats() -> dict:
    stats = db.get_stats()
    return {
        "total": stats["total"],
        "avg": stats["avg"],
        "max": stats["max"],
        "min": stats["min"],
        "dim_avg": stats["dim_avg"],
        "dimensions": [{"key": key, "label": DIM_LABELS[key]} for key in DIM_ORDER],
    }


@app.get("/api/export")
def export(fmt: str = Query(default="csv", pattern="^(csv|json)$")) -> Response:
    rows = db.export_all()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if fmt == "json":
        import json

        body = json.dumps(rows, ensure_ascii=False, indent=2, default=str)
        return Response(
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="redline_{stamp}.json"'},
        )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "时间", "总分", "作文", *[DIM_LABELS[key] for key in DIM_ORDER]])
    for row in rows:
        scores = db.load_result(row)["score"]
        writer.writerow(
            [
                row.get("id"),
                row.get("created_at"),
                "" if row.get("avg_score") is None else round(row["avg_score"], 1),
                " ".join((row.get("essay") or "").split())[:200],
                *["" if scores[key] is None else scores[key] for key in DIM_ORDER],
            ]
        )

    return Response(
        content=buffer.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="redline_{stamp}.csv"'},
    )


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "model": model_name(), "configured": bool(api_key())}


# --------------------------------------------------------------------------- #
# 静态页面（放最后，避免吃掉 /api 路由）
# --------------------------------------------------------------------------- #
@app.get("/")
def index() -> FileResponse:
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    db.init_db()
    uvicorn.run(
        "server:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )
