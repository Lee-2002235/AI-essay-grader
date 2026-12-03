"""AI 英文作文批改系统 —— Streamlit 界面层。

界面只做三件事：收作文、调 grader、把结果和历史的展示出来。
所有解析和容错都在 core / grader 里，这里不出现裸下标取键。
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime

import streamlit as st

from core import DIM_LABELS, DIM_ORDER, average_score
from db import (
    clear_all,
    delete_record,
    export_all,
    get_history,
    get_stats,
    init_db,
    load_result,
    save_history,
)
from grader import GradeError, grade_essay

try:  # python-dotenv 是可选的：没有它也能用环境变量 / Streamlit Secrets
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

DEFAULT_MODEL = "qwen3.6-flash"

st.set_page_config(page_title="AI 英文作文批改系统", page_icon="✨", layout="wide")


# --------------------------------------------------------------------------- #
# 配置读取：环境变量优先，其次 Streamlit Secrets
# --------------------------------------------------------------------------- #
def _secret(name: str, default=None):
    """读 Streamlit Secrets；本地没有 secrets 文件时安静返回默认值。"""
    try:
        value = st.secrets[name]
    except Exception:
        return default
    return value if value else default


def _setting(env_name: str, default=None):
    return os.getenv(env_name) or _secret(env_name, default)


API_KEY = _setting("DASHSCOPE_API_KEY")
MODEL = _setting("DASHSCOPE_MODEL", DEFAULT_MODEL)

init_db()

if "last_result" not in st.session_state:
    st.session_state.last_result = None
if "confirm_clear" not in st.session_state:
    st.session_state.confirm_clear = False


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def fmt_score(value) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    return f"{value:g} 分"


def fmt_avg(value) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    return f"{value:.1f} 分"


def short_text(value, limit: int = 22) -> str:
    text = (value or "").replace("\n", " ").strip()
    if not text:
        return "(无内容)"
    return text[:limit] + ("…" if len(text) > limit else "")


# --------------------------------------------------------------------------- #
# 侧边栏：历史 / 统计 / 导出
# --------------------------------------------------------------------------- #
def render_sidebar() -> None:
    with st.sidebar:
        st.markdown("### 📜 历史记录")

        if st.button("🗑️ 清空所有", type="secondary"):
            if st.session_state.confirm_clear:
                deleted = clear_all()
                st.session_state.confirm_clear = False
                st.success(f"已清空 {deleted} 条记录")
                st.rerun()
            else:
                st.session_state.confirm_clear = True
                st.warning("⚠️ 再点一次确认清空")

        st.divider()

        records = get_history(limit=20)
        if not records:
            st.info("暂无历史记录")
        else:
            st.caption(f"共 {len(records)} 条记录")
            for row in records:
                render_history_item(row)

        render_stats_block()
        render_export_block()


def render_history_item(row: dict) -> None:
    record_id = row.get("id", 0)
    created = str(row.get("created_at") or "")[:16]

    col1, col2 = st.columns([6, 1])
    with col1:
        st.markdown(f"**{short_text(row.get('essay'))}** · {fmt_avg(row.get('avg_score'))}")
        st.caption(created)
    with col2:
        if st.button("🗑️", key=f"del_{record_id}", help="删除此条"):
            delete_record(record_id)
            st.rerun()

    with st.expander("📖 查看完整", expanded=False):
        st.markdown("**📝 原文**")
        st.text(row.get("essay") or "(空)")
        st.divider()

        result = load_result(row)
        scores = result["score"]

        st.markdown("**📊 4 维评分**")
        columns = st.columns(4)
        for column, key in zip(columns, DIM_ORDER):
            column.metric(DIM_LABELS[key], fmt_score(scores.get(key)))

        errors = result["error_list"]
        if errors:
            st.markdown("**🔍 错误列表**")
            for error in errors:
                st.write(
                    f"- `{error['original']}`"
                    f"（{error['type'] or '未分类'}）"
                    f" → {error['suggestion']}"
                )

        if result["summary_comment"]:
            st.markdown("**📝 总评**")
            st.info(result["summary_comment"])

    st.divider()


def render_stats_block() -> None:
    st.divider()
    with st.expander("📊 统计", expanded=False):
        stats = get_stats()
        if stats["total"] == 0:
            st.info("还没有记录")
            return

        col1, col2 = st.columns(2)
        col1.metric("总记录", stats["total"])
        col2.metric("平均分", fmt_avg(stats["avg"]))
        col3, col4 = st.columns(2)
        col3.metric("最高分", fmt_avg(stats["max"]))
        col4.metric("最低分", fmt_avg(stats["min"]))

        dim_avg = stats["dim_avg"]
        if any(isinstance(v, (int, float)) for v in dim_avg.values()):
            st.caption("4 维度平均分")
            st.bar_chart(
                {DIM_LABELS[key]: (dim_avg[key] or 0) for key in DIM_ORDER}
            )


def render_export_block() -> None:
    with st.expander("📥 导出", expanded=False):
        records = export_all()
        if not records:
            st.info("还没有可导出的记录")
            return

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        json_text = json.dumps(records, ensure_ascii=False, indent=2, default=str)
        st.download_button(
            "⬇️ JSON 完整数据",
            data=json_text,
            file_name=f"essay_history_{stamp}.json",
            mime="application/json",
        )

        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "时间", "总分", "作文摘要", *[DIM_LABELS[k] for k in DIM_ORDER]])
        for row in records:
            scores = load_result(row)["score"]
            writer.writerow(
                [
                    row.get("id"),
                    row.get("created_at"),
                    "" if row.get("avg_score") is None else round(row["avg_score"], 1),
                    short_text(row.get("essay"), 80),
                    *["" if scores[k] is None else scores[k] for k in DIM_ORDER],
                ]
            )

        st.download_button(
            "⬇️ CSV 表格（Excel 可打开）",
            data=buffer.getvalue().encode("utf-8-sig"),
            file_name=f"essay_history_{stamp}.csv",
            mime="text/csv",
        )


# --------------------------------------------------------------------------- #
# 主区域：批改 + 结果展示
# --------------------------------------------------------------------------- #
def render_result(result: dict) -> None:
    scores = result["score"]
    st.subheader("📊 4 维评分")

    columns = st.columns(4)
    for column, key in zip(columns, DIM_ORDER):
        column.metric(DIM_LABELS[key], fmt_score(scores.get(key)))

    st.subheader("🔍 错误列表")
    errors = result["error_list"]
    if not errors:
        st.success("没有发现明显错误 👍")
    else:
        for error in errors:
            label = f"{error['type'] or '建议'} | {short_text(error['original'], 40)}"
            with st.expander(label):
                st.write(f"**原文**：{error['original'] or '（未给出）'}")
                st.write(f"**修改建议**：{error['suggestion'] or '（未给出）'}")

    st.subheader("📝 总评")
    average = average_score(scores)
    if isinstance(average, (int, float)):
        if average >= 85:
            st.success("✨ 太棒了！继续保持！")
        elif average >= 70:
            st.info("💪 不错，再细心一点会更好")
        else:
            st.warning("🌱 每一次写作都是进步，继续加油")
    st.write(result["summary_comment"] or "（模型没有给出总评）")


def main() -> None:
    render_sidebar()

    st.title("✨ AI 英文作文批改系统")
    st.write("粘贴你的英文作文，AI 会按 4 维（语法/词汇/结构/内容）批改。")

    essay = st.text_area(
        "请粘贴你的英文作文：",
        height=200,
        placeholder="例如：Today is a good day. I go to the park with my friends...",
    )

    if st.button("开始批改 ✨", type="primary"):
        text = essay.strip()
        if not text:
            st.warning("⚠️ 请先粘贴作文哦～")
        elif not API_KEY:
            st.error(
                "⚠️ 还没配置 API Key。本地请在项目根目录建 .env 写入 "
                "`DASHSCOPE_API_KEY=你的密钥`；部署到 Streamlit Cloud 请在 "
                "Settings → Secrets 里配置同名项，然后重启应用。"
            )
        else:
            with st.spinner("✨ AI 正在认真看你的作文..."):
                try:
                    result = grade_essay(API_KEY, text, MODEL)
                except GradeError as exc:
                    st.error(f"批改失败：{exc}")
                else:
                    save_history(text, result)
                    st.session_state.last_result = result

    if st.session_state.last_result:
        render_result(st.session_state.last_result)

    st.caption(f"当前模型：`{MODEL}`（可用环境变量 DASHSCOPE_MODEL 覆盖）")


main()
