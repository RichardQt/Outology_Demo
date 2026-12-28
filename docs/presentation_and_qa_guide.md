# 配电网本体模型构建与知识推理——完整演示讲解稿、实操剧本与深度追问防御手册

> 本文档面向项目全流程评审与现场演示，严格对照需求文档 [配电网本体模型构建与知识推理(3)(4).md](../配电网本体模型构建与知识推理(3)(4).md) 的 5 项交付要求编写，涵盖：**交付对齐清单、完整本体属性与规则规格字典、15–20 分钟分幕逐字讲解稿、Web 工作台分步实操剧本、以及 26 个高难追问的防御应答**。全部数据与代码行为均经 `pytest`（28/28 通过）与 `verify_5_questions.py`（5/5 通过）实测核验。

---

## 一、任务要求逐项交付对齐清单（一页总览）

| 任务要求 | 最低门槛 | 本项目实际交付 | 关键文件 / 演示入口 |
| --- | --- | --- | --- |
| **1. 本体模型设计（核心）** | ≥15 个核心类（含继承）、类属性、≥8 条推理规则（故障传播/过载/转供可行性） | **21 个核心类**（5 大域、16 条 `subClassOf` 继承边、7 组 `AllDisjointClasses` 互斥公理）、**23 条对象属性** + **23 条数据属性**（静态/动态解耦，对齐 IEC 61970/61968 CIM）、**9 条混合推理规则（R1–R9）** | [tbox.ttl](../ontology/tbox.ttl)、[abox_sandbox.ttl](../ontology/abox_sandbox.ttl) |
| **2. 推理验证** | 5 个推理问题 + 预期答案 + 本体推理验证 | **5 道覆盖全规则的基准验证题（Q1–Q5）** + 完整 Proof Trace + **28 项自动化测试**（含 **11 项缺陷回归测试 D1–D11**），全部 PASS | [verification_report.md](./verification_report.md)、[verify_5_questions.py](../verification/verify_5_questions.py)、[tests/](../tests/) |
| **3. 本体可视化** | 核心类和关系图 | **双层可视化**：静态自动生成 SVG + Mermaid（含几何与穿模自动校验）+ 前端 Cytoscape.js 交互式 **TBox 5 域概念图 / ABox 3 馈线泳道拓扑图** | [ontology_visualization.md](./ontology_visualization.md)、[tbox_ontology.svg](./diagrams/tbox_ontology.svg)、[abox_topology.svg](./diagrams/abox_topology.svg)、Web 工作台 |
| **4. 设计文档（800 字）** | 本体与数据库本质区别、设计取舍、如何支持推理 | **约 830 汉字精炼设计文档**，直击语义推导 vs 查表、CIM 裁剪与补回、OWL-RL + 闭世界单一事实源、克隆图推演与神经符号闭环 | [design_doc.md](./design_doc.md) |
| **5. Demo 系统** | 本体可视化 + Agent 对话推理 | **零外部依赖单端口 Web 工作台**（FastAPI + React + Cytoscape.js + ECharts），支持 TBox/ABox 切换、ECharts 实时聚合负荷图、What-if 倒闸/故障注入、Q1–Q5 一键实跑、双模式神经符号 Agent（离线确定性解析 / 环境变量接入任意 OpenAI 兼容 LLM） | [start.bat](../start.bat) → `http://127.0.0.1:8000/`、Swagger `/docs` |

### 演示前 30 秒必记硬核数字卡片
- **本体规模**：`21` 个核心类、`16` 条继承边、`7` 组互斥公理、`23` 条对象属性（14 静态 + 9 动态）、`23` 条数据属性（15 静态 + 8 动态）、`9` 条推理规则（`R1–R9`）。
- **推理物化**：基础三元组 `679` 条 → 基线动态推理后 `2167` 条（OWL-RL 自动新增 `1375` 条；物理连接单向录 `25` 条，自动对称补全为 `50` 条双向边）。
- **微缩沙盘**：`2` 变电站、`2` 母线、`3` 馈线（X/Y/Z）、`2` 联络开关（L1 可用 / L2 被 Active 工单闭锁）、`7` 线路段、`7` 配变、`8` 组用户共 `3400` 户（含一级保电 `城东人民医院`）、`5` 台保护、`2` 张检修工单（`WO-2026-01` Planned / `WO-2026-02` Active）。
- **基线动态聚合负荷（零静态双存）**：
  - `Feeder_X`：`3600 / 3500 kW`（`102.9%`，**Overloaded**，聚合自 `Trans_A 1000 + Trans_B 1400 + Trans_C 1200`）
  - `Feeder_Y`：`1500 / 5000 kW`（`30.0%`，**Normal**，90% 安全上限 `4500 kW`，可用安全裕度 `3000 kW`）
  - `Feeder_Z`：`2900 / 3500 kW`（`82.9%`，**HeavyLoad**，90% 安全上限 `3150 kW`，可用安全裕度仅 `250 kW`）
  - `Trans_B`：`1400 / 1250 kW`（`112.0%`，**单台配变低压侧本体过载**）
- **质量指标**：`5/5` 基准推理题 PASS、`28/28` pytest 通过（含 `D1–D11` 回归测试）、`0` 外部数据库/图库服务依赖。

---

## 二、完整本体属性与推理规则速查字典（补齐评审核对细节）

> 静态可视化文档 [ontology_visualization.md](./ontology_visualization.md) 展示了 21 个核心类与拓扑图；本节补齐 **7 组互斥公理、全部 23 条对象属性、全部 23 条数据属性、以及 R1–R9 规则规格矩阵**，方便演示时随时翻查或回应评委对属性/公理完整性的核对。

### 2.1 七组互斥公理（`owl:AllDisjointClasses`）
1. 顶层五大域互斥：`GridContainer`、`Equipment`、`Customer`、`OperationalEvent`、`TransferPlan`
2. 电网容器子类互斥：`Substation`、`Feeder`
3. 一次导电与二次保护互斥：`ConductingEquipment`、`ProtectionDevice`（确保保护装置绝不会混入一次供电连通图）
4. 一次导电设备子类互斥：`Busbar`、`LineSegment`、`DistributionTransformer`、`Switch`
5. 开关运行角色互斥：`CircuitBreaker`、`SectionSwitch`、`TieSwitch`
6. 用户等级子类互斥：`OrdinaryCustomer`、`ImportantCustomer`
7. 运行事件子类互斥：`Fault`、`MaintenanceOrder`、`OutageEvent`

> **现场亮点**：如果在建模或数据导入时把某个实体误标为既是 `TieSwitch` 又是 `SectionSwitch`，或者既是 `ProtectionDevice` 又是 `ConductingEquipment`，`owlrl` 推理闭包会自动推导该实体属于 `owl:Nothing`，引擎启动校验直接抛出逻辑不一致异常（见 `backend/reasoner/engine.py::_run_owlrl`）。

### 2.2 全部 23 条对象属性清单（14 条静态 + 9 条动态）

