"""纯逻辑层：解析模型输出、把各种写法的评分归一化。

这一层不依赖 streamlit / requests，所以可以脱离界面单独跑测试。
所有对外函数的输入都假定"可能是任何东西"（模型不听话是常态），
坏数据一律降级处理，不抛异常、不把分数静默变成 0。
"""

from __future__ import annotations

import json
import re
from typing import Any

# 四个维度的内部主键用英文，中文只用于展示
DIM_ORDER = ("grammar", "vocabulary", "structure", "content")

DIM_LABELS = {
    "grammar": "语法",
    "vocabulary": "词汇",
    "structure": "结构",
    "content": "内容",
}

# 模型返回的键名五花八门，全部折到英文主键上
_ALIASES = {
    "grammar": ("语法", "语法分", "语法得分", "grammar", "grammer", "grammatical"),
    "vocabulary": ("词汇", "词汇分", "词汇得分", "vocabulary", "vocab", "words"),
    "structure": ("结构", "结构分", "结构得分", "structure", "organization", "organisation"),
    "content": ("内容", "内容分", "内容得分", "content", "ideas"),
}

_ERR_KEYS = {
    "original": ("原文片段", "原文", "片段", "原句", "original", "snippet", "text", "quote"),
    "type": ("错误类型", "类型", "type", "category"),
    "suggestion": ("修改建议", "建议", "suggestion", "fix", "advice"),
}

SCORE_KEYS = ("score", "scores", "评分", "分数", "维度评分")
ERROR_LIST_KEYS = ("error_list", "errors", "错误列表", "错误")
SUMMARY_KEYS = ("summary_comment", "总评", "总评价", "summary", "comment")

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


class ModelOutputError(Exception):
    """模型返回的内容无法解析成预期结构。"""


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def _norm_key(value: Any) -> str:
    return str(value).strip().lower()


def to_score(value: Any) -> float | None:
    """把模型返回的分数转成 0-100 的 float；转不了返回 None（不再用 0 冒充）。"""
    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        # 兼容 "85"、"85分"、"85/100"、"85%" 这些写法
        match = _NUM_RE.search(value)
        if not match:
            return None
        num = float(match.group())
    else:
        return None

    if num != num or num in (float("inf"), float("-inf")):  # NaN / inf
        return None
    return max(0.0, min(100.0, num))


def _first_value(data: dict, keys: tuple[str, ...], default: Any) -> Any:
    """按候选键名取值，先精确匹配，再忽略大小写匹配。"""
    if not isinstance(data, dict):
        return default

    for key in keys:
        if key in data:
            return data[key]

    lowered = {_norm_key(k): v for k, v in data.items()}
    for key in keys:
        hit = lowered.get(_norm_key(key))
        if hit is not None:
            return hit
    return default


# --------------------------------------------------------------------------- #
# 归一化
# --------------------------------------------------------------------------- #
def normalize_scores(raw: Any) -> dict[str, float | None]:
    """{任意键: 分数} -> {英文主键: 分数或 None}。中文键、英文键、混写都能吃。"""
    result: dict[str, float | None] = {key: None for key in DIM_ORDER}
    if not isinstance(raw, dict):
        return result

    lowered = {_norm_key(k): v for k, v in raw.items()}
    for english_key in DIM_ORDER:
        for alias in _ALIASES[english_key]:
            if _norm_key(alias) not in lowered:
                continue
            score = to_score(lowered[_norm_key(alias)])
            if score is not None:
                result[english_key] = score
                break
    return result


def normalize_error_list(raw: Any) -> list[dict[str, str]]:
    """错误列表归一化；模型给字符串、给单个 dict、少字段都不会炸。"""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []

    errors: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, str):
            text = item.strip()
            if text:
                errors.append({"original": text, "type": "", "suggestion": ""})
            continue
        if not isinstance(item, dict):
            continue

        entry = {}
        for field, candidates in _ERR_KEYS.items():
            value = _first_value(item, candidates, "")
            if not isinstance(value, str):
                value = "" if value is None else str(value)
            entry[field] = value.strip()

        if any(entry.values()):
            errors.append(entry)
    return errors


def normalize_result(raw: Any) -> dict:
    """把模型返回的原始 dict 整理成固定结构。"""
    if not isinstance(raw, dict):
        raise ModelOutputError("模型返回的顶层不是 JSON 对象")

    scores = normalize_scores(_first_value(raw, SCORE_KEYS, {}))
    errors = normalize_error_list(_first_value(raw, ERROR_LIST_KEYS, []))
    summary = _first_value(raw, SUMMARY_KEYS, "")
    if not isinstance(summary, str):
        summary = "" if summary is None else str(summary)

    return {
        "score": scores,
        "error_list": errors,
        "summary_comment": summary.strip(),
    }


def average_score(scores: Any) -> float | None:
    """四个维度里有效分数的平均值；一个都没有则返回 None。"""
    if not isinstance(scores, dict):
        return None
    values = [v for v in scores.values() if isinstance(v, (int, float))]
    if not values:
        return None
    return sum(values) / len(values)


# --------------------------------------------------------------------------- #
# JSON 解析
# --------------------------------------------------------------------------- #
def _extract_json_object(text: str) -> dict:
    """从"前后夹着废话"的文本里抠出第一个完整的 JSON 对象。"""
    start = text.find("{")
    if start == -1:
        raise ModelOutputError("模型返回里找不到 JSON")

    depth = 0
    in_string = False
    escaped = False

    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                chunk = text[start : index + 1]
                try:
                    return json.loads(chunk)
                except json.JSONDecodeError as exc:
                    raise ModelOutputError(f"JSON 解析失败：{exc.msg}") from exc

    raise ModelOutputError("模型返回的 JSON 不完整（缺少右花括号）")


def parse_model_json(text: Any) -> dict:
    """解析模型回复正文：去掉 ``` 围栏，容忍前后多余文字。"""
    if not isinstance(text, str) or not text.strip():
        raise ModelOutputError("模型返回了空内容")

    body = text.strip()

    # 去掉 ```json ... ``` / ``` ... ``` 围栏
    if body.startswith("```"):
        body = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", body)
        body = re.sub(r"\s*```$", "", body).strip()

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        data = _extract_json_object(body)

    if not isinstance(data, dict):
        raise ModelOutputError("模型返回的 JSON 顶层不是对象")
    return data


def parse_and_normalize(text: Any) -> dict:
    """一步到位：正文 -> 归一化结果。"""
    return normalize_result(parse_model_json(text))
