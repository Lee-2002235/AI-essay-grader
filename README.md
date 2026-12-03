# AI 英文作文批改系统

基于 Streamlit + 阿里云百炼（DashScope / Qwen）的英文作文自动批改工具：按 **语法 / 词汇 / 结构 / 内容** 四个维度打分，给出错误清单和总评，历史记录存本地 SQLite，支持统计与导出。

## 功能

- 四维评分（0–100）+ 逐条错误清单 + 总评
- 侧边栏历史：查看完整记录 / 单条删除 / 一键清空
- 统计看板：总数、平均分、最高最低分、四维均分柱状图
- 导出：JSON 完整数据、CSV 表格（Excel 直接可开，带 BOM 不乱码）
- 模型返回中文键、英文键、带 ```json 围栏、前后夹废话，都能正确解析

## 目录结构

```
.
├── app.py           # Streamlit 界面
├── grader.py        # 调百炼接口 + 错误消息
├── core.py          # 纯逻辑：JSON 解析、评分归一化（无 streamlit 依赖）
├── db.py            # SQLite 增删查、统计
├── selftest.py      # 不联网的单元测试
├── smoke_ui.py      # 界面冒烟测试（不开浏览器、不调接口）
├── requirements.txt
├── .env.example
└── .gitignore
```

## 本地运行

```bash
# 1. 建虚拟环境
python -m venv .venv
source .venv/bin/activate          # macOS / Linux
# .venv\Scripts\activate           # Windows PowerShell

# 2. 装依赖
pip install -r requirements.txt

# 3. 配置密钥
cp .env.example .env
# 编辑 .env，把 DASHSCOPE_API_KEY 换成你自己的百炼密钥

# 4. 启动
python -m streamlit run app.py
```

浏览器打开 http://localhost:8501 。

## 配置项

| 变量 | 必填 | 说明 |
|---|---|---|
| `DASHSCOPE_API_KEY` | 是 | 阿里云百炼 API Key，只放在 `.env` 或 Streamlit Secrets |
| `DASHSCOPE_MODEL` | 否 | 默认 `qwen3.6-flash`，改成你控制台里已开通的模型名 |
| `ESSAY_DB_PATH` | 否 | 默认当前目录 `essay_history.db` |

读取顺序都是：**环境变量 → Streamlit Secrets**，所以本地和云端用同一份代码，不用改。

## 部署到 Streamlit Cloud

1. 把仓库推到 GitHub（公开或私有都行）。
2. 打开 https://share.streamlit.io ，GitHub 账号登录。
3. New app → 选仓库 → Main file path 填 `app.py`。
4. Advanced settings → Secrets 填：

```toml
DASHSCOPE_API_KEY = "sk-你的密钥"
DASHSCOPE_MODEL = "qwen3.6-flash"
```

5. Deploy。

> 免费版实例重启后本地 SQLite 可能被清空，适合演示，不适合存正式数据。

## 测试

```bash
python selftest.py    # 逻辑层：解析、归一化、统计（不联网，约 30 项断言）
python smoke_ui.py    # 界面层：标题渲染、空作文校验、未配置 key 提示（不联网）
```

## 密钥安全（重要）

这个仓库曾经把真实 API Key 写在 `.py` 文件里并推到了公开仓库。**删文件、改历史都不是止损，撤销密钥才是。** 正确顺序：

1. 登录阿里云百炼控制台 → API Key 管理 → 删除/禁用泄露的那把 → 重新生成。
2. 查看最近几天的用量和费用，发现异常调用就提交工单。
3. 新密钥只放进 `.env` 或 Streamlit Secrets，任何 `.py`、`README`、issue、截图里都不要出现。

提交前自查：

```bash
git diff --cached | grep -nE 'sk-[A-Za-z0-9]{8,}' && echo "发现疑似密钥，别提交！"
```

如果密钥已经进过公开仓库，**默认它已经泄露**，直接撤销，不要试图先验证它是否还有效。