| 层级 | 对象属性 | 中文标签 | 定义域 (Domain) → 值域 (Range) | OWL 语义特征 |
| --- | --- | --- | --- | --- |
| 静态 | `hasBusbar` / `busbarOfSubstation` | 包含母线 / 所属变电站 | `Substation` ↔ `Busbar` | `owl:inverseOf` 互逆 |
| 静态 | `hasFeeder` / `feederOfSubstation` | 包含馈线 / 所属变电站 | `Substation` ↔ `Feeder` | `owl:inverseOf` 互逆 |
| 静态 | `belongsToFeeder` / `hasEquipment` | 静态归属馈线 / 包含一次设备 | `ConductingEquipment` ↔ `Feeder` | `owl:inverseOf` 互逆（静态归属） |
| 静态 | `physicallyConnectedTo` | 物理相连 | `ConductingEquipment` → `ConductingEquipment` | **`owl:SymmetricProperty` 对称属性** |
| 静态 | `connectsFeeder` | 跨接馈线 | `TieSwitch` → `Feeder` | 启动时自动校验与相邻线路段归属一致 |
| 静态 | `protects` / `protectedBy` | 保护设备 / 受保护于 | `ProtectionDevice` ↔ `ConductingEquipment` | `owl:inverseOf` 互逆 |
| 静态 | `servesCustomer` / `servedByTransformer` | 供电用户 / 所属配变 | `DistributionTransformer` ↔ `Customer` | `owl:inverseOf` 互逆 |
| 静态 | `affectsEquipment` | 作用设备 | `OperationalEvent` → `ConductingEquipment` | 覆盖故障、工单、停电事件 |
| 静态 | `triggeredByProtection` | 关联保护动作 | `Fault` → `ProtectionDevice` | 故障与保护动作关联 |
| 动态 | `directDownstreamOf` | 直接下游于 | `ConductingEquipment` → `ConductingEquipment` | `rdfs:subPropertyOf pd:downstreamOf` |
| 动态 | `downstreamOf` / `upstreamOf` | 下游于 / 上游于（传递） | `ConductingEquipment` ↔ `ConductingEquipment` | **`owl:TransitiveProperty` + `owl:inverseOf`** |
| 动态 | `energizes` / `energizedBy` | 直接向其供电 / 直接受电于 | `ConductingEquipment` ↔ `ConductingEquipment` | `owl:inverseOf` 互逆（单跳供电树边） |
| 动态 | `currentlySuppliedBy` | 当前实际供电馈线 | `ConductingEquipment` → `Feeder` | 动态电气岛归属（转供时可异于 `belongsToFeeder`） |
| 动态 | `proposedTransferVia` | 拟经联络开关转供 | `TransferPlan` → `TieSwitch` | R5 物化转供方案实例时写入 |
| 动态 | `sourceFeeder` | 转出馈线 | `TransferPlan` → `Feeder` | R5 物化转供方案实例时写入 |
| 动态 | `targetBackupFeeder` | 目标备用馈线 | `TransferPlan` → `Feeder` | R5 物化转供方案实例时写入 |

### 2.3 全部 23 条数据属性清单（15 条静态 + 8 条动态）

| 层级 | 数据属性 | 中文标签 | 定义域 (Domain) | 数据类型 | 关键语义约束 |
| --- | --- | --- | --- | --- | --- |
| 静态 | `equipmentId` | 设备/实体编号 | 多类通用 | `xsd:string` | 规范业务 ID，供图谱与 Agent 对齐 |
| 静态 | `voltageLevelKV` | 电压等级(kV) | 多类通用 | `xsd:decimal` | 如 `10.0` |
| 静态 | `ratedCapacityKW` | 额定容量(kW) | `Feeder` / `DistributionTransformer` | `xsd:decimal` | 承载上限 |
| 静态 | `currentLoadKW` | 当前负荷(kW) | **`DistributionTransformer`（唯一）** | `xsd:decimal` | **单一事实源硬约束，启动校验禁止 Feeder 静态存储** |
| 静态 | `normalClosed` | 常态闭合 | `Switch` | `xsd:boolean` | 区分常闭分段/断路器 vs 常开联络开关 |
| 静态 | `isClosed` | 当前闭合状态 | `Switch` | `xsd:boolean` | What-if 变位直接覆盖此属性 |
| 静态 | `isPowerSource` | 是否为正常电源源点 | `Busbar` | `xsd:boolean` | R1 供电树 BFS 起点 |
| 静态 | `householdCount` | 用户户数 | `Customer` | `xsd:integer` | R2 停电户数实时聚合来源 |
| 静态 | `priorityLevel` | 保电等级 | `Customer` | `xsd:integer` | `1`=一级保电，`2`=二级，`3`=普通 |
| 静态 | `customerCategory` | 用户类别 | `Customer` | `xsd:string` | 如“一级保电-医疗机构” |
| 静态 | `orderStatus` | 工单状态 | `MaintenanceOrder` | `xsd:string` | `Planned` / `Active` / `Completed` |
| 静态 | `scheduledWindow` | 计划检修窗口 | `MaintenanceOrder` | `xsd:string` | 如 `2026-12-22 08:00-12:00` |
| 静态 | `workDescription` | 检修内容说明 | `MaintenanceOrder` | `xsd:string` | 作业描述 |
| 静态 | `faultType` | 故障类型 | `Fault` | `xsd:string` | 短路/接地等 |
| 静态 | `protectionTripped` | 保护是否动作跳闸 | `ProtectionDevice` | `xsd:boolean` | R8 自动读图并融合外部遥信 |
| 动态 | `isEnergized` | 当前带电状态 | `ConductingEquipment` | `xsd:boolean` | R1 物化，禁止写入静态 ABox |
| 动态 | `derivedLoadKW` | 动态聚合负荷(kW) | 多类通用 | `xsd:decimal` | R3 由带电下游配变实时求和 |
| 动态 | `derivedLoadRate` | 动态负载率 | 多类通用 | `xsd:decimal` | `derivedLoadKW / ratedCapacityKW` |
| 动态 | `loadStatus` | 负荷运行状态 | 多类通用 | `xsd:string` | `Normal` / `HeavyLoad` / `Overloaded` |
| 动态 | `isMaintenanceLocked` | 当前检修闭锁状态 | `ConductingEquipment` | `xsd:boolean` | 仅 `Active` 工单（或检修沙箱）置 `true` |
| 动态 | `isAffectedByOutage` | 是否受停电影响 | 多类通用 | `xsd:boolean` | R2 物化 |
| 动态 | `criticalAlertLevel` | 保电告警级别 | `ImportantCustomer` | `xsd:string` | R6 触发时写入“一级保电告警” |
| 动态 | `planFeasible` | 转供方案是否可行 | `TransferPlan` | `xsd:boolean` | R5 校核结果物化 |

### 2.4 九条推理规则（R1–R9）执行规格矩阵

