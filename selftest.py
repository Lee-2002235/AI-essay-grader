"""不联网的单元测试：只覆盖 core 的解析/归一化和 db 的读写统计。

    python selftest.py

放在仓库里是为了以后改 prompt 或换模型时，能一条命令确认"评分没变哑"。
"""

from __future__ import annotations

import atexit
import json
import os
import sys
import unittest

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _BASE_DIR)

# db 的路径在 import 时就定下来了，所以先设环境变量再 import。
# 用项目目录下的独立文件名，避免污染真实历史库；跑完自动删。
_DB_PATH = os.path.join(_BASE_DIR, "_test_history.db")
os.environ["ESSAY_DB_PATH"] = _DB_PATH


def _cleanup() -> None:
    for suffix in ("", "-journal", "-wal", "-shm"):
        try:
            os.remove(_DB_PATH + suffix)
        except OSError:
            pass


atexit.register(_cleanup)

import core  # noqa: E402
import db  # noqa: E402


ZH_RESULT = {
    "score": {"语法": 88, "词汇": 76, "结构": 90, "内容": 82},
    "error_list": [
        {"原文片段": "The sun is shine", "错误类型": "语法", "修改建议": "改为 is shining"}
    ],
    "summary_comment": "整体不错，注意时态。",
}

EN_RESULT = {
    "score": {"grammar": 60, "vocabulary": 70, "structure": 80, "content": 50},
    "error_list": [],
    "summary_comment": "ok",
}


class TestToScore(unittest.TestCase):
    def test_plain_numbers(self):
        self.assertEqual(core.to_score(85), 85.0)
        self.assertEqual(core.to_score(0), 0.0)
        self.assertEqual(core.to_score(100.0), 100.0)

    def test_strings(self):
        self.assertEqual(core.to_score("85"), 85.0)
        self.assertEqual(core.to_score("85分"), 85.0)
        self.assertEqual(core.to_score("85/100"), 85.0)
        self.assertEqual(core.to_score("85%"), 85.0)
        self.assertIsNone(core.to_score("优秀"))
        self.assertIsNone(core.to_score(""))

    def test_clamp_and_garbage(self):
        self.assertEqual(core.to_score(120), 100.0)
        self.assertEqual(core.to_score(-5), 0.0)
        self.assertIsNone(core.to_score(None))
        self.assertIsNone(core.to_score(True))
        self.assertIsNone(core.to_score(False))
        self.assertIsNone(core.to_score([85]))
        self.assertIsNone(core.to_score(float("nan")))


class TestNormalizeScores(unittest.TestCase):
    def test_chinese_keys(self):
        scores = core.normalize_scores(ZH_RESULT["score"])
        self.assertEqual(scores["grammar"], 88.0)
        self.assertEqual(scores["vocabulary"], 76.0)
        self.assertEqual(scores["structure"], 90.0)
        self.assertEqual(scores["content"], 82.0)

    def test_english_keys(self):
        scores = core.normalize_scores(EN_RESULT["score"])
        self.assertEqual(scores["grammar"], 60.0)
        self.assertEqual(scores["content"], 50.0)

    def test_mixed_and_strings(self):
        scores = core.normalize_scores({"语法": "88分", "vocabulary": 70, "结构": None})
        self.assertEqual(scores["grammar"], 88.0)
        self.assertEqual(scores["vocabulary"], 70.0)
        self.assertIsNone(scores["structure"])

    def test_missing_and_extra_keys(self):
        scores = core.normalize_scores({"语法": 88, "总评": "x", "语法错误": 1})
        self.assertEqual(set(scores), set(core.DIM_ORDER))
        self.assertIsNone(scores["content"])

    def test_not_a_dict(self):
        self.assertEqual(
            core.normalize_scores(None),
            {key: None for key in core.DIM_ORDER},
        )


class TestNormalizeErrors(unittest.TestCase):
    def test_chinese_fields(self):
        errors = core.normalize_error_list(ZH_RESULT["error_list"])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["original"], "The sun is shine")
        self.assertEqual(errors[0]["type"], "语法")
        self.assertIn("shining", errors[0]["suggestion"])

    def test_english_fields(self):
        errors = core.normalize_error_list(
            [{"original": "he go", "type": "grammar", "suggestion": "he goes"}]
        )
        self.assertEqual(errors[0]["original"], "he go")
        self.assertEqual(errors[0]["suggestion"], "he goes")

    def test_strings_and_single_dict(self):
        self.assertEqual(core.normalize_error_list(["拼写有误"])[0]["original"], "拼写有误")
        self.assertEqual(core.normalize_error_list({"原文片段": "a"})[0]["original"], "a")

    def test_junk(self):
        self.assertEqual(core.normalize_error_list(None), [])
        self.assertEqual(core.normalize_error_list("not a list"), [])
        self.assertEqual(core.normalize_error_list([None, 3, {}]), [])


