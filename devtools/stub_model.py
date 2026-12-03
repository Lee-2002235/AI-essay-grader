"""本地假模型，只用于联调 server.py 的成功链路（不联网、不花钱）。

    python _stub_model.py 8901
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

CONTENT = """好的，批改结果如下：
```json
{
  "score": {"语法": 72, "词汇": 78, "结构": 85, "内容": 80},
  "error_list": [
    {"原文片段": "The sun is shine", "错误类型": "语法", "修改建议": "改为 The sun is shining"},
    {"原文片段": "birds is sing", "错误类型": "语法", "修改建议": "改为 birds are singing"},
    {"原文片段": "very happy", "错误类型": "词汇", "修改建议": "可换成 thrilled / overjoyed"}
  ],
  "summary_comment": "结构清晰，时态和主谓一致是主要问题。"
}
```
希望有帮助！"""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(body)
        except ValueError:
            payload = {}
        ok = bool(payload.get("messages"))
        status = 200 if ok else 400
        data = (
            {"choices": [{"index": 0, "message": {"role": "assistant", "content": CONTENT}}]}
            if ok
            else {"error": {"code": "BadRequest", "message": "no messages"}}
        )
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8901
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