| 规则 | 名称 | 核心输入 / 前提 | 推导机制（OWL-RL + 闭世界规则） | 物化输出 / 业务价值 |
| --- | --- | --- | --- | --- |
| **R1** | 通电传导与动态供电树 | `isPowerSource=true` 正常母线、开关 `isClosed`、故障/隔离阻断集 | 从有效母线沿 `physicallyConnectedTo` 做 BFS；遇到配变停止（不穿通低压侧）；检测多源汇入合环告警；写入单跳边后由 **OWL-RL 自动展开 `downstreamOf`/`upstreamOf` 传递闭包** | `isEnergized`、`directDownstreamOf`、`downstreamOf`、`upstreamOf`、`energizes`、`currentlySuppliedBy`、合环告警 |
| **R2** | 故障/分闸失电传播 | R1 不可达一次设备、`servesCustomer`、`householdCount` | 收集所有 `isEnergized=false` 的线路段、配变及关联用户，汇总停电户数，并在克隆图中物化 `pd:OutageEvent` 实例（OWL-RL 自动补全 `OperationalEvent` 父类） | `OutageEvent` 实例、`isAffectedByOutage`、失电清单与停电总户数 |
| **R3** | 动态负荷聚合与过载触发 | R1 的 `currentlySuppliedBy`、带电配变 `currentLoadKW`、`ReasoningPolicy` | 按实际带电供电馈线实时求和（单一事实源）；按假设阈值 `≥80%` 判 `HeavyLoad`、`>100%` 判 `Overloaded`；明确区分**馈线过载**与**单台配变低压侧本体过载** | `derivedLoadKW`、`derivedLoadRate`、`loadStatus`、单台配变本体过载处置提示 |
| **R4** | 备用转供路径发现 | 失电孤岛或过载馈线、`TieSwitch`、`physicallyConnectedTo` | 检索相邻联络开关及对侧带电备用馈线；自动剔除故障/检修隔离阻断段（D1 修复）并推导隔离边界开关；减载场景自动推导需前置断开的分段开关 | 候选转供集合（待转区段、配变、负荷、户数、前置分闸开关） |
| **R5** | 负荷转供可行性判定 | R4 候选方案、锁闭集合、备用馈线容量、开关态 | 依次校核 **4 项硬约束**：(0) 严禁向故障/检修隔离段反送电；(1) 联络开关无故障/未隔离且未被 `Active` 工单闭锁且备用侧带电；(2) 转供后负荷 `≤ 额定容量 × 90%`（预留 10% N-1 工程裕度假设）；(3) 开环前置校验——在克隆图上真实推演，防双电源合环且**不得导致非目标下游区段新增停电**（D3/D6 修复） | 物化 `pd:TransferPlan`（`planFeasible`），输出全部拒因或预警提示 |
| **R6** | 重要用户保电升级告警 | R2 受影响用户、`ImportantCustomer` / `priorityLevel=1` | 命中一级保电用户（如 `Cust_Hospital_East` 城东人民医院）立即升级告警 | `criticalAlertLevel` + 应急发电车/优先转供联动告警 |
| **R7** | 检修工单态区分与影响预评估 | `MaintenanceOrder`、`orderStatus`、`affectsEquipment` | 仅 `Active` 工单对当前态施加 `isMaintenanceLocked=true`（强行操作报闭锁违规，D2 修复）；`Planned` 工单当前不闭锁，仅在预评估沙箱中模拟拉开两侧边界开关并联合 R2/R4/R5/R6 评估预转供缩停电收益 | `isMaintenanceLocked`、`lock_violations`、预转供前后停电户数对比 |
| **R8** | 多点失电反向故障溯源 | 失电配变集合、同馈线正常配变、图内 `protectionTripped` 及外部遥信 | 基于 OWL-RL 物化的 `upstreamOf` 求失电配变公共上游交集，减去正常配变上游路径，按深度排序输出最小嫌疑集；融合保护动作信号收敛根因 | 最小嫌疑故障集（如 `['S1', 'Line_X2']`）与保护收敛根因（`['S1']`） |
| **R9** | What-if 转供后全网校核 | 目标开关变位序列 / 故障注入 | 在预缓存静态闭包的**独立内存克隆图**上施加变位并重跑 R1–R3（绝不污染原图），验证复电情况、OWL-RL 供电方向反转、合环与闭锁违规、最新负荷分布 | 全网校核报告、反向供电边标记（`is_reversed=true`） |

---

## 三、完整演示讲解稿（15–20 分钟分幕逐字结构）

> **演示总主线（一句话锚定听众心智）**：  
> 「我们不是做了一个查表数据库，也不是做了一个靠大模型瞎猜电力数字的聊天机器人；我们做了一套**标准 OWL 2 本体 + OWL-RL 语义闭包 + 确定性规则引擎 + 神经符号 Agent**的配电网可解释推理系统——**大模型只负责翻译人话，所有拓扑、负荷、闭锁、合环结论 100% 由本体引擎实算并可逐条追溯**。」

### 第一幕：背景与痛点——为什么必须用“本体”而不是“关系数据库”？（2 分钟）

- **讲解要点**：
  1. 电力调度场景的真实诉求不是查一条静态记录（“配变 B 挂在馈线 X 下”），而是回答**多跳因果与约束决策问题**：“`S1` 断开后哪些用户停电？有没有医院？合上 `L1` 还是 `L2` 转供？会不会把备用馈线拉爆？会不会非同步合环？”
  2. 如果用传统关系数据库：
     - 外键把 `Trans_B -> Feeder_X` 写死了，一旦倒闸转供，上下游方向反转、馈线归属变化、多跳停电波及全部要靠应用层写死递归 SQL 和一堆 `if/else`；
     - 而且极容易出现“脏数据”——配变负荷变了，馈线表里的静态负荷字段忘改，账对不上。
  3. **本项目的本体解法（给两个最直观的例子）**：
     - **对称公理**：我们在 `abox_sandbox.ttl` 里只录了 **25 条单向** `physicallyConnectedTo` 物理连接，因为 TBox 声明了它是 `owl:SymmetricProperty`，OWL-RL 推理机自动补全出 **50 条双向有向边**。
     - **传递与互逆公理**：`downstreamOf` 声明为 `owl:TransitiveProperty` 且与 `upstreamOf` 互逆。当开关变位、潮流反转时，推理引擎只在单跳写入 `directDownstreamOf`，OWL-RL 自动重写全网多跳上下游关系，基础 **679 条三元组** 实时扩展为 **2167 条语义物化三元组**。

### 第二幕：任务 1 & 任务 3——配电网本体模型设计与可视化（4 分钟）

> **同步动作**：打开 Web 工作台 `http://127.0.0.1:8000/`，点击顶部切换到 **「本体模型 (TBox)」** 视图；必要时也可切换展示静态矢量图 `docs/diagrams/tbox_ontology.svg`。

- **讲解要点**：
  1. **五大域、21 个核心类（超额满足 ≥15 类要求）**：
     - 在画布中依次点一下底部 5 个领域快捷按钮：**电网容器（3 类）**、**电力设备（10 类）**、**电力用户（3 类）**、**运行事件（4 类）**、**转供方案（1 类）**。
     - 重点解释 **IEC 61970 / 61968 CIM 的继承与裁剪**：
       - **保留了 CIM 的三大核心骨架**：容器（`GridContainer`）与设备（`Equipment`）分离；一次导电（`ConductingEquipment`）与二次保护（`ProtectionDevice`）分离；开关按配网调度角色细分为 `CircuitBreaker` / `SectionSwitch` / `TieSwitch` 且声明互斥（`AllDisjointClasses`）。
       - **刻意裁剪了 `Terminal` 和 `ConnectivityNode`**（主动抛给评委展示思考深度）：10kV 配网如果全照搬 CIM 端子模型，每多一跳就要多经 2 个中间节点，图谱跳数翻倍。我们改为一次导电设备直连，并用**三个推理期机制把丢失的语义完整补回**：① 从带电母线动态建供电树补回方向性；② `LineSegment` 按相邻开关间最小可隔离区段建模补回分段语义；③ 限定 `DistributionTransformer` 为 10kV 末端叶节点不反向穿通。
  2. **静态事实与动态推导双层解耦（单一事实源）**：
     - 点击画布上的关系边（如“下游于 / 供电”蓝线 vs 灰线）：灰线是电网固有静态拓扑，蓝线是运行期实时推导的动态关系，绝不在静态 ABox 里硬编码。
     - **负荷单一事实源**：`currentLoadKW` 的定义域严格锁死在 `DistributionTransformer`（7 台配变）上；3 条馈线**绝不静态存负荷**（启动时引擎会硬校验，若谁在 ABox 里给 Feeder 写负荷直接报错退出），全部在运行期按实际带电归属实时求和。
  3. **9 条推理规则（R1–R9）**：
     - 切换到左下角/右下角详情台的 **「推理规则 (9)」** 标签页，快速扫一遍：R1 通电传导、R2 失电传播、R3 负荷聚合与过载、R4 备用路径发现、R5 四重硬约束转供判定、R6 一级保电告警、R7 检修工单态区分与预评估、R8 反向故障溯源、R9 What-if 克隆沙箱校核。

### 第三幕：任务 2 & 任务 5——沙盘基线、5 道推理验证与 Agent 现场 Demo（8 分钟）

