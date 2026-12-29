# 配电网本体模型构建与知识推理系统

基于 **OWL 2（`rdflib` + `owlrl`）** 与 **确定性规则引擎（R1–R9）** 的 10kV 配电网领域本体模型、静态可视化与推理 API 系统。**零外部数据库/独立服务依赖**，单机本地一条命令即可启动演示。

## 目录结构

- `ontology/tbox.ttl`：OWL 2 TBox 本体模型（21 个核心类、23 条对象属性、23 条数据属性、9 条推理规则声明）
- `ontology/abox_sandbox.ttl`：双联络微缩沙盘（2 变电站 + 3 馈线 X/Y/Z + 2 联络开关 L1/L2 + 7 台配变 + 8 组用户 + 2 张检修工单，馈线零静态双存负荷）
- `backend/reasoner/`：混合推理引擎（OWL-RL 语义闭包 + 确定性规则 R1–R9 + Proof Trace + What-if 克隆沙箱）
- `backend/agent/`：双模式自然语言翻译器与确定性执行器（模型仅负责将人话翻译为结构化 `AgentQueryPlan`，经服务端实体/类型严格校验后由本体引擎实算全部结论）
- `backend/api/`：FastAPI 接口与冻结版 Pydantic 数据契约（默认输出 `application/json; charset=utf-8`，自动托管 `frontend/dist`）
- `frontend/`：交互式前端工作台（React + Vite + TypeScript + Tailwind CSS v4 + `shadcn/ui` + Cytoscape.js + ECharts，统一亮色 `Light Slate` 主题，构建产物位于 `frontend/dist/`）
- `scripts/generate_visualizations.py`：从 `tbox.ttl` / `abox_sandbox.ttl` 动态解析生成 SVG + Mermaid 可视化与几何校验
- `docs/design_doc.md`：约 800 字设计文档
- `docs/verification_report.md`：5 道推理验证题预期答案、实测结果与规则链核对报告
- `docs/ontology_visualization.md` & `docs/diagrams/*.svg`：静态本体与沙盘拓扑可视化
- `docs/presentation_and_qa_guide.md`：完整项目演示讲解稿、Demo 实操剧本、本体全量属性/规则字典与深度追问防御手册
- `verification/verify_5_questions.py`：5 道推理验证题一键实跑核对脚本
- `tests/`：本体推理、缺陷回归与后端 API 全量自动化测试

## 环境安装（Python 3.11+）

推荐使用 `uv`（或标准 `python -m venv` + `pip`）：

```powershell
# 方式 A：使用 uv（推荐）
uv venv --python 3.13 .venv
uv pip install --python .venv\Scripts\python.exe rdflib owlrl pydantic fastapi uvicorn httpx pytest
```

```powershell
# 方式 B：使用标准 pip 可编辑安装（pyproject.toml 已配置 setuptools 仅发现 backend*）
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

## 一键启动完整演示系统（前后端单端口）

前端已预构建至 `frontend/dist/`，启动后端即可在同一端口访问完整交互页面与全部 API：

```powershell
.\.venv\Scripts\python.exe run_server.py
```

Windows 下也可直接双击根目录的 `start.bat`（单窗口、自带自动开页面与停服），见下节。

默认监听 `http://127.0.0.1:8000`：
- 交互式配电网本体与推理工作台：`http://127.0.0.1:8000/`（含 ABox 拓扑 / TBox 21 类视图切换、ECharts 实时动态负荷图、开关一键 What-if 变位/故障注入、5 道验证题实算与自然语言 Agent 规则链联动高亮）
- 交互式 OpenAPI 文档：`http://127.0.0.1:8000/docs`
- 健康检查：`GET http://127.0.0.1:8000/api/health`

### Windows 一键启动 / 停止（`start.bat` / `stop.bat`）

仓库根目录提供两个批处理脚本，双击即可，不需要开命令行：

- `start.bat`：校验 `.venv` 解释器与 `run_server.py` → **在脚本自己的窗口里前台运行服务**（窗口标题「配电网推理服务 8000」，日志实时可见；`Ctrl+C` 或关闭该窗口即停止，全程只有一个终端窗口）→ 后台静默轮询 8000 端口，服务就绪后自动用默认浏览器打开 `http://127.0.0.1:8000/`。端口已在监听时不重复启动，只提示并打开页面。
- `stop.bat`：结束占用 8000 端口监听的进程（`taskkill /F /T`），再复核端口是否释放；端口空闲时只提示「没有正在运行的服务」。用于启动窗口已关掉或找不到时强制停服。

两个脚本均以 **GBK（代码页 936）** 保存，用编辑器修改时请按 GB18030/GBK 打开并另存，否则中文提示会乱码。端口固定在脚本顶部的 `set "PORT=8000"`，如需改动，两个脚本要一起改。启动前设置环境变量 `AI_MEET_NO_BROWSER=1` 可禁止 `start.bat` 自动打开浏览器。

### 前端开发与重新构建（可选，Node.js 20+）

```powershell
cd frontend
npm install
# 开发模式（Vite 端口 5173，自动代理 /api 至 http://127.0.0.1:8000）
npm run dev
# 重新构建单端口托管静态产物（输出至 frontend/dist）
npm run build
```

### 可选：启用 OpenAI 兼容大模型翻译（不配置也可离线完整运行）

未配置环境变量时，`/api/chat` 自动使用**本地确定性自然语言解析器**，零外部依赖。若希望接入任意 OpenAI 兼容接口（如 DeepSeek、通义千问、OpenAI、本地 Ollama）做自然语言到结构化查询的翻译，仅通过**服务端环境变量**配置后再启动（出于 SSRF 安全考量，不接受在 HTTP 请求体中传入任意外部 `base_url`；模型只输出结构化 JSON，所有数值与推理结论由本体引擎生成）。