class TestNormalizeResult(unittest.TestCase):
    def test_full(self):
        result = core.normalize_result(ZH_RESULT)
        self.assertEqual(result["score"]["grammar"], 88.0)
        self.assertEqual(len(result["error_list"]), 1)
        self.assertEqual(result["summary_comment"], "整体不错，注意时态。")

    def test_missing_sections(self):
        result = core.normalize_result({"score": {"语法": 90}})
        self.assertIsNone(result["score"]["content"])
        self.assertEqual(result["error_list"], [])
        self.assertEqual(result["summary_comment"], "")

    def test_non_string_summary(self):
        self.assertEqual(core.normalize_result({"summary_comment": 123})["summary_comment"], "123")

    def test_not_a_dict(self):
        with self.assertRaises(core.ModelOutputError):
            core.normalize_result(["nope"])


class TestAverage(unittest.TestCase):
    def test_average(self):
        self.assertAlmostEqual(
            core.average_score({"grammar": 80, "vocabulary": None, "structure": 90, "content": 70}),
            80.0,
        )

    def test_no_scores(self):
        self.assertIsNone(core.average_score({"grammar": None}))
        self.assertIsNone(core.average_score(None))


class TestParseModelJson(unittest.TestCase):
    def test_fenced(self):
        text = '```json\n{"score": {"语法": 88}}\n```'
        self.assertEqual(core.parse_model_json(text)["score"]["语法"], 88)

    def test_fence_without_language(self):
        text = '```\n{"score": {}}\n```'
        self.assertEqual(core.parse_model_json(text), {"score": {}})

    def test_preamble_and_trailing_text(self):
        text = '好的，结果如下：\n{"score": {"语法": 88}, "note": "}"}\n希望有帮助！'
        parsed = core.parse_model_json(text)
        self.assertEqual(parsed["score"]["语法"], 88)
        self.assertEqual(parsed["note"], "}")  # 字符串里的花括号不能干扰配对

    def test_empty_and_garbage(self):
        for bad in ("", "   ", None, "不是 JSON"):
            with self.assertRaises(core.ModelOutputError):
                core.parse_model_json(bad)

    def test_non_object_json(self):
        with self.assertRaises(core.ModelOutputError):
            core.parse_model_json("[1, 2, 3]")


class TestDatabase(unittest.TestCase):
    def setUp(self):
        db.init_db()
        db.clear_all()

    def test_roundtrip_chinese_keys(self):
        db.init_db()
        saved = db.save_history("Today is a good day.", core.normalize_result(ZH_RESULT))
        self.assertAlmostEqual(saved["avg_score"], 84.0)
        self.assertIsInstance(saved["id"], int)

        rows = db.get_history()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["essay"], "Today is a good day.")

        scores = db.dimensions_of(rows[0])
        self.assertEqual(scores["grammar"], 88.0)
        self.assertEqual(scores["content"], 82.0)

    def test_stats_not_all_zero(self):
        db.init_db()
        db.save_history("zh", core.normalize_result(ZH_RESULT))
        db.save_history("en", core.normalize_result(EN_RESULT))

        stats = db.get_stats()
        self.assertEqual(stats["total"], 2)
        for key in core.DIM_ORDER:
            self.assertIsNotNone(stats["dim_avg"][key], f"{key} 均分不该是 None")
            self.assertGreater(stats["dim_avg"][key], 0, f"{key} 均分不该是 0")
        self.assertAlmostEqual(stats["avg"], 74.5)

    def test_stats_empty(self):
        db.init_db()
        stats = db.get_stats()
        self.assertEqual(stats["total"], 0)
        self.assertIsNone(stats["avg"])

    def test_legacy_row_without_avg(self):
        db.init_db()
        db.save_history("legacy", core.normalize_result(ZH_RESULT))
        with db._connect() as conn:  # 模拟旧数据：avg_score 为空
            conn.execute("UPDATE history SET avg_score = NULL")

        stats = db.get_stats()
        self.assertEqual(stats["total"], 1)
        self.assertIsNone(stats["avg"])
        self.assertEqual(stats["dim_avg"]["grammar"], 88.0)

    def test_broken_json_row(self):
        db.init_db()
        with db._connect() as conn:
            conn.execute(
                "INSERT INTO history (essay, result_json, avg_score) VALUES (?, ?, ?)",
                ("bad", "{not json", None),
            )
        row = db.get_history()[0]
        self.assertEqual(db.load_result(row)["score"], {key: None for key in core.DIM_ORDER})
        self.assertEqual(db.get_stats()["total"], 1)

    def test_delete_and_clear(self):
        db.init_db()
        db.save_history("a", core.normalize_result(ZH_RESULT))
        db.save_history("b", core.normalize_result(EN_RESULT))
        first_id = db.get_history()[0]["id"]

        self.assertTrue(db.delete_record(first_id))
        self.assertFalse(db.delete_record(999999))
        self.assertEqual(len(db.get_history()), 1)

        self.assertEqual(db.clear_all(), 1)
        self.assertEqual(len(db.get_history()), 0)

    def test_export_shape(self):
        db.init_db()
        db.save_history("x", core.normalize_result(ZH_RESULT))
        rows = db.export_all()
        self.assertEqual(len(rows), 1)
        json.dumps(rows, ensure_ascii=False, default=str)  # 必须可序列化


