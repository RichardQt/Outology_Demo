# 配电网本体与沙盘拓扑可视化

> 本文档及对应 SVG 矢量图均由 [generate_visualizations.py](../scripts/generate_visualizations.py) 动态解析 [tbox.ttl](../ontology/tbox.ttl) 与 [abox_sandbox.ttl](../ontology/abox_sandbox.ttl) 生成（馈线负荷只读调用推理引擎实算），支持本体类、设备 ID 与负荷变更自动同步。

## 自动一致性与几何核对结果

- TBox 核对通过：21/21 个核心类、16/16 条继承边、共 23 条对象属性（15 条主属性全量呈现，7 条逆属性标注 inv，1 条子属性并入父属性）
- ABox 核对通过：3 条馈线、2 个联络开关、7 条线路段、7 台配变、8 组用户、5 台保护、2 张工单及 25/25 条物理连接边在 Mermaid 与 SVG 中精确匹配
- SVG 几何与穿模核对通过：两张 SVG 均为合法 XML、画布内零节点重叠、副标题无碰撞、所有配变严格位于所属馈线泳道内、所有联络连线零穿模

---

## 一、TBox 本体模型图（21 个核心类继承与对象属性关系）

- 矢量图文件：[tbox_ontology.svg](./diagrams/tbox_ontology.svg)
- 属性统计口径：`tbox.ttl` 共定义 23 条对象属性（其中 7 条纯逆属性在图中以 `inv:` 标注、1 条子属性并入父属性展示，图中完整呈现其余 15 条主对象属性；Mermaid 图中同源同宿的平行属性合并为单边标注以适配 Mermaid 11 渲染）。

```mermaid
flowchart LR
    subgraph SG_Equipment["域1: 电力设备 (Equipment)"]
        Equipment["Equipment: 电力设备"]
        ConductingEquipment["ConductingEquipment: 一次导电设备"]
        ProtectionDevice["ProtectionDevice: 继电保护装置"]
        Busbar["Busbar: 母线"]
        CircuitBreaker["CircuitBreaker: 出线断路器"]
        DistributionTransformer["DistributionTransformer: 配电变压器"]
        LineSegment["LineSegment: 线路段"]
        SectionSwitch["SectionSwitch: 分段开关"]
        Switch["Switch: 开关设备"]
        TieSwitch["TieSwitch: 联络开关"]
    end
    subgraph SG_OperationalEvent["域2: 运行事件 (OperationalEvent)"]
        OperationalEvent["OperationalEvent: 运行事件"]
        Fault["Fault: 设备故障"]
        MaintenanceOrder["MaintenanceOrder: 检修工单"]
        OutageEvent["OutageEvent: 停电事件"]
    end
    subgraph SG_Customer["域3: 电力用户 (Customer)"]
        Customer["Customer: 电力用户"]
        ImportantCustomer["ImportantCustomer: 重要保电用户"]
        OrdinaryCustomer["OrdinaryCustomer: 普通用户"]
    end
    subgraph SG_GridContainer["域4: 电网容器 (GridContainer)"]
        GridContainer["GridContainer: 电网容器"]
        Feeder["Feeder: 10kV馈线"]
        Substation["Substation: 变电站"]
    end
    subgraph SG_TransferPlan["域5: 负荷转供方案 (TransferPlan)"]
        TransferPlan["TransferPlan: 负荷转供方案"]
    end

    %% 类继承关系 (rdfs:subClassOf)
    ConductingEquipment -->|subClassOf| Busbar
    Switch -->|subClassOf| CircuitBreaker
    Equipment -->|subClassOf| ConductingEquipment
    ConductingEquipment -->|subClassOf| DistributionTransformer
    OperationalEvent -->|subClassOf| Fault
    GridContainer -->|subClassOf| Feeder
    Customer -->|subClassOf| ImportantCustomer
    ConductingEquipment -->|subClassOf| LineSegment
    OperationalEvent -->|subClassOf| MaintenanceOrder
    Customer -->|subClassOf| OrdinaryCustomer
    OperationalEvent -->|subClassOf| OutageEvent
    Equipment -->|subClassOf| ProtectionDevice
    Switch -->|subClassOf| SectionSwitch
    GridContainer -->|subClassOf| Substation
    ConductingEquipment -->|subClassOf| Switch
    Switch -->|subClassOf| TieSwitch

    %% 主对象属性关系（同源同宿边合并标注，确保 Mermaid 11 零丢失）
    ConductingEquipment -.->|"downstreamOf[Trans,动态] / energizes[动态] / physicallyConnectedTo[Sym]"| ConductingEquipment
    ConductingEquipment -.->|"belongsToFeeder / currentlySuppliedBy[动态]"| Feeder
    DistributionTransformer -.->|"servesCustomer"| Customer
    Fault -.->|"triggeredByProtection"| ProtectionDevice
    OperationalEvent -.->|"affectsEquipment"| ConductingEquipment
    ProtectionDevice -.->|"protects"| ConductingEquipment
    Substation -.->|"hasBusbar"| Busbar
    Substation -.->|"hasFeeder"| Feeder
    TieSwitch -.->|"connectsFeeder"| Feeder
    TransferPlan -.->|"sourceFeeder[动态] / targetBackupFeeder[动态]"| Feeder
    TransferPlan -.->|"proposedTransferVia[动态]"| TieSwitch
```

