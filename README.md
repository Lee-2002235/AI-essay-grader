# Redline · AI 英文作文批改

贴一篇英文作文，按 **语法 / 词汇 / 结构 / 内容** 四个维度打分，逐句指出问题并给出改法，历史记录存本地 SQLite，支持统计与导出。

两套界面共用同一套业务逻辑：

| 界面 | 入口 | 说明 |
|---|---|---|
| **Web**（主） | `server.py` + `static/` | FastAPI + 原生 HTML/CSS/JS，无构建步骤，可部署到任何能跑 Python 的平台 |
| Streamlit（备） | `app.py` | 早期版本，一键部署到 Streamlit Cloud 最省事 |

## 目录结构

```
.
├── server.py                  FastAPI：JSON 接口 + 托管静态页
├── static/
│   ├── index.html             页面结构
│   ├── styles.css             设计系统（深浅色、响应式、动效）
│   └── app.js                 交互逻辑（无框架）
├── app.py                     Streamlit 版本
├── grader.py                  调百炼接口，把错误翻译成人话
├── core.py                    纯逻辑：JSON 解析、评分归一化（无框架依赖）
├── db.py                      SQLite 增删查、统计、导出
├── selftest.py                39 项单元测试（不联网）
├── smoke_ui.py                Streamlit 界面冒烟测试
├── devtools/
│   ├── stub_model.py          本地假模型，联调用，不花钱
│   └── api_check.py           24 项接口验收
├── requirements.txt           Web 版依赖
├── requirements-streamlit.txt Streamlit 版依赖
├── Procfile                   Render / Railway / Heroku 启动命令
└── .env.example
```

## 本地运行

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # Windows: copy .env.example .env
# 编辑 .env，填入自己的 DASHSCOPE_API_KEY

python -m uvicorn server:app --reload
```

打开 http://127.0.0.1:8000 。接口文档在 `/api/docs`。

> 想跑 Streamlit 版：`pip install -r requirements-streamlit.txt` 然后 `python -m streamlit run app.py`。

## 配置

| 变量 | 必填 | 说明 |
|---|---|---|
| `DASHSCOPE_API_KEY` | 是 | 阿里云百炼 API Key。只放 `.env` 或部署平台的环境变量 |
| `DASHSCOPE_MODEL` | 否 | 默认 `qwen3.6-flash` |
| `DASHSCOPE_API_URL` | 否 | 覆盖接口地址，用于自建代理或本地联调 |
| `ESSAY_DB_PATH` | 否 | 默认当前目录 `essay_history.db` |
| `PORT` | 否 | 服务端口，默认 `8000` |

密钥**只在服务端读取**，任何接口都不会把它返回给浏览器。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/config` | 模型名、是否已配置密钥、四维定义 |
| POST | `/api/grade` | `{"essay": "..."}` → 分数、错误清单、总评 |
| GET | `/api/history?limit=20` | 历史记录 |
| DELETE | `/api/history/{id}` | 删除单条 |
| DELETE | `/api/history` | 清空全部 |
| GET | `/api/stats` | 总数、平均/最高/最低、四维均分 |
| GET | `/api/export?fmt=csv\|json` | 导出 |
| GET | `/healthz` | 健康检查 |

## 部署

### Render（推荐，仓库里已带 `render.yaml`）

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Lee-2002235/AI-essay-grader)

点上面的按钮 → 选仓库 → 在弹窗里填 `DASHSCOPE_API_KEY` → 部署。剩下的构建和启动参数 `render.yaml` 里都写好了。

如果手动建服务，按这张表填：

| 字段 | 值 |
|---|---|
| Language | `Python 3` |
| Region | `Singapore` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn server:app --host 0.0.0.0 --port $PORT` |
| 环境变量 | `DASHSCOPE_API_KEY`（必填）、`DASHSCOPE_MODEL`（可选） |

> `Procfile` 只在 Heroku 系平台生效，Render 认的是 Start Command 或 `render.yaml`。

Railway 用同样的 Build / Start 命令即可。

> 免费实例的磁盘是临时的，SQLite 会随重启丢失；且 15 分钟无访问会休眠，冷启动约 30 秒。要长期保存历史就升级实例、挂持久磁盘，并把 `ESSAY_DB_PATH` 指过去。

### Streamlit Cloud（跑旧界面）

Main file path 填 `app.py`，Secrets 里写：

```toml
DASHSCOPE_API_KEY = "sk-你的密钥"
```

## 测试

```bash
python selftest.py                      # 逻辑层：解析 / 归一化 / 统计
python smoke_ui.py                      # Streamlit 界面冒烟测试

# 接口联调（三个终端，不花额度）
python devtools/stub_model.py 8901
python -m uvicorn server:app --port 8519
python devtools/api_check.py
```

## 密钥安全

这个项目的前身曾经把真实 API Key 写进 `.py` 文件并推到了公开仓库。**删文件、改历史都不是止损，撤销密钥才是。**

1. 阿里云百炼控制台 → API Key 管理 → 删除泄露的那把 → 重新生成。
2. 查最近几天的用量和费用，发现异常调用就提工单。
3. 新密钥只放 `.env` 或部署平台的环境变量，任何 `.py`、README、issue、截图里都不要出现。

提交前自查：

```bash
git diff --cached | grep -nE 'sk-[A-Za-z0-9]{8,}' && echo "发现疑似密钥，别提交！"
```

已经进过公开仓库的密钥，**默认已泄露**：直接撤销，不要先"验证它还有没有效"。
