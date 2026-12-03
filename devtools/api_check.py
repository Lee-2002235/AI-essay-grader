"""接口验收脚本（配合 stub_model.py 使用，不联网、不花钱）。

用法：
    # 终端 1：假模型
    python devtools/stub_model.py 8901
    # 终端 2：服务
    $env:DASHSCOPE_API_KEY="test"; $env:DASHSCOPE_API_URL="http://127.0.0.1:8901/v1/chat/completions"
    python -m uvicorn server:app --port 8519
    # 终端 3：验收
    python devtools/api_check.py
"""

import json
import os
import sys

import requests

BASE = os.getenv("REDLINE_BASE", "http://127.0.0.1:8519")
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}{(' · ' + str(extra)) if extra else ''}")


print("--- 编码 ---")
cfg = requests.get(f"{BASE}/api/config", timeout=10).json()
labels = [d["label"] for d in cfg["dimensions"]]
check("四维中文标签未乱码", labels == ["语法", "词汇", "结构", "内容"], labels)
check("模型名", cfg["model"] == "qwen3.6-flash", cfg["model"])
check("configured=true", cfg["configured"] is True)

html = requests.get(f"{BASE}/", timeout=10)
check("首页 200", html.status_code == 200)
check("首页 charset=utf-8", "utf-8" in html.encoding.lower() or "utf-8" in html.headers.get("content-type", "").lower())
check("首页含品牌", "Redline" in html.text)

print("--- 批改 ---")
payload = {"essay": "Today is a good day. The sun is shine and birds is sing."}
r = requests.post(f"{BASE}/api/grade", json=payload, timeout=30)
d = r.json()
check("POST /api/grade 200", r.status_code == 200, r.status_code)
check("四维齐全", set(d["score"]) == {"grammar", "vocabulary", "structure", "content"})
check("平均分 78.75", abs((d["average"] or 0) - 78.75) < 1e-6, d["average"])
check("错误条目 3 条", len(d["error_list"]) == 3, len(d["error_list"]))
check("中文建议未乱码", "shining" in d["error_list"][0]["suggestion"], d["error_list"][0]["suggestion"])
check("总评未乱码", "时态" in d["summary_comment"], d["summary_comment"])
record_id = d["id"]

print("--- 历史 / 统计 ---")
h = requests.get(f"{BASE}/api/history?limit=20", timeout=10).json()
check("历史 1 条", h["count"] == 1, h["count"])
check("历史项含四维", h["items"][0]["score"]["grammar"] == 72)

s = requests.get(f"{BASE}/api/stats", timeout=10).json()
check("统计 total=1", s["total"] == 1)
check("统计四维均分非零", s["dim_avg"]["grammar"] == 72, s["dim_avg"])

print("--- 导出 ---")
csv_res = requests.get(f"{BASE}/api/export?fmt=csv", timeout=10)
check("CSV 200", csv_res.status_code == 200)
check("CSV 带 BOM", csv_res.content.startswith(b"\xef\xbb\xbf"))
check("CSV 表头中文", "语法" in csv_res.content.decode("utf-8-sig").splitlines()[0])
js = requests.get(f"{BASE}/api/export?fmt=json", timeout=10)
check("JSON 导出 200", js.status_code == 200 and len(js.json()) == 1)

print("--- 异常分支 ---")
r400 = requests.post(f"{BASE}/api/grade", json={"essay": "   "}, timeout=10)
check("空作文 400", r400.status_code == 400, r400.status_code)
r422 = requests.post(f"{BASE}/api/grade", json={"essay": ""}, timeout=10)
check("空字符串 422/400", r422.status_code in (400, 422), r422.status_code)
r404 = requests.delete(f"{BASE}/api/history/999999", timeout=10)
check("删不存在的 404", r404.status_code == 404, r404.status_code)

print("--- 删除 ---")
rd = requests.delete(f"{BASE}/api/history/{record_id}", timeout=10)
check("删除成功", rd.status_code == 200 and rd.json()["deleted"] is True)
check("删后为空", requests.get(f"{BASE}/api/history", timeout=10).json()["count"] == 0)

print()
print("全部通过" if all(ok) else f"失败 {ok.count(False)} 项")
sys.exit(0 if all(ok) else 1)
