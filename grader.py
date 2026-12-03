"""调用阿里云百炼（DashScope 的 OpenAI 兼容接口）批改作文。

只负责"把请求发出去、把结果拿回来并归一化"，不含任何界面代码。
失败一律抛 GradeError，消息可以直接展示给用户。
"""

from __future__ import annotations

import json
import os

import requests

from core import ModelOutputError, normalize_result, parse_model_json

# 默认走阿里云百炼的 OpenAI 兼容接口；可用环境变量覆盖（自建代理 / 本地联调）
API_URL = (
    os.getenv("DASHSCOPE_API_URL")
    or "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
)
TIMEOUT = 60

SYSTEM_PROMPT = """你是专业英文作文批改老师。接收用户英文作文，严格按照下面要求输出 JSON 结构标准：
{
    "score": {"语法": 0~100, "词汇": 0~100, "结构": 0~100, "内容": 0~100},
    "error_list": [
        {"原文片段": "...", "错误类型": "语法/词汇/句式", "修改建议": "..."}
    ],
    "summary_comment": "总体评价，100-200字"
}
规则：
1. 错误逐条列出，不遗漏关键语法错误
2. 打分客观
3. 只返回 JSON，严禁输出多余内容！"""


class GradeError(Exception):
    """批改失败（网络 / 鉴权 / 额度 / 返回结构），消息面向用户。"""


def _error_detail(response: requests.Response) -> str:
    """从错误响应里尽量抠出 code 和 message。"""
    try:
        payload = response.json()
    except Exception:
        return response.text.strip()[:200] or "（无返回内容）"

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = error.get("code") or error.get("type") or ""
            message = error.get("message") or ""
            detail = " · ".join(part for part in (code, message) if part)
            if detail:
                return detail
        for key in ("message", "msg", "detail"):
            if isinstance(payload.get(key), str):
                return payload[key]
    return "（无法解析的错误响应）"


def _friendly(status_code: int, detail: str) -> str:
    if status_code == 401:
        return "API Key 无效或已被撤销，请检查 .env / Secrets 里的 DASHSCOPE_API_KEY"
    if status_code == 403:
        return f"没有权限调用这个模型（403）：{detail}"
    if status_code == 404:
        return f"模型不存在或未开通（404）：{detail}"
    if status_code == 429:
        return f"调用太频繁或额度用尽（429）：{detail}"
    if status_code >= 500:
        return f"模型服务端异常（{status_code}）：{detail}"
    return f"接口返回 {status_code}：{detail}"


def build_payload(essay: str, model: str, system_prompt: str = SYSTEM_PROMPT) -> dict:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"请批改以下英文作文：\n\n{essay}"},
        ],
        "temperature": 0.3,
    }


def grade_essay(
    api_key: str,
    essay: str,
    model: str,
    timeout: int = TIMEOUT,
    system_prompt: str = SYSTEM_PROMPT,
) -> dict:
    """批改一篇作文，返回 normalize_result() 的结构。"""
    if not api_key:
        raise GradeError("没有配置 API Key")

    payload = build_payload(essay, model, system_prompt)

    try:
        response = requests.post(
            API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json; charset=utf-8",
            },
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise GradeError(f"请求超时（{timeout}s），网络不稳或模型太慢，请重试") from exc
    except requests.RequestException as exc:
        raise GradeError(f"网络请求失败：{exc}") from exc

    if response.status_code != 200:
        raise GradeError(_friendly(response.status_code, _error_detail(response)))

    try:
        body = response.json()
    except ValueError as exc:
        raise GradeError("接口返回的不是 JSON，可能是网关错误") from exc

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise GradeError("接口返回里没有 choices[0].message.content，结构异常") from exc

    try:
        return normalize_result(parse_model_json(content))
    except ModelOutputError as exc:
        raise GradeError(f"模型没有按要求的 JSON 格式返回：{exc}") from exc