> **同步动作**：切回 **「沙盘拓扑 (ABox)」** 视图，按照下面第四节的 **5 步实操剧本** 逐一演示，边点边讲！

### 第四幕：任务 4 & 工程质量——设计取舍、神经符号防幻觉与落地演进（3 分钟）

- **讲解要点**：
  1. **为什么是 OWL-RL + 闭世界确定性规则混合架构**？
     - OWL 基于开放世界假设（OWA），擅长类层次、互斥、对称、传递闭包，但天生不适合做“所有配变负荷求和”“是否存在未闭锁路径”这类闭世界聚合与否定校验；混合架构各司其职，且所有业务阈值（80% 重载、100% 过载、90% 转供安全上限预留 10% N-1 裕度）全部抽离为可配置 `ReasoningPolicy`，绝不伪装成物理常数。
  2. **神经符号 Agent 为什么 100% 零幻觉、安全可控**？
     - 展示一次自然语言查询的「结构化查询计划 JSON」折叠区：模型只输出受 JSON Schema 约束的 `AgentQueryPlan`，随后服务端 `_validate_plan` 对每个实体 ID 和 OWL 类型做硬校验，**所有数值、停电户数、可行性判定 100% 由本体推理引擎实算**。
     - 双模式零门槛：不配 API Key 用本地确定性解析器，离线也能稳定运行；配置服务端环境变量即可无缝接入 DeepSeek / 通义千问 / OpenAI / Ollama，且禁用请求体传外部 URL，从根源防 SSRF。
  3. **工程化验证深度**：
     - 不只跑通了 5 道演示题，还通过独立审计沉淀了 **28 项自动化测试**，其中包含 **11 项缺陷回归测试（D1–D11）**——比如向故障段防反送电（D1）、What-if 强合闭锁开关违规检测（D2）、中段减载防止把末段 700 户甩停电（D3）、联络开关自身故障拦截（D10）等。
  4. **坦诚说明已知边界与下一步演进**：
     - 当前聚焦 10kV 开关区段级连通与有功容量平衡，不做交流潮流/电压降/三相不平衡；整条馈线出线失电且单联络裕度不足时暂不做切分段部分转供寻优；下一步可结合供电岛增量图推理、EMS/PMS 实时同步与交流潮流校核平滑演进到生产级。

---

## 四、Web 工作台现场 Demo 分步实操剧本（精确到按钮与台词）

### 4.0 会前 5 分钟环境检查清单
1. **启动服务**：双击根目录 [start.bat](../start.bat)（或在终端运行 `.\.venv\Scripts\python.exe run_server.py`），确认终端标题为「配电网推理服务 8000」，浏览器自动打开 `http://127.0.0.1:8000/`。
2. **确认屏幕分辨率**：窗口保持在 `1280px–1680px` 宽（桌面端工程工作台最佳视角，左右 8:4 分栏，底部 ECharts 负荷图 + 节点详情台等高无挤压）。
3. **确认健康态**：观察顶栏状态徽标应显示 `21 类`、`679 → 2167 三元组`、阈值 `80% / 100% / 90%`，以及当前解析模式（离线显示本地解析，若需演示 LLM 翻译则提前设置 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` 后再启动）。
4. **打开备用标签页**（可选）：
   - `http://127.0.0.1:8000/docs`（FastAPI Swagger 接口文档，如评委问 API 契约直接切过去看）
   - 终端窗口备用（如评委要看自动化测试或命令行复现，随时可跑 `.\.venv\Scripts\python.exe verification\verify_5_questions.py`）

### 4.1 剧本步骤 A：TBox 本体可视化（约 1.5 分钟）
1. **操作**：点击顶栏 **「本体模型 (TBox)」**。
2. **看点**：21 个类按 5 大业务域分组排列；工具栏可切 **中文/中英术语** 与 **关系过滤**（全部 / 仅继承 / 仅动态推理）。
3. **点击动作**：
   - 点击节点 **`一次导电设备 (ConductingEquipment)`** → 下方详情台立即展示其定义、继承层级、关联关系、CIM 映射；
   - 点击详情台中的 **`推理规则 (9)`** 标签 → 展示 R1–R9 声明。
4. **讲词**：「大家看到的不是一张写死的静态图片，而是后端实时解析 `tbox.ttl` 动态渲染的交互式本体图谱。」

### 4.2 剧本步骤 B：ABox 沙盘基线与动态聚合负荷（约 1 分钟）
1. **操作**：点击顶栏切回 **「沙盘拓扑 (ABox)」**。
2. **看点**：
   - 画布清晰呈现 2 座 110kV 变电站、3 条 10kV 馈线泳道、2 个跨馈线联络开关（`L1` 灰色常态断开可用、`L2` 带紫色锁标提示被 `WO-2026-02` Active 闭锁）、8 组用户（含红色 VIP 标记的 `城东人民医院`）、5 台保护、2 张工单。
   - **指着左下角 ECharts 柱状图讲**：「注意 `Feeder_X` 是 **3600/3500 kW（102.9% 红色过载）**，`Feeder_Z` 是 **82.9% 琥珀色重载**，`Feeder_Y` 仅 **30.0% 绿色裕度充足**。这 3 个数字在静态本体文件里一个字都没存，全是刚才由 7 台带电配变实时求和推导出来的。」
   - 点击画布中 **`Trans_B`** → 右下角详情台直接提示 **112.0% 单台配变低压侧本体过载**（为下面 Q2 埋伏笔）。

### 4.3 剧本步骤 C：Q1–Q5 基准推理题逐题实演（约 3.5 分钟）
依次点击右侧 Agent 面板顶部的 **Q1 → Q2 → Q3 → Q4 → Q5**（每题展示约 30–45 秒）：

- **点击 `Q1`（故障传播与一级保电告警）**：
  - **画面变化**：`S1` 断开，下游 `Line_X2 / Line_X3 / Trans_B / Trans_C` 变灰失电，顶部弹出红色 **「重要用户保电告警（R6）：城东人民医院」**；右侧展示 `1200 户停电`、`L1 -> Feeder_Y 可行 (82.0% ≤ 90%)`、`L2 -> Feeder_Z 不可行（闭锁 + 157.1% 越限）`。
  - **互动亮点**：点击 Proof Trace 规则链里的实体芯片（如 `Cust_Hospital_East` 或 `L1`），画布自动脉冲聚焦高亮！
- **点击 `Q2`（过载识别与 10kV 减载转供择优）**：
  - **画面变化**：自动识别过载馈线 `Feeder_X (102.9%)` 与过载配变 `Trans_B (112.0%)`，**重点念出差异**：「引擎不会傻傻地说靠 10kV 倒闸解决 `Trans_B` 过载，它明确指出单台配变低压侧本体过载无法靠主干联络缓解，需低压转供或增容；针对 `Feeder_X` 过载，给出**先断 S2、再合 L1** 的开环顺序操作，画布与 ECharts 同步变成 `Feeder_X=68.6% Normal`、`Feeder_Y=54.0% Normal`、`0 户停电`。」
- **点击 `Q3`（三重约束同时拒否的反例）**：
  - **画面变化**：问「能否直接合 `L2` 把 `Line_X2` 转到 `Feeder_Z`」，引擎直接判 **Infeasible** 并**一次性列出全部 3 项硬约束拒因**：① `L2` 被 `WO-2026-02` Active 闭锁；② `Feeder_Z` 将飙到 `4300/3500 kW = 122.9%` 严重越限；③ 两侧均带电未先开环直接合闸构成双电源非同步合环。
  - **讲词**：「这证明我们的规则不是只做正向推荐，更能像安全防线一样精准拦截危险操作。」