class FakeResponse:
    """假的 requests.Response，用来在本地把 grader 的各条分支都走一遍。"""

    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def _chat_body(content: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


class TestGrader(unittest.TestCase):
    def setUp(self):
        import grader

        self.grader = grader

    def _call(self, response, **kwargs):
        from unittest.mock import patch

        with patch("grader.requests.post", return_value=response) as mocked:
            result = self.grader.grade_essay("sk-fake-key", "an essay", "qwen3.6-flash", **kwargs)
        return result, mocked

    def test_success_chinese_keys(self):
        body = _chat_body(json.dumps(ZH_RESULT, ensure_ascii=False))
        result, mocked = self._call(FakeResponse(200, body))
        self.assertEqual(result["score"]["grammar"], 88.0)
        self.assertEqual(result["score"]["content"], 82.0)

        payload = mocked.call_args.kwargs["data"].decode("utf-8")
        self.assertIn("qwen3.6-flash", payload)
        headers = mocked.call_args.kwargs["headers"]
        self.assertTrue(headers["Authorization"].startswith("Bearer "))

    def test_success_with_fence_and_chatter(self):
        content = "好的：\n```json\n" + json.dumps(EN_RESULT) + "\n```\n请查收。"
        result, _ = self._call(FakeResponse(200, _chat_body(content)))
        self.assertEqual(result["score"]["grammar"], 60.0)

    def test_bad_status_401(self):
        body = {"error": {"code": "InvalidApiKey", "message": "Invalid API-key provided."}}
        with self.assertRaises(self.grader.GradeError) as ctx:
            self._call(FakeResponse(401, body))
        self.assertIn("API Key 无效", str(ctx.exception))

    def test_bad_status_429(self):
        with self.assertRaises(self.grader.GradeError) as ctx:
            self._call(FakeResponse(429, {"message": "rate limited"}))
        self.assertIn("429", str(ctx.exception))

    def test_missing_choices(self):
        with self.assertRaises(self.grader.GradeError):
            self._call(FakeResponse(200, {"output": "weird"}))

    def test_model_returns_non_json(self):
        with self.assertRaises(self.grader.GradeError) as ctx:
            self._call(FakeResponse(200, _chat_body("我觉得还行，大概 80 分")))
        self.assertIn("JSON", str(ctx.exception))

    def test_network_failure(self):
        from unittest.mock import patch

        import requests

        with patch("grader.requests.post", side_effect=requests.ConnectionError("boom")):
            with self.assertRaises(self.grader.GradeError) as ctx:
                self.grader.grade_essay("sk-fake", "essay", "qwen3.6-flash")
        self.assertIn("网络请求失败", str(ctx.exception))

    def test_timeout(self):
        from unittest.mock import patch

        import requests

        with patch("grader.requests.post", side_effect=requests.Timeout()):
            with self.assertRaises(self.grader.GradeError) as ctx:
                self.grader.grade_essay("sk-fake", "essay", "qwen3.6-flash")
        self.assertIn("超时", str(ctx.exception))

    def test_no_key(self):
        with self.assertRaises(self.grader.GradeError):
            self.grader.grade_essay("", "essay", "qwen3.6-flash")


if __name__ == "__main__":
    unittest.main(verbosity=2)