### 21 个核心类与 IEC CIM 映射对照表（提取自 `ontology/tbox.ttl`）

| 类名 | 中文标签 | 父类 | CIM 映射说明 |
| --- | --- | --- | --- |
| `Customer` | 电力用户 | `owl:Thing` | 改名简化（合并）<- cim:Customer (61968-11) + cim:EnergyConsumer (61970-301) |
| `ImportantCustomer` | 重要保电用户 | `Customer` | 自创扩展 <- 无直接对应原类（CIM 以 Customer.vip/priority 区分） |
| `OrdinaryCustomer` | 普通用户 | `Customer` | 自创扩展 <- 无直接对应原类（CIM 以 Customer 属性区分） |
| `Equipment` | 电力设备 | `owl:Thing` | 直接借鉴 <- cim:Equipment (IEC 61970-301 Core) |
| `Busbar` | 母线 | `ConductingEquipment` | 改名简化 <- cim:BusbarSection (IEC 61970-301 Wires) |
| `DistributionTransformer` | 配电变压器 | `ConductingEquipment` | 改名简化 <- cim:PowerTransformer (IEC 61970-301 Wires) |
| `LineSegment` | 线路段 | `ConductingEquipment` | 改名简化 <- cim:ACLineSegment (IEC 61970-301 Wires) |
| `Switch` | 开关设备 | `ConductingEquipment` | 直接借鉴 <- cim:Switch (IEC 61970-301 Wires) |
| `ConductingEquipment` | 一次导电设备 | `Equipment` | 直接借鉴 <- cim:ConductingEquipment (IEC 61970-301 Core) |
| `ProtectionDevice` | 继电保护装置 | `Equipment` | 改名简化 <- cim:ProtectionEquipment (IEC 61970-301 Protection) |
| `CircuitBreaker` | 出线断路器 | `Switch` | 改名简化 <- cim:Breaker (IEC 61970-301 Wires) |
| `SectionSwitch` | 分段开关 | `Switch` | 自创扩展 <- 无直接对应原类（按配网运行角色从 cim:Switch 派生） |
| `TieSwitch` | 联络开关 | `Switch` | 自创扩展 <- 无直接对应原类（CIM 通过 Switch.normalOpen=true 表达） |
| `GridContainer` | 电网容器 | `owl:Thing` | 改名简化 <- cim:EquipmentContainer (IEC 61970-301 Core) |
| `Feeder` | 10kV馈线 | `GridContainer` | 直接借鉴 <- cim:Feeder (IEC 61970-301 / 61968 Core) |
| `Substation` | 变电站 | `GridContainer` | 直接借鉴 <- cim:Substation (IEC 61970-301 Core) |
| `OperationalEvent` | 运行事件 | `owl:Thing` | 自创扩展 <- 无统一对应原类（归拢故障、检修、停电三类事件） |
| `Fault` | 设备故障 | `OperationalEvent` | 直接借鉴 <- cim:Fault (IEC 61970-301 Faults) |
| `MaintenanceOrder` | 检修工单 | `OperationalEvent` | 改名简化 <- cim:Work (IEC 61968-6 Work, kind=maintenance) |
| `OutageEvent` | 停电事件 | `OperationalEvent` | 改名简化 <- cim:Outage (IEC 61968-3 Operations) |
| `TransferPlan` | 负荷转供方案 | `owl:Thing` | 自创扩展 <- 无直接对应原类（概念邻近 IEC 61968-3 SwitchingPlan） |