也可以将项目根目录的 `.env.example` 复制为 `.env` 并填入实际配置；通过 `run_server.py` 或 `backend.api.app` 启动时会自动加载 `.env`，已显式设置的系统环境变量优先。`.env` 已加入 `.gitignore`，请勿提交真实 Key。

`LLM_ENABLE_THINKING` 支持 `true` / `false`（也兼容 `1/0`、`yes/no`、`on/off`）；未设置时，SiliconFlow 默认关闭思考模式，其他服务沿用其服务端默认行为。下面以 PowerShell 临时环境变量为例：

```powershell
$env:LLM_BASE_URL = "https://api.deepseek.com/v1"
$env:LLM_API_KEY  = "your-api-key"
$env:LLM_MODEL    = "deepseek-chat"
$env:LLM_ENABLE_THINKING = "false"
.\.venv\Scripts\python.exe run_server.py
```

## 核心接口、参数与错误码约定

| 接口 | 方法 | 请求参数 / Query 默认值 | 说明 |
| --- | --- | --- | --- |
| `/api/health` | `GET` | 无 | 服务状态、本体三元组规模、工程策略阈值假设，以及 `llm_configured`、`llm_model`、`llm_thinking_enabled` 等 LLM 模式状态 |
| `/api/ontology` | `GET` | 无 | 查询 21 个核心类、16 条继承边、对象/数据属性及 9 条规则摘要 |
| `/api/topology` | `GET` | 无 | 查询沙盘实时拓扑节点、边、3 条馈线动态聚合负荷、检修工单与基线规则链 |
| `/api/simulate` | `POST` | JSON: `{switch_overrides: dict[str,bool], faulted_equipment: list[str], isolated_equipment: list[str]}`（各项上限 100） | What-if 开关变位/故障/隔离推演；返回最新拓扑态、反向供电标注、合环与闭锁违规 |
| `/api/questions` | `GET` | 无 | 列出 5 道基准推理验证题元数据（`q1`–`q5`） |
| `/api/questions/{q1..q5}` | `POST` | Query: `include_topology`（默认 `true`） | 执行单道基准推理题，返回实算结论、`structured_result`、完整 `proof_trace` 与 `highlight` |
| `/api/questions/run-all` | `POST` | Query: `include_topology`（默认 `false`） | 一键批量运行全部 5 道基准推理题 |
| `/api/chat` | `POST` | JSON: `{question: str (1~2000非空字符), include_topology: bool (默认 false)}` | 自然语言提问：返回 `translator_mode`、`llm_model`、`llm_thinking_enabled`（仅大模型模式非空）、`parsed_query`、引擎实算 `answer`、`proof_trace` 与 `highlight` |

### 5 道验证题 `structured_result` 核心字段速查
- **`q1`**：`de_energized_segments`, `de_energized_transformers`, `total_affected_households`, `critical_alerts`, `feeder_x_load_kw`, `transfer_candidates[]`
- **`q2`**：`overloaded_feeders`, `heavyload_feeders`, `overloaded_transformers[]`, `transfer_candidates[]`, `post_transfer_feeders`
- **`q3`**：`TransferCandidateOut` 完整字段（含 `feasible`, `rejection_reasons[]`, `backup_projected_load_kw`, `backup_projected_load_rate`）
- **`q4`**：`order_id`, `order_status`, `is_currently_locked`, `isolation_switches`, `without_pre_transfer_households`, `with_pre_transfer_households`, `reduced_outage_households`, `recommended_pre_transfer`, `critical_alerts`, `post_transfer_feeders`
- **`q5`**：`suspect_equipment`, `refined_with_prot_s1`, `supply_direction_reversed`, `post_outage_households`, `currently_supplied_by`, `feeders`

### 统一错误状态码
- **`400 Bad Request`**：实体类型不匹配（如把 `Line_X1` 传入开关变位、把 `WO-2026-01` 注入故障）、参数语义不合法或缺少必要设备参数。
- **`404 Not Found`**：请求的设备 ID（如 `S99`、`WO-2026-99`）或验证题编号（如 `q99`）在本体中不存在。
- **`422 Unprocessable Entity`**：JSON 格式错误、字段类型错误、空白问题或超过长度上限（2000 字符 / 100 项）。

## PowerShell 演示命令

> 所有接口响应均带 `Content-Type: application/json; charset=utf-8`，在 **Windows PowerShell 5.1** 与 **PowerShell 7 (`pwsh`)** 下均可正常显示中文（推荐 PowerShell 7）。

```powershell
# 1. 查询本体类与关系
Invoke-RestMethod http://127.0.0.1:8000/api/ontology | ConvertTo-Json -Depth 4

# 2. 查询沙盘基线拓扑与馈线动态聚合负荷
Invoke-RestMethod http://127.0.0.1:8000/api/topology | Select-Object feeders, maintenance_orders

# 3. 批量运行 5 道推理验证题
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/questions/run-all

# 4. 自然语言提问（带结构化翻译结果与命中规则链）
$body = @{ question = "馈线X的分段开关S1断开后，哪些配变失电？影响多少户？怎么转供？" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/chat -ContentType "application/json; charset=utf-8" -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

## 运行测试与重新生成静态可视化

```powershell
# 运行全量测试（本体推理 + 缺陷回归 + FastAPI 接口与 Agent 测试）
.\.venv\Scripts\python.exe -m pytest -v

# 命令行单独核对 5 道验证题
.\.venv\Scripts\python.exe verification\verify_5_questions.py

# 重新从 tbox.ttl / abox_sandbox.ttl 生成静态 SVG 与 Mermaid 可视化
.\.venv\Scripts\python.exe scripts\generate_visualizations.py
```