- **点击 `Q4`（计划检修工单预评估与预转供优化）**：
  - **画面变化**：针对 `WO-2026-01`（`Planned`，计划修 `Line_X2`），首先确认当前实时态 **未闭锁**；随后在检修窗口沙箱里自动拉开边界开关 `S1` 和 `S2` 隔离 `Line_X2`，拦截试图经 `L2` 向隔离段反送电的危险路径，并推荐经 `L1` 预转下游非检修段 `Line_X3`（`Trans_C` 700 户），**停电户数从 1200 户直接降到 500 户（减少 700 户）**，同时保留医院一级保电告警提示提前派发电车。
- **点击 `Q5`（多点失电反向溯源 + 潮流方向反转）**：
  - **画面变化**：输入“配变 B 和 C 同时失电、配变 A 正常”，引擎利用 OWL-RL 物化的 `upstreamOf` 传递闭包求交剔除正常路径，给出最小嫌疑集 **`[S1, Line_X2]`**（并严谨解释无保护信号时两者拓扑等价，不武断瞎猜；有 `Prot_S1` 动作才收敛到 `S1`）；接着模拟断 `S1` 合 `L1`，**指着画布上 `Line_X3 -> S2 -> Line_X2` 的反向转供供电箭头说**：「大家看供电箭头方向已经完全反转，`Feeder_Y` 从右侧倒送电进来，1200 户全部复电，OWL-RL 的 `downstreamOf` 传递闭包也自动翻转！」
- **（可选）点击「全部运行」**：2–3 秒弹出 Q1–Q5 汇总核对面板，全部绿色通过。

### 4.4 剧本步骤 D：自然语言 Agent 自由提问 + 防幻觉安全测试（约 1.5 分钟）
1. **点击顶栏「恢复基线」**，清空干扰态。
2. **正向提问**（在右侧底部输入框输入，或直接点快捷示例）：
   - 输入：`S2 断开后哪些用户停电？`
   - 展开回答卡片底部的 **「结构化查询计划」**（展示 `intent: simulate_switch_outage`, `switches_to_open: ["S2"]`）与 **「推理规则链」**，说明大模型/解析器只做翻译、不做算术。
3. **反向防幻觉测试（强烈推荐演这一招，极拉好感！）**：
   - 输入不存在的设备：`S9 断开后哪些配变失电？`
   - **画面效果**：立即返回红色错误卡片 **`HTTP 404`——实体 `S9` 不在当前配电网本体中**！
   - **讲词**：「很多纯大模型 Demo 你问一个不存在的开关 S9，它都能给你编出影响 800 户的答案。我们这里做了服务端实体目录硬拦截，绝不静默替换成默认 S1，也绝不编造一句假话。」
   - （可选加演）输入无关闲聊：`今天天气怎么样？` → 返回 `unrecognized` 友好引导，绝不胡乱倾倒电网数据。

### 4.5 剧本步骤 E：人工 What-if 交互式倒闸与违规拦截（约 1 分钟）
1. **操作**：点击顶栏 **「恢复基线」** → 在画布上点击紫色带锁的联络开关 **`L2`** → 在右下角节点详情台底部直接拨动 **「开关合闸」** 开关，强行尝试闭合 `L2`！
2. **震撼画面**：顶部**瞬间同时弹出两条实时告警条**——
   - 紫色 **「Active 检修闭锁违规（R7）」**：`L2` 被 `WO-2026-02` 闭锁禁止合闸；
   - 琥珀色 **「合环并列风险告警（R1/R5）」**：`Line_X2` 同时受 `Feeder_X` 与 `Feeder_Z` 双电源供电！
3. **收尾操作**：点击顶栏 **「恢复基线」**，画布瞬间恢复初始干净态，顺带点出「所有 What-if 都在内存克隆图上推演，原本体图一比特都没有被污染」。

---

## 五、深度追问防御手册（26 个高频/尖锐问题全景应答）

> 按五大提问视角整理。每个回答都按 **「一句话定调 + 技术实证（对应代码/本体）+ 坦诚边界与演进」** 结构组织，确保现场听起来专业、克制、无懈可击。

---

### 维度一：本体建模与语义网专家追问

#### Q1.1 本体和关系数据库、以及 Neo4j 这类属性图数据库（Property Graph）到底有什么本质区别？
- **一句话定调**：关系库管“表记录”，属性图库管“快速图遍历”，而 OWL 本体把**领域概念公理（类继承、互斥、属性对称/传递/互逆）直接内建在数据模型层**，具备标准逻辑语义与自动推理能力。
- **技术实证**：
  - 关系数据库里 `Trans_B` 挂在 `Feeder_X` 是静态外键，多跳停电和潮流反转全靠业务层硬编码；
  - 属性图库（如 Neo4j）虽然遍历快，但原生没有 `owl:SymmetricProperty`、`owl:TransitiveProperty`、`owl:AllDisjointClasses` 等一阶逻辑公理——比如你给一个节点同时打上 `TieSwitch` 和 `SectionSwitch` 标签，Neo4j 不会报错，而我们的 OWL-RL 引擎会直接推导出 `owl:Nothing` 逻辑矛盾；
  - 同时我们的 `tbox.ttl` 是 W3C 标准 Turtle 格式，可跨团队、跨系统（如 Protégé、GraphDB、Stardog）无缝互操作，并直接映射国际标准 IEC CIM。
- **演进说明**：在超大规模生产环境中，常见架构正是 **“OWL TBox 做语义标准与一致性约束 + 图数据库/内存图索引做高并发查询”** 的互补组合，而非非此即彼。

#### Q1.2 为什么选 OWL 2 RL（`owlrl`），而不用 OWL 2 DL 推理机（Pellet / HermiT / Fact++）？
- **一句话定调**：OWL 2 RL 是 W3C 专门为**多项式时间复杂度、规则化前向物化（Forward Chaining）**设计的子语言，既足够覆盖配网所需的全部核心公理，又能在纯 Python 进程内零 JVM 依赖运行。
- **技术实证**：
  - 本项目核心依赖的语义公理——类层次继承（`rdfs:subClassOf`）、同级互斥（`owl:AllDisjointClasses`）、对称属性（`physicallyConnectedTo`）、传递属性（`downstreamOf`/`upstreamOf`）、互逆属性（`energizes`/`energizedBy` 等 7 对）以及子属性提升（`directDownstreamOf ⊑ downstreamOf`）——**100% 属于 OWL 2 RL 完备覆盖的子集**。
  - HermiT/Pellet 依赖 JVM，且完整 Tableau 算法在最坏情况下复杂度是指数级（N2EXPTIME），面向调度实时交互延迟不可控；OWL-RL 则更贴合工程可预期性。

#### Q1.3 为什么采用“OWL-RL + Python 确定性规则引擎”混合架构，而不把 R1–R9 全部写成 SWRL 或 SHACL 规则？
- **一句话定调**：这是为了解决**开放世界假设（OWA）与配网闭世界计算（CWA）的本质张力**，同时兼顾规则可调试性与可解释 Proof Trace 输出。
- **技术实证**：
  - OWL 和标准 SWRL 运行在**开放世界假设**下：你无法安全地表达“把馈线 X 当前带电的所有配变负荷求和”（因为 OWA 认为可能还有未知的配变没录进库），也无法做非单调的否定判断（“不存在任何一条可达电源路径 ⇒ 失电”）。
  - 因此我们做了清晰的分层分工：**OWL-RL 负责单调的语义闭包与一致性检查**（对称边、传递上下游、类属物化、互斥矛盾检测），**Python 确定性规则层负责闭世界图搜索、数值聚合、多约束校核与 What-if 克隆推演**，并把推导结果（`OutageEvent`、`TransferPlan`、`derivedLoadKW`、`isEnergized`）回写物化到 RDF 图中，形成语义闭环。
  - 如果后续企业引入 SHACL，非常适合作为**静态数据入库质量门禁**（替代/补充当前 `_validate_ontology_invariants` 里的 Python 校验）。