---

## 二、ABox 沙盘配网拓扑图（3 条馈线、开关与 2 个联络开关连接）

- 矢量图文件：[abox_topology.svg](./diagrams/abox_topology.svg)

```mermaid
flowchart LR
    subgraph SG_Sub_East["城东 110kV 变电站 (Sub_East)"]
        Bus_East["Bus_East: 10kV电源母线"]
    end
    subgraph SG_Sub_West["城西 110kV 变电站 (Sub_West)"]
        Bus_West["Bus_West: 10kV电源母线"]
    end
    subgraph SG_Feeder_X["10kV 城东 X 线 (Feeder_X | 额定3500kW / 聚合3600kW = 102.9% Overloaded)"]
        CB_X("CB_X [断路器·闭合]")
        Line_X1["Line_X1: 馈线 X 首段"]
        S1("S1 [分段·闭合]")
        Line_X2["Line_X2: 馈线 X 中段"]
        S2("S2 [分段·闭合]")
        Line_X3["Line_X3: 馈线 X 末段"]
        Trans_A["Trans_A: 1000/1600kW 62.5% Normal"]
        Cust_Res_A(["Cust_Res_A: 城东阳光小区居民用户 400户"])
        Trans_B["Trans_B: 1400/1250kW 112.0% Overloaded"]
        Cust_Hospital_East(["Cust_Hospital_East: 城东人民医院 1户 [一级保电]"])
        Cust_Res_B(["Cust_Res_B: 城东兴盛社区居民用户 499户"])
        Trans_C["Trans_C: 1200/1600kW 75.0% Normal"]
        Cust_Res_C(["Cust_Res_C: 城东锦绣家园居民用户 700户"])
    end
    subgraph SG_Feeder_Y["10kV 城西 Y 线 (Feeder_Y | 额定5000kW / 聚合1500kW = 30.0% Normal)"]
        CB_Y("CB_Y [断路器·闭合]")
        Line_Y1["Line_Y1: 馈线 Y 首段"]
        S_Y1("S_Y1 [分段·闭合]")
        Line_Y2["Line_Y2: 馈线 Y 末段"]
        Trans_D["Trans_D: 700/1250kW 56.0% Normal"]
        Cust_Res_D(["Cust_Res_D: 城西清风苑居民用户 300户"])
        Trans_E["Trans_E: 800/1250kW 64.0% Normal"]
        Cust_Res_E(["Cust_Res_E: 城西文苑社区居民用户 350户"])
    end
    subgraph SG_Feeder_Z["10kV 城西 Z 线 (Feeder_Z | 额定3500kW / 聚合2900kW = 82.9% HeavyLoad)"]
        CB_Z("CB_Z [断路器·闭合]")
        Line_Z1["Line_Z1: 馈线 Z 首段"]
        S_Z1("S_Z1 [分段·闭合]")
        Line_Z2["Line_Z2: 馈线 Z 末段"]
        Trans_F["Trans_F: 1500/2000kW 75.0% Normal"]
        Cust_Ind_F(["Cust_Ind_F: 城西工业园北区企业用户 600户"])
        Trans_G["Trans_G: 1400/2000kW 70.0% Normal"]
        Cust_Ind_G(["Cust_Ind_G: 城西科技园南区企业用户 550户"])
    end
    subgraph SG_TIES["跨馈线联络开关 (TieSwitch)"]
        L1("L1 [常态断开 | 可用]")
        L2("L2 [常态断开 | 闭锁:WO-2026-02]")
    end
    subgraph SG_META["二次保护与检修工单"]
        Prot_CB_X["Prot_CB_X: CB-X 过流/速断保护"]
        Prot_CB_Y["Prot_CB_Y: CB-Y 过流/速断保护"]
        Prot_CB_Z["Prot_CB_Z: CB-Z 过流/速断保护"]
        Prot_S1["Prot_S1: S1 分段过流保护"]
        Prot_S2["Prot_S2: S2 分段过流保护"]
        WO_2026_01["WO-2026-01 (Planned, 计划态·未闭锁)"]
        WO_2026_02["WO-2026-02 (Active, 当前闭锁)"]
    end

    %% 全部 25 条物理连接边 (physicallyConnectedTo，按供电链序排布)
    Bus_East --- CB_X
    CB_X --- Line_X1
    Line_X1 --- S1
    S1 --- Line_X2
    Line_X2 --- S2
    S2 --- Line_X3
    Line_X1 --- Trans_A
    Line_X2 --- Trans_B
    Line_X3 --- Trans_C
    Bus_West --- CB_Y
    CB_Y --- Line_Y1
    Line_Y1 --- S_Y1
    S_Y1 --- Line_Y2
    Line_Y1 --- Trans_D
    Line_Y2 --- Trans_E
    Bus_West --- CB_Z
    CB_Z --- Line_Z1
    Line_Z1 --- S_Z1
    S_Z1 --- Line_Z2
    Line_Z1 --- Trans_F
    Line_Z2 --- Trans_G
    Line_X3 -.-|联络连接| L1
    Line_Y2 -.-|联络连接| L1
    Line_X2 -.-|联络连接| L2
    Line_Z2 -.-|联络连接| L2

    %% 供电用户、保护与检修关联
    Trans_A -->|servesCustomer| Cust_Res_A
    Trans_B -->|servesCustomer| Cust_Hospital_East
    Trans_B -->|servesCustomer| Cust_Res_B
    Trans_C -->|servesCustomer| Cust_Res_C
    Trans_D -->|servesCustomer| Cust_Res_D
    Trans_E -->|servesCustomer| Cust_Res_E
    Trans_F -->|servesCustomer| Cust_Ind_F
    Trans_G -->|servesCustomer| Cust_Ind_G
    Prot_CB_X -.->|protects| CB_X
    Prot_CB_Y -.->|protects| CB_Y
    Prot_CB_Z -.->|protects| CB_Z
    Prot_S1 -.->|protects| S1
    Prot_S2 -.->|protects| S2
    WO_2026_01 -.->|affectsEquipment| Line_X2
    WO_2026_02 -.->|affectsEquipment| L2
```

### 3 条馈线基线动态聚合负荷（只读调用推理引擎实算，非静态双存）

| 馈线 ID | 名称 | 所属变电站 | 额定容量 | 基线动态聚合负荷（负载率） | 运行状态 |
| --- | --- | --- | --- | --- | --- |
| `Feeder_X` | 10kV 城东 X 线 | `Sub_East` | 3500 kW | 3600 kW (102.9%) | `Overloaded` |
| `Feeder_Y` | 10kV 城西 Y 线 | `Sub_West` | 5000 kW | 1500 kW (30.0%) | `Normal` |
| `Feeder_Z` | 10kV 城西 Z 线 | `Sub_West` | 3500 kW | 2900 kW (82.9%) | `HeavyLoad` |
