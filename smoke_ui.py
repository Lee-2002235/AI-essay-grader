"""界面冒烟测试：不开浏览器，直接用 Streamlit 的 AppTest 跑一遍 app.py。

    python smoke_ui.py

不需要 API Key —— 只验证"页面能打开、按钮逻辑不通网络"。
"""

from __future__ import annotations

import atexit
import os
import sys

import streamlit  # noqa: F401  (先确认装了)

from streamlit.testing.v1 import AppTest

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
sys.path.insert(0, BASE_DIR)

# 别污染真实历史库，也别真去调接口。
# 用项目目录下的独立文件名；跑完自动删。
_DB_PATH = os.path.join(BASE_DIR, "_ui_test.db")
os.environ["ESSAY_DB_PATH"] = _DB_PATH

# 关键：必须让 app.py 读不到真实密钥，否则点按钮会真的调接口、花掉额度。
# 设成空字符串 —— load_dotenv() 默认不覆盖已存在的环境变量，所以 .env 里的值会被挡在外面。
os.environ["DASHSCOPE_API_KEY"] = ""


def _cleanup() -> None:
    for suffix in ("", "-journal", "-wal", "-shm"):
        try:
            os.remove(_DB_PATH + suffix)
        except OSError:
            pass


atexit.register(_cleanup)


def find_button(app, keyword):
    for button in app.button:
        if keyword in button.label:
            return button
    raise AssertionError(f"页面上找不到按钮：{keyword}")


def main() -> int:
    checks = []

    app = AppTest.from_file("app.py", default_timeout=60).run()
    checks.append(("首屏无异常", len(app.exception) == 0))
    checks.append(
        ("标题渲染", any("AI 英文作文批改系统" in t.value for t in app.title))
    )
    checks.append(("作文输入框存在", len(app.text_area) == 1))
    checks.append(("侧边栏存在", bool(app.sidebar)))

    find_button(app, "开始批改").click()
    app.run()
    checks.append(
        ("空作文提示", any("请先粘贴作文" in w.value for w in app.warning))
    )

    app.text_area[0].input("Today is a good day. I go to the park with my friends.")
    find_button(app, "开始批改").click()
    app.run()
    checks.append(
        ("未配置 key 的提示", any("还没配置 API Key" in e.value for e in app.error))
    )
    checks.append(("点按钮后无崩溃", len(app.exception) == 0))

    # 塞一条中文键历史，确认统计和导出不再全 0
    import db
    from core import normalize_result

    db.init_db()
    db.save_history(
        "seed essay",
        normalize_result(
            {
                "score": {"语法": 88, "词汇": 76, "结构": 90, "内容": 82},
                "error_list": [{"原文片段": "The sun is shine", "错误类型": "语法", "修改建议": "is shining"}],
                "summary_comment": "整体不错。",
            }
        ),
    )

    app2 = AppTest.from_file("app.py", default_timeout=60).run()
    checks.append(("带历史重跑无异常", len(app2.exception) == 0))
    checks.append(("历史计数显示", any("共 1 条记录" in c.value for c in app2.caption)))

    # 模拟"批改成功"：直接塞一份结果进 session_state，验证结果区渲染不崩
    seeded = normalize_result(
        {
            "score": {"语法": 88, "词汇": 76, "结构": 90, "内容": 82},
            "error_list": [{"原文片段": "The sun is shine", "错误类型": "语法", "修改建议": "is shining"}],
            "summary_comment": "整体不错，注意时态。",
        }
    )
    app3 = AppTest.from_file("app.py", default_timeout=60)
    app3.session_state["last_result"] = seeded
    app3.run()
    checks.append(("结果区渲染无异常", len(app3.exception) == 0))
    checks.append(
        ("四维指标出现", len(app3.metric) >= 4)
    )
    checks.append(
        (
            "错误条目渲染",
            any("is shining" in (w.value or "") for w in list(app3.markdown) + list(app3.text)),
        )
    )

    # 全维度缺失的极端结果也不能崩
    app4 = AppTest.from_file("app.py", default_timeout=60)
    app4.session_state["last_result"] = {
        "score": {"grammar": None, "vocabulary": None, "structure": None, "content": None},
        "error_list": [],
        "summary_comment": "",
    }
    app4.run()
    checks.append(("空结果不崩", len(app4.exception) == 0))

    print()
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")

    failed = [name for name, ok in checks if not ok]
    print()
    print("全部通过" if not failed else f"失败 {len(failed)} 项：{failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