#### Q1.4 你们参考了 IEC 61970/61968 CIM，但裁掉了 `Terminal` 和 `ConnectivityNode`，这会丢掉什么电力语义？怎么补回？什么场景下必须加回来？
- **一句话定调**：裁掉 `Terminal/ConnectivityNode` 是有意识的“图跳数换取简洁度”的工程裁剪，我们在推理期用 3 条明确约束补回了 10kV 辐射状配网的核心语义，也清楚知道何时需要恢复端子层。
- **丢失了什么 & 怎么补回**：
  1. 丢了端口方向性 → 由 R1 从带电母线 BFS 动态建供电树补回；
  2. 丢了多端汇流节点与分段边界 → 约定 `LineSegment` 严格按相邻开关间最小可隔离区段拆分建模；
  3. 丢了高低压绕组端口区分 → 限定 `DistributionTransformer` 为 10kV 遍历叶节点，不向 0.4kV 侧穿通。
- **何时必须加回来**：当业务扩展到 **T 接多分支公用连接点、站内 3/2 接线/双母分段复杂母线拓扑、或需要区分三绕组主变高/中/低压三侧端口与分相接线** 时，就应该按 CIM 标准恢复 `Terminal` 和 `ConnectivityNode` 类（得益于 OWL 继承体系，可在不破坏上层规则契约的情况下增量演进）。

#### Q1.5 你们说“单一事实源”，如果以后实时 SCADA 推送了馈线出口电流/总功率表计值，和下面配变聚合值不一致怎么办？
- **一句话定调**：在当前本体沙盘中，单一事实源避免的是“人工静态双存导致的倒闸账目不一致”；接入真实 SCADA 后，应把**实测表计值**和**拓扑聚合推导值**建模为两个独立属性（例如 `measuredLoadKW` vs `derivedLoadKW`）。
- **延伸亮点**：两者的差值恰好还能衍生出新的工程价值——**线损估算**或**量测不良数据辨识/拓扑校核告警**（如果 `measuredLoadKW` 和 `derivedLoadKW` 偏差超过阈值，反向提示可能存在开关遥信错误或未纳管台区）。

#### Q1.6 如果 `tbox.ttl` 以后要扩充新设备类（比如分布式光伏、储能、环网柜、电缆分支箱），推理引擎需要重写吗？
- **一句话定调**：本体扩展和代码是解耦的；我们的启动校验与回归测试专门验证了 **TBox 扩展性（见 `test_reg_d7` 和 `test_reg_d11`）**。
- **技术实证**：
  - 启动校验仅强制 `核心类 ≥ 15`（不写死等于 21）；在 `test_reg_d7` 中新增 `DistributedGenerator` 子类、`test_reg_d11` 中新增第 6 个顶层类 `WeatherAlert` 与第 8 台配变 `Trans_H`，引擎与静态可视化脚本均零改动通过。
  - 对于普通无源一次设备（如电缆分支箱作为 `ConductingEquipment` 子类），R1–R3 会自动支持；只有像分布式光伏（具备反向送电电源属性）这种引入新物理语义的类，才需要在 R1 中扩展多源/逆向潮流规则。

---

### 维度二：电力配网业务专家追问

#### Q2.1 为什么 Q2 里 `Trans_B` 负载率高达 112% 过载，系统却说不能通过 10kV 联络开关转供解决？
- **一句话定调**：这是配网运行的基本物理事实——**10kV 联络开关只能改变给 `Trans_B` 供电的“上游 10kV 馈线”，无法减少 `Trans_B` 自己低压侧（0.4kV）所带的 1400 kW 用户负荷**。
- **技术实证**：无论把 `Line_X2` 倒到 `Feeder_Y` 还是 `Feeder_Z`，`Trans_B` 依然挂着城东人民医院 + 兴盛社区 500 户共 1400 kW 负荷，相对其 1250 kW 额定容量仍是 112% 过载。很多通用 AI 极容易犯“把配变过载当馈线过载去合 10kV 联络开关”的低级错误，我们的 R3 专门把**馈线过载**与**单台配变本体过载**区分开，并明确给出 `relief_note`（低压台区联络转供、切除部分非重要负荷或配变增容）。

#### Q2.2 为什么转供安全上限设成 90%？实际电网里不同供电区域、不同季节的容载比和转供限额都不一样吧？
- **一句话定调**：90% 并不是写死的物理常数，而是我们显式声明的**工程策略假设（预留 10% N-1 波动安全裕度）**，已封装为可配置对象 `ReasoningPolicy`。
- **技术实证**：在 `backend/reasoner/models.py` 和 `/api/health` 接口中，三个阈值（`heavy_load_threshold=0.80`、`overload_threshold=1.00`、`transfer_safety_limit=0.90`）均可按地区调度规程、季节或线路载流量（如架空线 vs 电缆热稳定限额）独立覆写，并在每条 Proof Trace 里透明标明所用阈值依据。

#### Q2.3 你们目前只做了有功功率（kW）平衡，实际 10kV 配网转供还要校核电压降（末端低电压）、热稳定电流、三相不平衡和短路电流，怎么看这个局限？
- **一句话定调**：完全认同——当前系统定位是**知识推理与拓扑/容量初筛层**，解决的是“逻辑连通、检修闭锁、防误合环、容量初核与保电优先级”，不能替代机电暂态/交流潮流仿真计算。
- **工程演进路径**：在生产级调度辅助决策中，标准做法是 **“本体推理初筛（毫秒级过滤掉 90% 违背闭锁/合环/容量约束的非法方案）→ 外部潮流引擎精校（如 `pandapower` / OpenDSS 算节点电压偏移、线路热稳定电流与网损）→ 最终下发操作票”**。本体引擎和潮流计算是上下游串联关系，而非互相替代。

#### Q2.4 如果 `Feeder_X` 的出线断路器 `CB_X` 跳闸（整条馈线 3600 kW 全失电），而 `Feeder_Y` 90% 安全余量只有 3000 kW，装不下全部 3600 kW，系统会怎么处理？
- **一句话定调**：坦诚讲，这是我们在 `design_doc.md` 和 `engine.py` 头部明确写出的**已知范围边界**——当前 R4/R5 会因 `1500 + 3600 = 5100 > 4500 kW` 诚实判为不可行，不会盲目合闸导致 `Feeder_Y` 过载，也不会自动做“断开 `S1` 甩掉 `Line_X1` 仅转供 `Line_X2+Line_X3`（2600 kW）”的组合寻优。
- **扩展方案**：如果要支持**部分转供与最优负荷恢复（Service Restoration）**，可以在 R4 中引入**带优先级的分段切负荷搜索**（优先保留含 `ImportantCustomer` 的区段，枚举下游分段开关组合，把满足 `≤90%` 安全上限且恢复权重最大的子集作为候选方案，或接入 MILP/启发式优化求解器）。

#### Q2.5 为什么 Q2 减载时不能走 `L2` 把中段 `Line_X2` 切给 `Feeder_Z`？（就算假设 `L2` 没闭锁且 `Feeder_Z` 容量够大！）
- **一句话定调**：这是一个非常隐蔽的配网拓扑陷阱——**如果切出中段 `Line_X2`，必须断开两侧分段开关 `S1` 和 `S2`，结果会导致下游末段 `Line_X3`（`Trans_C`，700 户）失去电源新增停电！**
- **技术实证**：我们的回归测试 **`test_reg_d3_mid_feeder_relief_rejects_new_downstream_outage`** 专门构造了“扩容 `Feeder_Z` 至 5000 kW 且解锁 `L2`”的反事实实验，R5 在克隆图上真实推演“断 `S1+S2` + 合 `L2`”，精准检出 `Line_X3` 新增 700 户停电并拦截该方案！这就是为什么 R5 的防合环与防扩大停电校验不是靠静态写死判断，而是靠**克隆图真推演**。

#### Q2.6 Q5 反向故障溯源为什么在没有保护信号时返回 `[S1, Line_X2]` 两个设备，而不是直接猜 `S1`？如果同时发生两处故障或保护拒动/误动怎么办？
- **一句话定调**：因为纯拓扑观测下，**`S1` 自身跳闸/偷跳** 与 **`Line_X2` 首端短路故障导致 `S1` 保护动作隔离**，在 `Trans_A 正常、Trans_B/C 失电` 这组观测上完全等价，返回最小等价嫌疑集才是严谨的工程做法，叠加 `Prot_S1` 遥信后才收敛到 `[S1]`。
- **复杂故障扩展**：当前 R8 基于单故障/正常保护假设做集合求交；遇到**多重同时故障、保护拒动（越级跳闸至 `CB_X`）或遥信畸变**时，可在现有 `upstreamOf` 拓扑骨架之上升级为**最小诊断集（Hitting Set）或贝叶斯/证据理论概率推理**，结合 FTU 故障指示器过流标志与保护动作时序做联合定位。

#### Q2.7 真实配网允许短时“合环转电”（不停电倒闸），你们 R5 把所有双电源合环都一刀切禁止了，怎么解释？
- **一句话定调**：在 10kV 城市配网中，**非同步跨变电站合环**（例如本沙盘中 `Sub_East` 城东变与 `Sub_West` 城西变跨站联络）存在功角差、电压幅值差和环流冲击风险，未经潮流与相角校核严禁盲目合环；因此规则默认采用最安全的“先断后合（开环转供）”策略。
- **扩展方式**：若未来要支持**同站同母线或经同期校核允许的短时合环倒闸**，只需在 `ReasoningPolicy` 与 `Substation/Busbar` 上补充同源判定（同一 `Busbar` 或满足同期相角/压差阈值），将 R5 的合环判定细分为“硬禁止（跨站不同期）”与“需同期/环流校核（同站允许短时合环）”。

#### Q2.8 如果以后配网接入了高比例分布式光伏（DG）或储能，现有供电树模型会遇到什么挑战？
- **一句话定调**：现有 R1 假设电源只在变电站母线（`Busbar.isPowerSource=true`）、潮流单向从主网流向台区；接入高比例 DG 后会出现**多源双向潮流与计划/非计划孤岛**。
- **演进思路**：在本体层新增 `DistributedGenerator` / `EnergyStorage` 子类及 `isGridForming`（构网型/跟网型）、`outputKW` 属性；对于常规跟网型光伏（防孤岛保护要求主网失电必须脱网），净负荷可作为配变侧负负荷参与 R3 聚合；对于构网型微网/储能应急保电，则可将 `isGridForming=true` 节点纳入 R1 多电源源点集合，并增加孤岛功率平衡校核。

---

### 维度三：AI / LLM / Agent 架构师追问

#### Q3.1 你们的 Agent 和市面上常见的“RAG 知识库问答”或“Text-to-SQL”有什么本质区别？
- **一句话定调**：RAG 擅长查非结构化文档段落，Text-to-SQL 擅长查静态关系表，而我们的**神经符号本体 Agent**解决的是**动态图拓扑推演、多步逻辑约束校核与 What-if 反事实仿真**。
- **直观对比**：
  - 给 RAG 塞 100 篇配网台账文档，问“`S1` 断开后如果 `L2` 正在检修该怎么转供、转完负载率多少”，RAG 只能拼凑文本、极易胡算；
  - 给 Text-to-SQL 问“先断 `S2` 合 `L1` 会不会导致合环或新增停电”，单条 SQL 根本无法做克隆图仿真和传递闭包翻转；
  - 我们的 Agent 把 LLM 严格限定在**语义翻译层**（把任意自然语言表达映射为强类型 `AgentQueryPlan`），核心推理交给确定性本体引擎，**既保留了自然语言交互的易用性，又保证了工业调度要求的 100% 确定性与可解释性**。

#### Q3.2 你们怎么保证大模型（LLM）绝对不会产生“幻觉”（编造停电户数、瞎编设备 ID、胡说转供可行）？
- **一句话定调**：我们用**“四道硬防线”**把 LLM 关在安全笼子里，让它根本没有机会决定任何业务数值或调度结论。
- **代码实证（`backend/agent/translator.py` & `executor.py`）**：
  1. **职责隔离**：LLM 只被允许输出符合 `AgentQueryPlan` JSON Schema 的查询计划（`temperature=0` + `response_format=json_object`），严禁输出最终答案；
  2. **实体与类型硬校验（`_validate_plan`）**：无论计划来自 LLM 还是本地解析器，执行前统一校验：实体 ID 必须真实存在于本体（否则 `KeyError → HTTP 404`，绝不静默降级为默认 `S1`）；实体 OWL 类型必须匹配槽位（比如把 `Line_X1` 填进开关槽位直接 `ValueError → HTTP 400`）；
  3. **结论 100% 引擎实算**：停电范围、户数、负载率、可行性、拒因全部由 `GridOntologyReasoner` 实算并格式化输出；
  4. **全程可追溯 Proof Trace**：每条回答都附带 `parsed_query` JSON 和逐步命中的规则链，人眼 3 秒就能复核是不是翻译错了还是推理错了。

#### Q3.3 如果接入外部大模型，遇到 LLM 返回非法 JSON、超时、或者把用户问题翻译歪了怎么办？
- **一句话定调**：异常自动降级，边界明确报错，绝不默默吐出似是而非的答案。
- **技术实证**：
  - 网络超时（15s）、鉴权失败、返回非 JSON 或 Pydantic 校验失败时，`DualModeTranslator.translate` 会捕获异常并**无缝降级到本地确定性解析器**，同时在 `translator_note` 中透明告知用户“已降级”；
  - 安全性上，LLM 的 `base_url` / `api_key` / `model` **只允许从服务端环境变量读取**，拒绝从 HTTP 请求体透传任意 URL，彻底杜绝 SSRF 攻击（见回归测试 `test_api_chat_llm_env_only_no_ssrf_and_strict_entity_validation`）。

#### Q3.4 现在支持多轮上下文追问吗（比如先问“S1 断开影响哪些用户”，紧接着问“那如果再合上 L1 呢”）？
- **一句话定调**：当前 API 设计为**无状态单轮确定性查询**（便于幂等测试、并发安全与状态不漂移），但架构上已预留清晰的多轮扩展点。
- **扩展方式**：只需在前端/会话层维护一个轻量的 `session_state`（记录上一轮的 `switch_overrides`、`faulted_equipment` 与最近提及的实体列表），作为上下文注入 `DualModeTranslator` 的指代消解提示词，并将上一轮推演态作为基准叠加到下一轮 `AgentQueryPlan` 中即可；后端引擎本身无状态克隆的特性天生支持任意多会话并发推演。

#### Q3.5 你们本地确定性解析器靠正则和关键词，面对用户特别口语化、错别字或复杂复合句怎么办？
- **一句话定调**：本地解析器的定位是**离线零依赖兜底 + 基准演示保障**，复杂口语化、多意图复合句和长尾表达正是 **LLM 翻译模式** 的主场。
- **设计智慧**：双模式架构让系统拥有最佳的性价比与鲁棒性——内网断网/低延迟场景用本地解析器稳稳跑通核心指令；有大模型算力时打开 `LLM_API_KEY` 即可获得极强的自然语言泛化能力，而底层的本体推理内核和校验防线一行代码都不用改。

---

### 维度四：系统性能与工程落地追问

#### Q4.1 现在 679 → 2167 三元组跑一次推理要多久？如果扩展到真实地市级配网（比如 1000 条馈线、10 万台配变），`rdflib + owlrl` 内存克隆会卡死吧？
- **一句话定调**：实测当前沙盘单次完整推演在百毫秒级（启动预缓存静态闭包后更快），但**我们非常清醒地知道：`rdflib + owlrl` 全图克隆只适合单馈线片区或原型验证，绝不能直接拿全网 10 万台配变做全图闭包**！
- **生产级性能演进方案（三个层次）**：
  1. **拓扑分区（按变电站/联络片区切片）**：10kV 配网天然呈“分片辐射状 + 有限手拉手联络”结构，一次故障或转供影响只局限在**当前馈线及其 1–2 跳联络相邻馈线组成的局部供电片区**（通常仅 2–5 条馈线、几百个节点），按片区抽取子图推理，无论地市全网是 1 千条还是 1 万条馈线，单次推理规模始终恒定在百节点级！
  2. **动态闭包轻量化**：静态 TBox/ABox 闭包只算一次常驻内存（本项目已实现 `_static_expanded_graph` 预缓存）；运行期 `downstreamOf/upstreamOf` 传递闭包在生产级可直接用供电树欧拉序（DFS 入栈/出栈时间戳 `tin/tout`）做到 **$O(1)$ 上下游判断**，只在需要 SPARQL 导出时按需物化 RDF。
  3. **底座升级**：若需企业级持久化与亿级三元组联合查询，可将存储与 OWL-RL 增量维护迁移至专业图引擎（如 Ontotext GraphDB、Stardog 或 Oxigraph/Rust 图核），上层 `tbox.ttl` 标准本体资产 100% 复用。

#### Q4.2 你们前端首屏加载为什么不会卡顿？我看 `/api/topology` 还要跑推理？
- **一句话定调**：后端做了**静态闭包预缓存**，前端做了**四接口独立渐进注水**与**按需分包**。
- **技术实证**：
  - 后端 `GridOntologyReasoner.__init__` 在启动时就把静态 OWL-RL 闭包算完缓存，避免每次请求重复推导静态对称边和静态类层次；
  - 前端 `App.tsx` 并发请求 `health` / `ontology` / `questions` / `topology`，轻量接口一返回立刻渲染顶栏和 Q1–Q5 按钮，不被拓扑闭包阻塞；
  - 前端还通过 Rolldown 将 `cytoscape`、`echarts`、`ui` 拆分为独立 vendor chunk，并按需模块化引入 ECharts，兼顾首屏速度与交互流畅度。

#### Q4.3 真实电力企业里，设备台账在 PMS、拓扑在 GIS、实时开关和负荷在 DMS/SCADA、工单在 OMS，你们这套本体怎么接入真实数据？
- **一句话定调**：这正是我们一开始就对齐 **IEC 61970/61968 CIM** 的原因——国网/南网的 EMS/DMS/PMS 体系本身就支持 CIM/XML（本身就是 RDF/XML 家族）或国网 E 语言导出。
- **接入架构**：
  - **静态准实时层（T+1 或变更触发）**：通过 ETL / RML 映射器将 GIS/PMS 导出的 CIM 模型映射为 `abox.ttl` 静态设备、连接与用户台账；
  - **动态流式层（秒级/分钟级）**：订阅 SCADA/DMS 的开关遥信（`isClosed`）、配变遥测（`currentLoadKW`）、保护动作事件（`protectionTripped`）以及 OMS 检修工单状态流（`orderStatus`），只更新对应内存图中的动态切片，无需重载静态拓扑。

#### Q4.4 你们说“28 项自动化测试、11 项缺陷回归”，能不能举 2 个最硬核的 bug 回归案例？
- **讲这 3 个最震撼（全部有真实测试代码支撑）**：
  1. **`D1`（防向故障段反送电）**：早期版本只给 `Line_X2` 注入故障，失电岛搜索没把故障态持久进 `ReasoningState`，导致 `L1` 差点把故障段 `Line_X2` 也算进转供负荷里；修复后，状态内自动合并 `faulted ∪ isolated`，`L1` 精准只转无故障的 `Line_X3`（700 户），而直连故障段的 `L2` 被硬拦截。
  2. **`D3`（防减载引发非目标段新增停电）**：早期版本只检查合闸是否合环，没检查“断开中段 `Line_X2` 两侧开关 `S1/S2`”会不会把下游 `Line_X3` 甩成孤岛停电；修复后 R5 在克隆图上真实推演“先断+再合”，一旦发现非目标区段新增停电立即拒否。
  3. **`D10`（联络开关自身故障/隔离拦截）**：如果联络开关 `L1` 自己就处于故障或检修隔离态，R5 约束 1 会直接判不可行并明确指出 `L1` 不可参与转供。

---

### 维度五：现场应急与兜底预案（防翻车指南）

#### 场景 1：现场突然端口 8000 被占或服务假死
- **动作**：双击根目录 [stop.bat](../stop.bat) 强制清理 8000 端口监听进程 → 再双击 [start.bat](../start.bat) 重启，5 秒恢复。

#### 场景 2：会议室断网或外部 LLM API 突然限流/超时
- **动作**：完全不用慌！确保环境变量未设置 `LLM_API_KEY`（或系统本身超时 15s 后会自动静默降级到本地确定性解析器），**整套 Web 工作台、静态字体、Cytoscape、ECharts、OWL-RL 推理、Q1–Q5 和自然语言 Agent 100% 本地离线可跑**。

#### 场景 3：评委现场出了一个沙盘里没建过的复杂自然语言问题
- **应对策略**：
  1. 先判断涉及的实体在不在沙盘（`Feeder_X/Y/Z`、`S1/S2/S_Y1/S_Z1`、`L1/L2`、`Line_X1~X3/Y1~Y2/Z1~Z2`、`Trans_A~G`、`WO-2026-01/02`、`Prot_S1` 等）；
  2. 如果问的是沙盘内任意组合变位（如“如果 `S2` 断开且 `L1` 合上会怎样”），既可以直接在 Agent 框里输入，也可以**直接在画布上点开关用 What-if 按钮手点演示**（最直观、零解析风险！）；
  3. 如果问的是沙盘外的扩展能力（如“如果接了光伏”或“如果整条 X 线停电做部分转供”），坦诚说明“这是当前微缩沙盘明确界定的边界”，然后直接引用本手册 **Q2.4 / Q2.8 / Q4.1** 给出工程演进路径。

#### 场景 4：评委要求看“底层的 OWL 代码”或“自动化测试证据”
- **快速打开清单**：
  - 看本体定义：[ontology/tbox.ttl](../ontology/tbox.ttl)（重点看 21 类定义、`AllDisjointClasses`、对称属性 `physicallyConnectedTo`、传递属性 `downstreamOf`、以及 `currentLoadKW` 仅限 `DistributionTransformer`）；
  - 看沙盘数据：[ontology/abox_sandbox.ttl](../ontology/abox_sandbox.ttl)（重点看 `Feeder_X/Y/Z` 上确实没有静态负荷字段，以及 `WO-2026-01` Planned vs `WO-2026-02` Active）；
  - 看命令行一键验证：`.\.venv\Scripts\python.exe verification\verify_5_questions.py`（约 5 秒跑完，打印全部 5 题实算结论与 Proof Trace）；
  - 看全量回归测试：`.\.venv\Scripts\python.exe -m pytest -v`（28 passed）。
