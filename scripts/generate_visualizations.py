"""从 ontology/tbox.ttl 与 ontology/abox_sandbox.ttl 动态解析生成静态本体可视化与一致性核对脚本。

设计要求：
  1. 零实体 ID 硬编码：所有变电站、母线、馈线、线路段、开关、联络开关、配变、用户、保护、
     工单及策略阈值均从 RDF 图与推理引擎策略动态读取，支持任意改名与新增类/多配变扩展。
  2. 几何零重叠、零穿模：自动计算两行紧凑 TBox 布局与右侧联络走廊无交叉 ABox 路由，
     并内置节点、文本、泳道边界与连线穿模自动校验。
  3. Mermaid 11 友好：合并同源同宿平行对象属性边（避免 Mermaid 11 丢弃多重自环边），
     ABox 按拓扑链序输出并避免超大菱形节点导致的纵向膨胀。
"""

from __future__ import annotations

import html
import io
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from pathlib import Path

from rdflib import Graph, OWL, RDF, RDFS, URIRef

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoner import GridOntologyReasoner, PD  # noqa: E402

TBOX_PATH = ROOT / "ontology" / "tbox.ttl"
ABOX_PATH = ROOT / "ontology" / "abox_sandbox.ttl"
DOCS_DIR = ROOT / "docs"
DIAGRAMS_DIR = DOCS_DIR / "diagrams"

# 动态调色板（支持任意数量的顶层域或馈线，无需按名称硬编码）
DOMAIN_PALETTE: list[tuple[str, str]] = [
    ("#edf7ed", "#2f855a"),
    ("#e8f1fb", "#2b6cb0"),
    ("#fef5e7", "#c05621"),
    ("#fdecec", "#c53030"),
    ("#f3e8ff", "#6b46c1"),
    ("#e6fffa", "#2c7a7b"),
    ("#fff5f7", "#b83280"),
    ("#edf2f7", "#4a5568"),
]

FEEDER_PALETTE: list[tuple[str, str]] = [
    ("#fff5f5", "#c53030"),
    ("#f0fff4", "#2f855a"),
    ("#fffaf0", "#c05621"),
    ("#ebf8ff", "#2b6cb0"),
    ("#faf5ff", "#6b46c1"),
    ("#e6fffa", "#2c7a7b"),
]


def local_name(uri: URIRef) -> str:
    s = str(uri)
    return s.split("#", 1)[1] if "#" in s else s.rsplit("/", 1)[-1]


def zh_label(g: Graph, uri: URIRef) -> str:
    for lbl in g.objects(uri, RDFS.label):
        if getattr(lbl, "language", None) == "zh":
            return str(lbl)
    lbl = g.value(uri, RDFS.label)
    return str(lbl) if lbl is not None else local_name(uri)


def eq_id(g: Graph, uri: URIRef) -> str:
    val = g.value(uri, PD.equipmentId)
    return str(val) if val is not None else local_name(uri)


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def clean_short_label(entity_id: str, label: str) -> str:
    """去掉标签中与 entity_id 重复的括号尾巴，避免 Mermaid 出现嵌套双括号。"""
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", label).strip()
    return cleaned or entity_id


def estimate_text_width(text: str, font_size: float) -> float:
    """估算中英文混排 SVG 文本宽度（用于静态排版与重叠检测）。"""
    width = 0.0
    for ch in text:
        width += font_size * (1.02 if ord(ch) > 127 else 0.58)
    return width


# ==============================================================================
# 一、动态解析 TBox
# ==============================================================================
def extract_tbox(tbox: Graph) -> dict:
    classes: dict[str, dict] = {}
    for cls_uri in sorted(tbox.subjects(RDF.type, OWL.Class), key=str):
        if not isinstance(cls_uri, URIRef) or not str(cls_uri).startswith(str(PD)):
            continue
        cid = local_name(cls_uri)
        parents = [
            local_name(p)
            for p in tbox.objects(cls_uri, RDFS.subClassOf)
            if isinstance(p, URIRef) and str(p).startswith(str(PD))
        ]
        cim = tbox.value(cls_uri, PD.cimMapping)
        classes[cid] = {
            "id": cid,
            "label": zh_label(tbox, cls_uri),
            "parent": parents[0] if parents else None,
            "cim": str(cim) if cim else "未标注",
        }

    children: dict[str | None, list[str]] = defaultdict(list)
    for cid, info in sorted(classes.items()):
        children[info["parent"]].append(cid)

    def root_of(cid: str) -> str:
        curr = cid
        while classes[curr]["parent"] is not None:
            curr = classes[curr]["parent"]
        return curr

    for cid, info in classes.items():
        info["root"] = root_of(cid)

    sub_edges: list[tuple[str, str]] = [
        (info["parent"], cid)
        for cid, info in sorted(classes.items())
        if info["parent"] is not None
    ]

    inverse_targets: set[str] = set()
    raw_obj_props: dict[str, dict] = {}
    dynamic_names = {
        "directDownstreamOf",
        "downstreamOf",
        "upstreamOf",
        "energizes",
        "energizedBy",
        "currentlySuppliedBy",
        "proposedTransferVia",
        "sourceFeeder",
        "targetBackupFeeder",
    }
    for prop_uri in sorted(tbox.subjects(RDF.type, OWL.ObjectProperty), key=str):
        if not isinstance(prop_uri, URIRef) or not str(prop_uri).startswith(str(PD)):
            continue
        pid = local_name(prop_uri)
        dom = tbox.value(prop_uri, RDFS.domain)
        rng = tbox.value(prop_uri, RDFS.range)
        inv = tbox.value(prop_uri, OWL.inverseOf)
        sub_prop = tbox.value(prop_uri, RDFS.subPropertyOf)
        if isinstance(inv, URIRef) and str(inv).startswith(str(PD)):
            inverse_targets.add(local_name(inv))
        raw_obj_props[pid] = {
            "id": pid,
            "label": zh_label(tbox, prop_uri),
            "domain": local_name(dom) if isinstance(dom, URIRef) and str(dom).startswith(str(PD)) else None,
            "range": local_name(rng) if isinstance(rng, URIRef) and str(rng).startswith(str(PD)) else None,
            "inverse": local_name(inv) if isinstance(inv, URIRef) and str(inv).startswith(str(PD)) else None,
            "symmetric": (prop_uri, RDF.type, OWL.SymmetricProperty) in tbox,
            "transitive": (prop_uri, RDF.type, OWL.TransitiveProperty) in tbox,
            "sub_property_of": local_name(sub_prop) if isinstance(sub_prop, URIRef) and str(sub_prop).startswith(str(PD)) else None,
            "dynamic": pid in dynamic_names,
        }

    # 主对象属性：排除仅作为逆属性目标的 7 条，并将 directDownstreamOf（subPropertyOf downstreamOf）记为合并项
    merged_sub_props = {
        pid
        for pid, p in raw_obj_props.items()
        if p["sub_property_of"] in raw_obj_props and p["domain"] == raw_obj_props[p["sub_property_of"]]["domain"]
        and p["range"] == raw_obj_props[p["sub_property_of"]]["range"]
    }
    shown_props = [
        p
        for pid, p in sorted(raw_obj_props.items())
        if pid not in inverse_targets and pid not in merged_sub_props and p["domain"] and p["range"]
    ]

    data_props: list[dict] = []
    for prop_uri in sorted(tbox.subjects(RDF.type, OWL.DatatypeProperty), key=str):
        if not isinstance(prop_uri, URIRef) or not str(prop_uri).startswith(str(PD)):
            continue
        pid = local_name(prop_uri)
        dom = tbox.value(prop_uri, RDFS.domain)
        rng = tbox.value(prop_uri, RDFS.range)
        data_props.append(
            {
                "id": pid,
                "label": zh_label(tbox, prop_uri),
                "domain": local_name(dom) if isinstance(dom, URIRef) and str(dom).startswith(str(PD)) else "多类通用",
                "range": local_name(rng) if isinstance(rng, URIRef) else "",
            }
        )

    # 动态按子树规模降序排布顶层根域（支持任意新增顶层类）
    roots = sorted(
        [cid for cid, info in classes.items() if info["parent"] is None],
        key=lambda r: (-sum(1 for c in classes.values() if c["root"] == r), r),
    )

    return {
        "classes": classes,
        "roots": roots,
        "children": dict(children),
        "sub_edges": sub_edges,
        "raw_obj_props": raw_obj_props,
        "inverse_targets": sorted(inverse_targets),
        "merged_sub_props": sorted(merged_sub_props),
        "shown_props": shown_props,
        "data_props": data_props,
    }


def render_tbox_mermaid(tbox_data: dict) -> str:
    """使用 flowchart LR 生成紧凑可读的 TBox Mermaid，合并同源同宿平行边避免 Mermaid 11 丢失自环。"""
    classes = tbox_data["classes"]
    lines = ["flowchart LR"]

    for idx, root_id in enumerate(tbox_data["roots"], start=1):
        root_label = classes[root_id]["label"]
        lines.append(f'    subgraph SG_{root_id}["域{idx}: {root_label} ({root_id})"]')
        domain_cls = sorted(
            [c for c in classes.values() if c["root"] == root_id],
            key=lambda x: (0 if x["parent"] is None else 1 if x["parent"] == root_id else 2, x["id"]),
        )
        for c in domain_cls:
            lines.append(f'        {c["id"]}["{c["id"]}: {c["label"]}"]')
        lines.append("    end")

    lines.append("")
    lines.append("    %% 类继承关系 (rdfs:subClassOf)")
    for parent, child in tbox_data["sub_edges"]:
        lines.append(f"    {parent} -->|subClassOf| {child}")

    # 合并同 (domain, range) 的对象属性到单条清晰多行标签边（规避 Mermaid 11 多重自环静默丢弃 bug）
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for p in tbox_data["shown_props"]:
        grouped[(p["domain"], p["range"])].append(p)

    lines.append("")
    lines.append("    %% 主对象属性关系（同源同宿边合并标注，确保 Mermaid 11 零丢失）")
    for (dom, rng), plist in sorted(grouped.items()):
        parts = []
        for p in plist:
            tags = []
            if p["symmetric"]:
                tags.append("Sym")
            if p["transitive"]:
                tags.append("Trans")
            if p["dynamic"]:
                tags.append("动态")
            tag_s = f"[{','.join(tags)}]" if tags else ""
            parts.append(f"{p['id']}{tag_s}")
        label_str = " / ".join(parts)
        lines.append(f'    {dom} -.->|"{label_str}"| {rng}')

    return "\n".join(lines)


def render_tbox_svg(tbox_data: dict) -> str:
    """两行紧凑动态布局 TBox SVG：彻底解决超宽、副标题重叠与新增顶层类遗漏问题。"""
    classes = tbox_data["classes"]
    children = tbox_data["children"]
    roots = tbox_data["roots"]

    def depth(cid: str) -> int:
        d = 0
        curr = cid
        while classes[curr]["parent"] is not None:
            d += 1
            curr = classes[curr]["parent"]
        return d

    def max_subtree_depth(cid: str) -> int:
        ch = children.get(cid, [])
        return 0 if not ch else 1 + max(max_subtree_depth(c) for c in ch)

    def count_leaves(cid: str) -> int:
        ch = children.get(cid, [])
        return 1 if not ch else sum(count_leaves(c) for c in ch)

    node_w, node_h = 166.0, 46.0
    h_gap = 18.0
    v_step = 88.0
    box_pad_x = 16.0
    box_pad_top = 34.0
    box_pad_bottom = 16.0
    domain_gap_x = 26.0
    row_gap_y = 28.0
    margin_x = 36.0
    header_bottom = 86.0  # 标题 y=36，副标题 y=62，留足 28px 空白后域框从 y=90 起步

    # 计算每个顶层域子树所需宽高
    domain_dims: dict[str, tuple[float, float]] = {}
    for r in roots:
        leaves = count_leaves(r)
        sub_w = leaves * node_w + max(0, leaves - 1) * h_gap + 2 * box_pad_x
        d_max = max_subtree_depth(r)
        sub_h = box_pad_top + d_max * v_step + node_h + box_pad_bottom
        domain_dims[r] = (sub_w, sub_h)

    # 动态分行装箱（目标行宽约 1600px，避免 3000px 超宽画布）
    target_row_w = max(1560.0, max(w for w, _ in domain_dims.values()) + 2 * margin_x)
    rows: list[list[str]] = []
    curr_row: list[str] = []
    curr_w = margin_x
    for r in roots:
        dw = domain_dims[r][0]
        if curr_row and (curr_w + dw + margin_x > target_row_w):
            rows.append(curr_row)
            curr_row = [r]
            curr_w = margin_x + dw + domain_gap_x
        else:
            curr_row.append(r)
            curr_w += dw + domain_gap_x
    if curr_row:
        rows.append(curr_row)

    pos: dict[str, tuple[float, float]] = {}
    domain_boxes: dict[str, tuple[float, float, float, float]] = {}
    root_colors: dict[str, tuple[str, str]] = {
        r: DOMAIN_PALETTE[idx % len(DOMAIN_PALETTE)] for idx, r in enumerate(roots)
    }

    def place_subtree(cid: str, x_start: float, y_top_nodes: float) -> float:
        ch = sorted(children.get(cid, []))
        y = y_top_nodes + depth(cid) * v_step + node_h / 2
        if not ch:
            cx = x_start + node_w / 2
            pos[cid] = (cx, y)
            return x_start + node_w + h_gap
        cursor = x_start
        child_xs = []
        for c in ch:
            cursor = place_subtree(c, cursor, y_top_nodes)
            child_xs.append(pos[c][0])
        pos[cid] = ((child_xs[0] + child_xs[-1]) / 2, y)
        return cursor

    cursor_y = header_bottom + 14.0
    max_right = 0.0
    for row in rows:
        row_h = max(domain_dims[r][1] for r in row)
        cursor_x = margin_x
        for r in row:
            dw, _ = domain_dims[r]
            place_subtree(r, cursor_x + box_pad_x, cursor_y + box_pad_top)
            domain_boxes[r] = (cursor_x, cursor_y, dw, row_h)
            cursor_x += dw + domain_gap_x
        max_right = max(max_right, cursor_x - domain_gap_x)
        cursor_y += row_h + row_gap_y

    width = int(max(1460.0, max_right + margin_x))

    # 底部对象属性关系卡片（左栏静态，右栏动态）+ 数据属性汇总条
    static_props = [p for p in tbox_data["shown_props"] if not p["dynamic"]]
    dynamic_props = [p for p in tbox_data["shown_props"] if p["dynamic"]]
    prop_rows = max(len(static_props), len(dynamic_props))
    prop_box_y = cursor_y + 4.0
    prop_row_h = 25.0
    prop_box_h = 54.0 + prop_rows * prop_row_h

    # 底部数据属性汇总条（按画布可用宽度动态折行，绝不溢出右边界）
    all_dp_ids = [d["id"] for d in tbox_data["data_props"]]
    dp_tokens = all_dp_ids + ["（注：currentLoadKW 严格仅存于 DistributionTransformer）"]
    max_dp_w = width - 2 * margin_x - 36.0
    dp_lines: list[str] = []
    cur_line = ""
    for tok in dp_tokens:
        sep = "  " if tok.startswith("（") else ", "
        cand = tok if not cur_line else f"{cur_line}{sep}{tok}"
        if estimate_text_width(cand, 11.0) <= max_dp_w:
            cur_line = cand
        else:
            if cur_line:
                dp_lines.append(cur_line)
            cur_line = tok
    if cur_line:
        dp_lines.append(cur_line)

    dp_box_y = prop_box_y + prop_box_h + 18.0
    dp_box_h = 34.0 + len(dp_lines) * 19.0 + 10.0
    height = int(dp_box_y + dp_box_h + 28.0)

    total_obj = len(tbox_data["raw_obj_props"])
    inv_cnt = len(tbox_data["inverse_targets"])
    merged_cnt = len(tbox_data["merged_sub_props"])
    shown_cnt = len(tbox_data["shown_props"])

    title_text = f"配电网领域本体 TBox 模型（解析自 ontology/tbox.ttl，共 {len(classes)} 个核心类）"
    sub_text = (
        f"实线箭头 = rdfs:subClassOf（{len(tbox_data['sub_edges'])} 条继承边）；"
        f"对象属性共 {total_obj} 条（下方列出 {shown_cnt} 条主属性，{inv_cnt} 条逆属性以 inv 标注，{merged_cnt} 条子属性并入父属性）"
    )

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<defs>",
        '  <marker id="arrow-sub" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">',
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#4a5568"/>',
        "  </marker>",
        "</defs>",
        f'<rect width="{width}" height="{height}" fill="#fafbfc"/>',
        f'<text data-role="title" x="{margin_x}" y="38" font-family="Microsoft YaHei, PingFang SC, sans-serif" font-size="22" font-weight="bold" fill="#1a202c">{esc(title_text)}</text>',
        f'<text data-role="subtitle" x="{margin_x}" y="64" font-family="Microsoft YaHei, PingFang SC, sans-serif" font-size="13" fill="#4a5568">{esc(sub_text)}</text>',
    ]

    # 画顶层域外框与标题
    for r in roots:
        bx, by, bw, bh = domain_boxes[r]
        fill, stroke = root_colors[r]
        d_title = f"{classes[r]['label']}域 ({r})"
        svg.append(
            f'<rect data-domain-box="{esc(r)}" x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
            f'rx="10" fill="{fill}" fill-opacity="0.48" stroke="{stroke}" stroke-dasharray="5,4" stroke-width="1.4"/>'
        )
        svg.append(
            f'<text data-domain-title="{esc(r)}" x="{bx + 12:.1f}" y="{by + 21:.1f}" '
            f'font-family="Microsoft YaHei, sans-serif" font-size="12.5" font-weight="bold" fill="{stroke}">{esc(d_title)}</text>'
        )

    # 画类继承边
    for parent, child in tbox_data["sub_edges"]:
        px, py = pos[parent]
        cx, cy = pos[child]
        y1 = py + node_h / 2
        y2 = cy - node_h / 2
        ymid = (y1 + y2) / 2
        svg.append(
            f'<path d="M {px:.1f} {y1:.1f} L {px:.1f} {ymid:.1f} L {cx:.1f} {ymid:.1f} L {cx:.1f} {y2:.1f}" '
            f'fill="none" stroke="#4a5568" stroke-width="1.6" marker-end="url(#arrow-sub)" '
            f'data-edge="subClassOf" data-source="{esc(parent)}" data-target="{esc(child)}"/>'
        )

    # 画所有类节点
    for cid, info in sorted(classes.items()):
        cx, cy = pos[cid]
        _, stroke = root_colors[info["root"]]
        x = cx - node_w / 2
        y = cy - node_h / 2
        svg.append(
            f'<g data-class="{esc(cid)}" data-root="{esc(info["root"])}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{node_w:.1f}" height="{node_h:.1f}" rx="8" fill="#ffffff" stroke="{stroke}" stroke-width="2"/>'
            f'<text x="{cx:.1f}" y="{cy - 4:.1f}" text-anchor="middle" font-family="Consolas, Menlo, monospace" font-size="11.5" font-weight="bold" fill="#1a202c">{esc(cid)}</text>'
            f'<text x="{cx:.1f}" y="{cy + 14:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="11" fill="#4a5568">{esc(info["label"])}</text>'
            "</g>"
        )

    # 底部对象属性双栏卡片
    col_w = (width - 2 * margin_x - 20.0) / 2
    panels = [
        (f"静态拓扑与业务对象属性 ({len(static_props)} 条)", static_props, margin_x, "#2b6cb0", "#ebf8ff"),
        (f"动态推演与决策对象属性 ({len(dynamic_props)} 条)", dynamic_props, margin_x + col_w + 20.0, "#6b46c1", "#faf5ff"),
    ]
    for title, props, px0, accent, bg in panels:
        svg.append(
            f'<rect x="{px0:.1f}" y="{prop_box_y:.1f}" width="{col_w:.1f}" height="{prop_box_h:.1f}" rx="10" fill="{bg}" stroke="{accent}" stroke-width="1.5"/>'
        )
        svg.append(
            f'<text x="{px0 + 16:.1f}" y="{prop_box_y + 25:.1f}" font-family="Microsoft YaHei, sans-serif" font-size="13.5" font-weight="bold" fill="{accent}">{esc(title)}</text>'
        )
        for idx, p in enumerate(props):
            ry = prop_box_y + 50.0 + idx * prop_row_h
            tags = []
            if p["symmetric"]:
                tags.append("Symmetric")
            if p["transitive"]:
                tags.append("Transitive")
            if p["inverse"]:
                tags.append(f"inv:{p['inverse']}")
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            row_text = f"{p['domain']} -> {p['range']}  |  {p['id']} ({p['label']}){tag_str}"
            svg.append(
                f'<text x="{px0 + 16:.1f}" y="{ry:.1f}" font-family="Consolas, Microsoft YaHei, monospace" font-size="11.5" fill="#2d3748" '
                f'data-prop="{esc(p["id"])}" data-domain="{esc(p["domain"])}" data-range="{esc(p["range"])}">{esc(row_text)}</text>'
            )

    # 绘制底部数据属性汇总条
    svg.append(
        f'<rect data-dp-box="1" x="{margin_x:.1f}" y="{dp_box_y:.1f}" width="{width - 2 * margin_x:.1f}" height="{dp_box_h:.1f}" rx="8" fill="#edf2f7" stroke="#718096" stroke-width="1.2"/>'
    )
    svg.append(
        f'<text x="{margin_x + 14:.1f}" y="{dp_box_y + 22:.1f}" font-family="Microsoft YaHei, sans-serif" font-size="12" font-weight="bold" fill="#2d3748">数据属性汇总 (DatatypeProperty, 共 {len(all_dp_ids)} 条)</text>'
    )
    for l_idx, l_text in enumerate(dp_lines, start=1):
        svg.append(
            f'<text data-dp-text="{l_idx}" x="{margin_x + 14:.1f}" y="{dp_box_y + 24.0 + l_idx * 19.0:.1f}" font-family="Consolas, Microsoft YaHei, monospace" font-size="11" fill="#4a5568">{esc(l_text)}</text>'
        )

    svg.append("</svg>")
    return "\n".join(svg)


# ==============================================================================
# 二、动态解析 ABox 沙盘配网拓扑（零硬编码 ID）
# ==============================================================================
def extract_abox(reasoner: GridOntologyReasoner) -> dict:
    baseline = reasoner.run_state()
    g = baseline.inferred_graph
    raw_abox = reasoner.abox_graph

    # 通用实体 ID -> URI 映射（避免依赖 URI 与 equipmentId 同名）
    id_to_uri: dict[str, URIRef] = {}
    node_types: dict[str, str] = {}
    node_labels: dict[str, str] = {}

    known_classes = [
        "Substation",
        "Busbar",
        "Feeder",
        "CircuitBreaker",
        "SectionSwitch",
        "TieSwitch",
        "LineSegment",
        "DistributionTransformer",
        "ProtectionDevice",
        "OrdinaryCustomer",
        "ImportantCustomer",
        "MaintenanceOrder",
    ]
    for cls_name in known_classes:
        cls_uri = PD[cls_name]
        for u in sorted(raw_abox.subjects(RDF.type, cls_uri), key=str):
            if isinstance(u, URIRef):
                nid = eq_id(raw_abox, u)
                id_to_uri[nid] = u
                node_types[nid] = cls_name
                node_labels[nid] = zh_label(raw_abox, u)

    substations: dict[str, dict] = {}
    for s_uri in sorted(raw_abox.subjects(RDF.type, PD.Substation), key=str):
        sid = eq_id(raw_abox, s_uri)
        buses = sorted(eq_id(raw_abox, b) for b in raw_abox.objects(s_uri, PD.hasBusbar) if isinstance(b, URIRef))
        fids = sorted(eq_id(raw_abox, f) for f in raw_abox.objects(s_uri, PD.hasFeeder) if isinstance(f, URIRef))
        vl = raw_abox.value(s_uri, PD.voltageLevelKV)
        substations[sid] = {
            "id": sid,
            "label": zh_label(raw_abox, s_uri),
            "voltage_kv": float(vl.toPython()) if vl is not None else 10.0,
            "busbars": buses,
            "feeders": fids,
        }

    busbars: dict[str, dict] = {}
    for b_uri in sorted(raw_abox.subjects(RDF.type, PD.Busbar), key=str):
        bid = eq_id(raw_abox, b_uri)
        is_src = raw_abox.value(b_uri, PD.isPowerSource)
        busbars[bid] = {
            "id": bid,
            "label": zh_label(raw_abox, b_uri),
            "is_source": bool(is_src.toPython()) if is_src is not None else False,
        }

    undirected_phys_edges: set[tuple[str, str]] = set()
    for s, o in raw_abox.subject_objects(PD.physicallyConnectedTo):
        if isinstance(s, URIRef) and isinstance(o, URIRef):
            a, b = sorted((eq_id(raw_abox, s), eq_id(raw_abox, o)))
            undirected_phys_edges.add((a, b))

    adj: dict[str, list[str]] = defaultdict(list)
    for a, b in sorted(undirected_phys_edges):
        adj[a].append(b)
        adj[b].append(a)

    # 馈线主干有序链（按变电站顺序排列）
    feeders: dict[str, dict] = {}
    ordered_feeder_ids: list[str] = []
    for sid in sorted(substations.keys()):
        for fid in substations[sid]["feeders"]:
            if fid in baseline.feeders and fid not in ordered_feeder_ids:
                ordered_feeder_ids.append(fid)
    for fid in sorted(baseline.feeders.keys()):
        if fid not in ordered_feeder_ids:
            ordered_feeder_ids.append(fid)

    for f_id in ordered_feeder_ids:
        f_info = baseline.feeders[f_id]
        f_uri = id_to_uri[f_id]
        sub_uri = g.value(f_uri, PD.feederOfSubstation)
        sub_id = eq_id(g, sub_uri) if isinstance(sub_uri, URIRef) else ""
        bus_id = substations[sub_id]["busbars"][0] if sub_id in substations and substations[sub_id]["busbars"] else ""

        cb_id = next(
            nid
            for nid, ntype in sorted(node_types.items())
            if ntype == "CircuitBreaker"
            and raw_abox.value(id_to_uri[nid], PD.belongsToFeeder) == f_uri
        )
        chain: list[str] = []
        chain_edges: list[tuple[str, str]] = []
        visited: set[str] = {bus_id, cb_id}
        q: deque[str] = deque([cb_id])
        while q:
            curr = q.popleft()
            chain.append(curr)
            for nxt in sorted(adj[curr]):
                if nxt in visited:
                    continue
                if node_types.get(nxt) in {"LineSegment", "SectionSwitch"}:
                    if raw_abox.value(id_to_uri[nxt], PD.belongsToFeeder) == f_uri:
                        visited.add(nxt)
                        chain_edges.append((curr, nxt))
                        q.append(nxt)

        feeders[f_id] = {
            "id": f_id,
            "label": f_info.label,
            "substation": sub_id,
            "busbar": bus_id,
            "rated_kw": f_info.rated_capacity_kw,
            "derived_kw": f_info.derived_load_kw,
            "load_rate": f_info.load_rate,
            "load_status": f_info.load_status,
            "chain": chain,
            "chain_edges": chain_edges,
        }

    transformers: dict[str, dict] = {}
    for tr_id, t_info in sorted(baseline.transformers.items()):
        tr_uri = id_to_uri[tr_id]
        seg_id = next(n for n in adj[tr_id] if node_types.get(n) == "LineSegment")
        custs = []
        for c_uri in sorted(raw_abox.objects(tr_uri, PD.servesCustomer), key=str):
            if isinstance(c_uri, URIRef):
                cid = eq_id(raw_abox, c_uri)
                custs.append(
                    {
                        "id": cid,
                        "label": zh_label(raw_abox, c_uri),
                        "households": int(raw_abox.value(c_uri, PD.householdCount).toPython()),
                        "priority": int(raw_abox.value(c_uri, PD.priorityLevel).toPython()),
                        "is_important": node_types.get(cid) == "ImportantCustomer",
                        "category": str(raw_abox.value(c_uri, PD.customerCategory) or ""),
                    }
                )
        transformers[tr_id] = {
            "id": tr_id,
            "label": t_info.label,
            "segment": seg_id,
            "rated_kw": t_info.rated_capacity_kw,
            "load_kw": t_info.current_load_kw,
            "load_rate": t_info.load_rate,
            "load_status": t_info.load_status,
            "customers": custs,
            "total_households": sum(c["households"] for c in custs),
        }

    tie_switches: dict[str, dict] = {}
    for tid, ntype in sorted(node_types.items()):
        if ntype != "TieSwitch":
            continue
        t_uri = id_to_uri[tid]
        segs = sorted(n for n in adj[tid] if node_types.get(n) == "LineSegment")
        conn_feeders = sorted(eq_id(raw_abox, f) for f in raw_abox.objects(t_uri, PD.connectsFeeder) if isinstance(f, URIRef))
        tie_switches[tid] = {
            "id": tid,
            "label": node_labels[tid],
            "is_closed": baseline.switch_states[tid],
            "segments": segs,
            "feeders": conn_feeders,
            "locked_by": baseline.maintenance_locked_equipment.get(tid),
        }

    protections: dict[str, dict] = {}
    for pid, ntype in sorted(node_types.items()):
        if ntype != "ProtectionDevice":
            continue
        p_uri = id_to_uri[pid]
        target = eq_id(raw_abox, raw_abox.value(p_uri, PD.protects))
        protections[pid] = {"id": pid, "label": node_labels[pid], "protects": target}

    orders: dict[str, dict] = {}
    for oid, ntype in sorted(node_types.items()):
        if ntype != "MaintenanceOrder":
            continue
        o_uri = id_to_uri[oid]
        status = str(raw_abox.value(o_uri, PD.orderStatus))
        target = eq_id(raw_abox, raw_abox.value(o_uri, PD.affectsEquipment))
        orders[oid] = {
            "id": oid,
            "uri_id": local_name(o_uri),
            "label": zh_label(raw_abox, o_uri),
            "status": status,
            "target": target,
        }

    return {
        "policy": reasoner.policy,
        "substations": substations,
        "busbars": busbars,
        "feeder_order": ordered_feeder_ids,
        "feeders": feeders,
        "transformers": transformers,
        "tie_switches": tie_switches,
        "protections": protections,
        "orders": orders,
        "node_types": node_types,
        "node_labels": node_labels,
        "phys_edges": sorted(undirected_phys_edges),
        "switch_states": baseline.switch_states,
    }


def render_abox_mermaid(abox_data: dict) -> str:
    """按馈线拓扑链序输出 Mermaid（避免无向字母序引起的折返排版与超大菱形膨胀）。"""
    lines = ["flowchart LR"]

    for sid, s in sorted(abox_data["substations"].items()):
        lines.append(f'    subgraph SG_{sid}["{s["label"]} ({sid})"]')
        for bid in s["busbars"]:
            lines.append(f'        {bid}["{bid}: 10kV电源母线"]')
        lines.append("    end")

    for fid in abox_data["feeder_order"]:
        f = abox_data["feeders"][fid]
        title = (
            f"{f['label']} ({fid} | 额定{f['rated_kw']:.0f}kW / 聚合{f['derived_kw']:.0f}kW "
            f"= {f['load_rate']*100:.1f}% {f['load_status']})"
        )
        lines.append(f'    subgraph SG_{fid}["{title}"]')
        for nid in f["chain"]:
            nt = abox_data["node_types"][nid]
            if nt in {"CircuitBreaker", "SectionSwitch"}:
                st = "闭合" if abox_data["switch_states"][nid] else "断开"
                role = "断路器" if nt == "CircuitBreaker" else "分段"
                lines.append(f'        {nid}("{nid} [{role}·{st}]")')
            else:
                short_lbl = clean_short_label(nid, abox_data["node_labels"][nid])
                lines.append(f'        {nid}["{nid}: {short_lbl}"]')
        for tid, t in sorted(abox_data["transformers"].items()):
            if t["segment"] in f["chain"]:
                tr_tag = f"{t['load_kw']:.0f}/{t['rated_kw']:.0f}kW {t['load_rate']*100:.1f}% {t['load_status']}"
                lines.append(f'        {tid}["{tid}: {tr_tag}"]')
                for c in t["customers"]:
                    vip_tag = " [一级保电]" if c["is_important"] else ""
                    lines.append(f'        {c["id"]}(["{c["id"]}: {c["label"]} {c["households"]}户{vip_tag}"])')
        lines.append("    end")

    lines.append('    subgraph SG_TIES["跨馈线联络开关 (TieSwitch)"]')
    for tid, ts in sorted(abox_data["tie_switches"].items()):
        st = "闭合" if ts["is_closed"] else "常态断开"
        lock = f" | 闭锁:{ts['locked_by']}" if ts["locked_by"] else " | 可用"
        lines.append(f'        {tid}("{tid} [{st}{lock}]")')
    lines.append("    end")

    lines.append('    subgraph SG_META["二次保护与检修工单"]')
    for pid, p in sorted(abox_data["protections"].items()):
        lines.append(f'        {pid}["{pid}: {p["label"]}"]')
    for oid, o in sorted(abox_data["orders"].items()):
        lock_txt = "当前闭锁" if o["status"] == "Active" else "计划态·未闭锁"
        lines.append(f'        {o["uri_id"]}["{oid} ({o["status"]}, {lock_txt})"]')
    lines.append("    end")

    # 按拓扑流顺序输出物理连接边，确保每条馈线严格从左到右单向伸展（不折返）
    emitted: set[tuple[str, str]] = set()
    lines.append("")
    lines.append(f"    %% 全部 {len(abox_data['phys_edges'])} 条物理连接边 (physicallyConnectedTo，按供电链序排布)")
    for fid in abox_data["feeder_order"]:
        f = abox_data["feeders"][fid]
        if f["busbar"] and f["chain"]:
            pair = tuple(sorted((f["busbar"], f["chain"][0])))
            if pair not in emitted:
                lines.append(f"    {f['busbar']} --- {f['chain'][0]}")
                emitted.add(pair)
        for u, v in f["chain_edges"]:
            pair = tuple(sorted((u, v)))
            if pair not in emitted:
                lines.append(f"    {u} --- {v}")
                emitted.add(pair)
        for tid, t in sorted(abox_data["transformers"].items()):
            if t["segment"] in f["chain"]:
                pair = tuple(sorted((t["segment"], tid)))
                if pair not in emitted:
                    lines.append(f"    {t['segment']} --- {tid}")
                    emitted.add(pair)

    for tid, ts in sorted(abox_data["tie_switches"].items()):
        for seg in ts["segments"]:
            pair = tuple(sorted((seg, tid)))
            if pair not in emitted:
                lines.append(f"    {seg} -.-|联络连接| {tid}")
                emitted.add(pair)

    # 兜底输出任何未覆盖的物理边（确保动态修改拓扑后零漏边）
    for a, b in abox_data["phys_edges"]:
        pair = tuple(sorted((a, b)))
        if pair not in emitted:
            lines.append(f"    {a} --- {b}")
            emitted.add(pair)

    lines.append("")
    lines.append("    %% 供电用户、保护与检修关联")
    for tid, t in sorted(abox_data["transformers"].items()):
        for c in t["customers"]:
            lines.append(f"    {tid} -->|servesCustomer| {c['id']}")
    for pid, p in sorted(abox_data["protections"].items()):
        lines.append(f"    {pid} -.->|protects| {p['protects']}")
    for oid, o in sorted(abox_data["orders"].items()):
        lines.append(f'    {o["uri_id"]} -.->|affectsEquipment| {o["target"]}')

    return "\n".join(lines)


def render_abox_svg(abox_data: dict) -> str:
    """全动态单线配网拓扑 SVG：零实体 ID 硬编码、支持多配变、泳道自适应、无穿模联络路由 + 图例。"""
    feeder_order = abox_data["feeder_order"]
    transformers = abox_data["transformers"]
    tie_switches = abox_data["tie_switches"]
    protections = abox_data["protections"]
    orders = abox_data["orders"]
    policy = abox_data["policy"]

    # 每个线路段挂载的配变列表（支持 1 对 N 多台配变不重叠！）
    seg_transformers: dict[str, list[dict]] = defaultdict(list)
    for tid, t in sorted(transformers.items()):
        seg_transformers[t["segment"]].append(t)

    # 节点尺寸常量
    seg_w, seg_h = 116.0, 40.0
    sw_w, sw_h = 92.0, 40.0
    tr_w = 160.0
    tr_gap = 16.0
    lane_x0 = 232.0
    lane_inner_pad_x = 28.0
    top_channel_gap = 34.0  # 每条泳道上方独立布线槽，避免连线穿过任何泳道标题或角标

    # 动态计算每条馈线泳道坐标、节点 x/y 坐标与泳道高度
    pos: dict[str, tuple[float, float]] = {}
    tr_heights: dict[str, float] = {}
    lane_boxes: dict[str, tuple[float, float, float, float]] = {}
    rail_y_map: dict[str, float] = {}
    feeder_colors: dict[str, tuple[str, str]] = {
        fid: FEEDER_PALETTE[idx % len(FEEDER_PALETTE)] for idx, fid in enumerate(feeder_order)
    }

    cursor_y = 116.0  # 标题 y=36，副标题 y=62，上方外走廊 y=84..104，第一泳道 y=116
    max_lane_right = 0.0

    for fid in feeder_order:
        f = abox_data["feeders"][fid]
        chain = f["chain"]

        # 为主干节点分配动态 x 槽位（多配变线路段自动加宽槽位！）
        slot_widths: list[float] = []
        for nid in chain:
            nt = abox_data["node_types"][nid]
            if nt == "LineSegment":
                k = max(1, len(seg_transformers[nid]))
                slot_w = max(174.0, k * tr_w + (k - 1) * tr_gap + 24.0)
            else:
                slot_w = 136.0
            slot_widths.append(slot_w)

        # 计算该泳道最大配变卡片高度（保证所有卡片严格在泳道框内，留足 22px 下边距）
        max_card_h = 68.0
        for nid in chain:
            for t in seg_transformers[nid]:
                has_vip = any(c["is_important"] for c in t["customers"])
                ch = 84.0 if has_vip else 68.0
                tr_heights[t["id"]] = ch
                max_card_h = max(max_card_h, ch)

        y_top = cursor_y
        y_rail = y_top + 96.0  # 标题 y_top+22，角标 y_rail-46..y_rail-24，间距充裕
        rail_y_map[fid] = y_rail

        cx_cursor = lane_x0 + lane_inner_pad_x
        for nid, sw in zip(chain, slot_widths):
            cx = cx_cursor + sw / 2
            pos[nid] = (cx, y_rail)
            # 若为线路段，把其名下所有配变水平展开挂在正下方
            trs = seg_transformers[nid]
            k = len(trs)
            for idx, t in enumerate(trs):
                tx = cx + (idx - (k - 1) / 2) * (tr_w + tr_gap)
                ty = y_rail + 90.0
                pos[t["id"]] = (tx, ty)
            cx_cursor += sw

        lane_w = max(720.0, (cx_cursor - lane_x0) + lane_inner_pad_x)
        lane_h = (y_rail - y_top) + 90.0 - 24.0 + max_card_h + 24.0
        lane_boxes[fid] = (lane_x0, y_top, lane_w, lane_h)
        max_lane_right = max(max_lane_right, lane_x0 + lane_w)
        cursor_y = y_top + lane_h + top_channel_gap

    # 动态计算变电站外框与母线坐标（严格与所属馈线上下边对齐！）
    sub_boxes: dict[str, tuple[float, float, float, float]] = {}
    for sid, s in sorted(abox_data["substations"].items()):
        sub_feeders = [fid for fid in feeder_order if abox_data["feeders"][fid]["substation"] == sid]
        if not sub_feeders:
            continue
        top_y = min(lane_boxes[fid][1] for fid in sub_feeders)
        bot_y = max(lane_boxes[fid][1] + lane_boxes[fid][3] for fid in sub_feeders)
        sub_boxes[sid] = (32.0, top_y, 174.0, bot_y - top_y)
        bus_list = s["busbars"]
        for b_idx, bid in enumerate(bus_list):
            if len(bus_list) == 1:
                by = sum(rail_y_map[fid] for fid in sub_feeders) / len(sub_feeders)
            else:
                by = top_y + 70.0 + b_idx * 70.0
            pos[bid] = (119.0, by)

    # 动态排布右侧联络开关走廊（完全位于所有馈线泳道右侧，绝不穿模！）
    tie_ids = sorted(tie_switches.keys())
    tie_w, tie_h = 164.0, 58.0
    tie_col_step = 196.0
    bay_start_x = max_lane_right + 115.0

    # 按跨接馈线的垂直距离升序排布联络开关：短跨距在内侧列，长跨距在外侧列 -> 连线零交叉！
    def tie_span(tid: str) -> tuple[float, str]:
        segs = tie_switches[tid]["segments"]
        ys = [pos[s][1] for s in segs if s in pos]
        return (max(ys) - min(ys) if len(ys) >= 2 else 0.0, tid)

    ordered_ties = sorted(tie_ids, key=tie_span)
    for idx, tid in enumerate(ordered_ties):
        ts = tie_switches[tid]
        ys = [pos[s][1] for s in ts["segments"] if s in pos]
        mid_y = sum(ys) / len(ys) if ys else 300.0
        pos[tid] = (bay_start_x + idx * tie_col_step, mid_y)

    # 画布宽高与底部图例栏
    legend_y = cursor_y + 4.0
    legend_h = 62.0
    width = int(max(1380.0, bay_start_x + max(1, len(ordered_ties)) * tie_col_step + 32.0))
    height = int(legend_y + legend_h + 26.0)

    # 识别哪些线路段是所属馈线最右端节点（可直接水平向右引出，无须绕上方走廊）
    rightmost_seg_by_feeder: dict[str, str] = {
        fid: abox_data["feeders"][fid]["chain"][-1]
        for fid in feeder_order
        if abox_data["feeders"][fid]["chain"]
    }
    seg_to_feeder: dict[str, str] = {}
    for fid in feeder_order:
        for nid in abox_data["feeders"][fid]["chain"]:
            seg_to_feeder[nid] = fid

    prot_by_target = {p["protects"]: pid for pid, p in protections.items()}
    order_by_target = {o["target"]: o for o in orders.values()}

    title_text = (
        f"配电网微缩沙盘拓扑图（解析自 ontology/abox_sandbox.ttl："
        f"{len(abox_data['substations'])} 变电站 · {len(feeder_order)} 馈线 · {len(tie_ids)} 联络开关）"
    )
    sub_text = (
        f"馈线负荷均由当前带电下游配变实时动态聚合（非静态双存） | "
        f"工程假设阈值：重载≥{policy.heavy_load_threshold*100:.0f}%、过载>{policy.overload_threshold*100:.0f}%、"
        f"转供安全线≤{policy.transfer_safety_limit*100:.0f}%"
    )

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#fafbfc"/>',
        f'<text data-role="title" x="32" y="36" font-family="Microsoft YaHei, PingFang SC, sans-serif" font-size="21" font-weight="bold" fill="#1a202c">{esc(title_text)}</text>',
        f'<text data-role="subtitle" x="32" y="60" font-family="Microsoft YaHei, PingFang SC, sans-serif" font-size="12.5" fill="#4a5568">{esc(sub_text)}</text>',
    ]

    # 画馈线泳道背景框
    for fid in feeder_order:
        f = abox_data["feeders"][fid]
        bg, stroke = feeder_colors[fid]
        lx, ly, lw, lh = lane_boxes[fid]
        svg.append(
            f'<rect data-lane="{esc(fid)}" x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" '
            f'rx="12" fill="{bg}" fill-opacity="0.55" stroke="{stroke}" stroke-dasharray="6,4" stroke-width="1.4"/>'
        )
        badge = f"{f['label']} ({fid}) | 额定 {f['rated_kw']:.0f} kW | 动态聚合 {f['derived_kw']:.0f} kW ({f['load_rate']*100:.1f}% · {f['load_status']})"
        svg.append(
            f'<text data-lane-title="{esc(fid)}" x="{lx + 16:.1f}" y="{ly + 22:.1f}" '
            f'font-family="Microsoft YaHei, sans-serif" font-size="12.5" font-weight="bold" fill="{stroke}">{esc(badge)}</text>'
        )

    # 画变电站外框
    for sid, (sx, sy, sw_b, sh_b) in sorted(sub_boxes.items()):
        s = abox_data["substations"][sid]
        svg.append(
            f'<rect data-substation="{esc(sid)}" x="{sx:.1f}" y="{sy:.1f}" width="{sw_b:.1f}" height="{sh_b:.1f}" '
            f'rx="12" fill="#ebf8ff" stroke="#2b6cb0" stroke-width="1.5"/>'
        )
        svg.append(
            f'<text x="{sx + 14:.1f}" y="{sy + 23:.1f}" font-family="Microsoft YaHei, sans-serif" font-size="13" font-weight="bold" fill="#2b6cb0">{esc(s["label"])}</text>'
        )
        svg.append(
            f'<text x="{sx + 14:.1f}" y="{sy + 41:.1f}" font-family="Consolas, monospace" font-size="11" fill="#4a5568">{esc(sid)} ({s["voltage_kv"]:.0f}kV)</text>'
        )

    # 为每个泳道顶部布线槽分配轨道号，防止多条内段联络线重叠
    gutter_track_count: dict[str, int] = defaultdict(int)

    # 画全部物理连接边
    for a, b in abox_data["phys_edges"]:
        x1, y1 = pos[a]
        x2, y2 = pos[b]
        na, nb = abox_data["node_types"].get(a), abox_data["node_types"].get(b)
        is_tie_edge = na == "TieSwitch" or nb == "TieSwitch"

        if is_tie_edge:
            tie_id = a if na == "TieSwitch" else b
            seg_id = b if tie_id == a else a
            tx, ty = pos[tie_id]
            ox, oy = pos[seg_id]
            fid = seg_to_feeder[seg_id]
            is_locked = tie_switches[tie_id]["locked_by"] is not None
            stroke_c = "#c53030" if is_locked else "#d69e2e"
            # 判断是进联络开关顶部还是底部
            entry_y = ty - tie_h / 2 if oy < ty else ty + tie_h / 2

            if seg_id == rightmost_seg_by_feeder.get(fid):
                # 馈线最末端线路段：直接水平向右引出至联络开关列，绝不穿模
                path_d = f"M {ox + seg_w / 2:.1f} {oy:.1f} L {tx:.1f} {oy:.1f} L {tx:.1f} {entry_y:.1f}"
            else:
                # 馈线中段线路段：从右侧与下一节点之间的空白间隙垂直上行至泳道外顶槽，再向右直达联络开关外侧列
                chain = abox_data["feeders"][fid]["chain"]
                s_idx = chain.index(seg_id)
                nxt_id = chain[s_idx + 1]
                nx = pos[nxt_id][0]
                nxt_half = (sw_w / 2) if abox_data["node_types"][nxt_id] != "LineSegment" else (seg_w / 2)
                # 通道 x 取在线路段/角标右缘与下一节点左缘的空白中点
                badge_right = ox + (78.0 if seg_id in order_by_target else seg_w / 2)
                gap_left = max(ox + seg_w / 2 + 8.0, badge_right + 8.0)
                gap_right = nx - nxt_half - 8.0
                riser_x = (gap_left + gap_right) / 2 if gap_left < gap_right else ox + seg_w / 2 + 12.0

                track = gutter_track_count[fid]
                gutter_track_count[fid] += 1
                lane_top_y = lane_boxes[fid][1]
                gutter_y = lane_top_y - 16.0 - track * 10.0

                # 从线路段右上角出发 -> 水平进空白间隙 -> 垂直上行至顶槽 -> 水平向右至联络开关列 -> 垂直入联络开关
                path_d = (
                    f"M {ox + seg_w / 2:.1f} {oy - 10:.1f} "
                    f"L {riser_x:.1f} {oy - 10:.1f} "
                    f"L {riser_x:.1f} {gutter_y:.1f} "
                    f"L {tx:.1f} {gutter_y:.1f} "
                    f"L {tx:.1f} {entry_y:.1f}"
                )

            svg.append(
                f'<path d="{path_d}" fill="none" stroke="{stroke_c}" stroke-width="2.4" stroke-dasharray="7,5" '
                f'data-phys-edge="{esc(a)}--{esc(b)}" data-tie-wire="{esc(tie_id)}"/>'
            )
        elif na == "Busbar" or nb == "Busbar":
            bx, by = pos[a] if na == "Busbar" else pos[b]
            cx, cy = pos[b] if na == "Busbar" else pos[a]
            mid_x = 212.0
            svg.append(
                f'<path d="M {bx + 62:.1f} {by:.1f} L {mid_x:.1f} {by:.1f} L {mid_x:.1f} {cy:.1f} L {cx - sw_w / 2:.1f} {cy:.1f}" '
                f'fill="none" stroke="#2b6cb0" stroke-width="2.4" data-phys-edge="{esc(a)}--{esc(b)}"/>'
            )
        elif na == "DistributionTransformer" or nb == "DistributionTransformer":
            tr_id = a if na == "DistributionTransformer" else b
            seg_id = b if tr_id == a else a
            sx, sy = pos[seg_id]
            tx, ty = pos[tr_id]
            mid_y = sy + 44.0
            svg.append(
                f'<path d="M {sx:.1f} {sy + seg_h / 2:.1f} L {sx:.1f} {mid_y:.1f} L {tx:.1f} {mid_y:.1f} L {tx:.1f} {ty - 24:.1f}" '
                f'fill="none" stroke="#4a5568" stroke-width="1.8" data-phys-edge="{esc(a)}--{esc(b)}"/>'
            )
        else:
            svg.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#2d3748" stroke-width="2.3" data-phys-edge="{esc(a)}--{esc(b)}"/>'
            )

    # 画母线节点
    for bid in sorted(abox_data["busbars"].keys()):
        cx, cy = pos[bid]
        svg.append(
            f'<g data-node="{esc(bid)}">'
            f'<rect x="{cx - 62:.1f}" y="{cy - 22:.1f}" width="124" height="44" rx="6" fill="#2b6cb0" stroke="#1a365d" stroke-width="2"/>'
            f'<text x="{cx:.1f}" y="{cy - 3:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="12" font-weight="bold" fill="#ffffff">{esc(bid)}</text>'
            f'<text x="{cx:.1f}" y="{cy + 13:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10.5" fill="#e2e8f0">10kV 电源母线</text>'
            "</g>"
        )

    # 画馈线主干节点、保护角标与计划检修角标
    for fid in feeder_order:
        for nid in abox_data["feeders"][fid]["chain"]:
            cx, cy = pos[nid]
            nt = abox_data["node_types"][nid]
            if nt in {"CircuitBreaker", "SectionSwitch"}:
                fill_c = "#2f855a" if nt == "CircuitBreaker" else "#3182ce"
                st_txt = "闭合" if abox_data["switch_states"][nid] else "断开"
                svg.append(
                    f'<g data-node="{esc(nid)}" data-parent-lane="{esc(fid)}">'
                    f'<rect x="{cx - sw_w / 2:.1f}" y="{cy - sw_h / 2:.1f}" width="{sw_w:.1f}" height="{sw_h:.1f}" rx="20" fill="{fill_c}" stroke="#1a202c" stroke-width="1.6"/>'
                    f'<text x="{cx:.1f}" y="{cy - 2:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="12" font-weight="bold" fill="#ffffff">{esc(nid)}</text>'
                    f'<text x="{cx:.1f}" y="{cy + 13:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10" fill="#edf2f7">{esc("断路器" if nt == "CircuitBreaker" else "分段开关")}·{st_txt}</text>'
                    "</g>"
                )
            else:
                svg.append(
                    f'<g data-node="{esc(nid)}" data-parent-lane="{esc(fid)}">'
                    f'<rect x="{cx - seg_w / 2:.1f}" y="{cy - seg_h / 2:.1f}" width="{seg_w:.1f}" height="{seg_h:.1f}" rx="6" fill="#ffffff" stroke="#2d3748" stroke-width="2"/>'
                    f'<text x="{cx:.1f}" y="{cy - 2:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="12" font-weight="bold" fill="#1a202c">{esc(nid)}</text>'
                    f'<text x="{cx:.1f}" y="{cy + 13:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10" fill="#4a5568">{esc(clean_short_label(nid, abox_data["node_labels"][nid]))}</text>'
                    "</g>"
                )
            if nid in prot_by_target:
                pid = prot_by_target[nid]
                svg.append(
                    f'<g data-node="{esc(pid)}" data-parent-lane="{esc(fid)}">'
                    f'<rect x="{cx - 44:.1f}" y="{cy - 48:.1f}" width="88" height="20" rx="4" fill="#edf2f7" stroke="#718096" stroke-width="1"/>'
                    f'<text x="{cx:.1f}" y="{cy - 34:.1f}" text-anchor="middle" font-family="Consolas, sans-serif" font-size="10" fill="#2d3748">🛡 {esc(pid)}</text>'
                    "</g>"
                )
            if nid in order_by_target:
                o = order_by_target[nid]
                badge_txt = f"{o['id']} ({o['status']}·{'闭锁' if o['status'] == 'Active' else '未闭锁'})"
                svg.append(
                    f'<g data-node="{esc(o["id"])}" data-parent-lane="{esc(fid)}">'
                    f'<rect x="{cx - 76:.1f}" y="{cy - 50:.1f}" width="152" height="22" rx="4" fill="#fefcbf" stroke="#b7791f" stroke-width="1.3"/>'
                    f'<text x="{cx:.1f}" y="{cy - 35:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10.5" font-weight="bold" fill="#744210">{esc(badge_txt)}</text>'
                    "</g>"
                )

    # 画配变与用户卡片
    for tid, t in sorted(transformers.items()):
        cx, cy = pos[tid]
        fid = seg_to_feeder[t["segment"]]
        is_ov = t["load_status"] == "Overloaded"
        border = "#c53030" if is_ov else "#4a5568"
        bg_tr = "#fff5f5" if is_ov else "#ffffff"
        has_vip = any(c["is_important"] for c in t["customers"])
        card_h = tr_heights[tid]
        svg.append(
            f'<g data-node="{esc(tid)}" data-parent-lane="{esc(fid)}">'
            f'<rect x="{cx - tr_w / 2:.1f}" y="{cy - 24:.1f}" width="{tr_w:.1f}" height="{card_h:.1f}" rx="8" fill="{bg_tr}" stroke="{border}" stroke-width="{2.2 if is_ov else 1.5}"/>'
            f'<text x="{cx:.1f}" y="{cy - 6:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="11.5" font-weight="bold" fill="{border if is_ov else "#1a202c"}">{esc(tid)} ({t["load_kw"]:.0f}/{t["rated_kw"]:.0f}kW)</text>'
            f'<text x="{cx:.1f}" y="{cy + 11:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10.5" fill="{border if is_ov else "#4a5568"}">负载率 {t["load_rate"]*100:.1f}% · {t["load_status"]}</text>'
            f'<text x="{cx:.1f}" y="{cy + 28:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10.5" fill="#2d3748">共 {t["total_households"]} 户</text>'
        )
        if has_vip:
            vip = next(c for c in t["customers"] if c["is_important"])
            svg.append(
                f'<rect x="{cx - 72:.1f}" y="{cy + 35:.1f}" width="144" height="19" rx="4" fill="#fed7d7" stroke="#c53030" stroke-width="1"/>'
                f'<text x="{cx:.1f}" y="{cy + 48:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10" font-weight="bold" fill="#9b2c2c">★ 一级保电: {esc(vip["label"])}</text>'
            )
        svg.append("</g>")

    # 画联络开关
    for tid in ordered_ties:
        ts = tie_switches[tid]
        cx, cy = pos[tid]
        is_locked = ts["locked_by"] is not None
        stroke_c = "#c53030" if is_locked else "#b7791f"
        bg_c = "#fed7d7" if is_locked else "#fefcbf"
        st_txt = "闭合" if ts["is_closed"] else "常态断开"
        svg.append(
            f'<g data-node="{esc(tid)}">'
            f'<rect x="{cx - tie_w / 2:.1f}" y="{cy - tie_h / 2:.1f}" width="{tie_w:.1f}" height="{tie_h:.1f}" rx="10" fill="{bg_c}" stroke="{stroke_c}" stroke-width="2.2"/>'
            f'<text x="{cx:.1f}" y="{cy - 9:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="12" font-weight="bold" fill="#1a202c">{esc(tid)} (联络·{st_txt})</text>'
            f'<text x="{cx:.1f}" y="{cy + 8:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10.5" fill="#2d3748">{" ↔ ".join(ts["segments"])}</text>'
            f'<text x="{cx:.1f}" y="{cy + 22:.1f}" text-anchor="middle" font-family="Microsoft YaHei, sans-serif" font-size="10" font-weight="bold" fill="{stroke_c}">{"🔒 " + ts["locked_by"] + " (Active闭锁)" if is_locked else "✓ 当前可用转供通道"}</text>'
            "</g>"
        )

    # 底部清晰图例栏
    svg.append(
        f'<rect data-role="legend" x="32" y="{legend_y:.1f}" width="{width - 64:.1f}" height="{legend_h:.1f}" rx="8" fill="#edf2f7" stroke="#cbd5e0" stroke-width="1.2"/>'
    )
    svg.append(
        f'<text x="48" y="{legend_y + 23:.1f}" font-family="Microsoft YaHei, sans-serif" font-size="12" font-weight="bold" fill="#2d3748">图例说明：</text>'
    )
    legend_items = [
        ("#2b6cb0", "电源母线", 125),
        ("#2f855a", "出线断路器(闭合)", 220),
        ("#3182ce", "分段开关(闭合)", 355),
        ("#ffffff", "10kV线路段/正常配变", 480),
        ("#fff5f5", "过载设备(>100%)", 645),
        ("#fefcbf", "可用联络/Planned计划工单", 790),
        ("#fed7d7", "Active闭锁/一级保电", 995),
    ]
    for color, lbl, lx in legend_items:
        stroke_i = "#c53030" if "过载" in lbl or "闭锁" in lbl else "#4a5568"
        svg.append(
            f'<rect x="{lx}" y="{legend_y + 12:.1f}" width="14" height="14" rx="3" fill="{color}" stroke="{stroke_i}" stroke-width="1.3"/>'
        )
        svg.append(
            f'<text x="{lx + 20}" y="{legend_y + 23:.1f}" font-family="Microsoft YaHei, sans-serif" font-size="11.5" fill="#2d3748">{esc(lbl)}</text>'
        )
    svg.append(
        f'<text x="48" y="{legend_y + 47:.1f}" font-family="Microsoft YaHei, sans-serif" font-size="11.5" fill="#4a5568">'
        '线型与角标：实线 = 常态闭合物理主干连接；黄虚线 = 可用联络通道（常态断开）；红虚线 = 当前受 Active 检修闭锁联络通道；🛡 = 继电保护装置；★ = 一级保电用户'
        "</text>"
    )

    svg.append("</svg>")
    return "\n".join(svg)


# ==============================================================================
# 三、增强版自动一致性 + 几何碰撞 + 连线穿模校验
# ==============================================================================
def _segments_from_orthogonal_path(d: str) -> list[tuple[float, float, float, float]]:
    pts = [(float(x), float(y)) for x, y in re.findall(r"[ML]\s*([0-9.\-]+)\s+([0-9.\-]+)", d)]
    return [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]


def _segment_intersects_rect(
    x1: float, y1: float, x2: float, y2: float, rx1: float, ry1: float, rx2: float, ry2: float
) -> bool:
    """检查水平/垂直线段是否穿过矩形内部（忽略刚好落在边界上的端点）。"""
    eps = 1.0
    if abs(x1 - x2) < 1e-6:  # 垂直线段
        x = x1
        ymin, ymax = min(y1, y2), max(y1, y2)
        return (rx1 + eps < x < rx2 - eps) and (ymax > ry1 + eps and ymin < ry2 - eps)
    if abs(y1 - y2) < 1e-6:  # 水平线段
        y = y1
        xmin, xmax = min(x1, x2), max(x1, x2)
        return (ry1 + eps < y < ry2 - eps) and (xmax > rx1 + eps and xmin < rx2 - eps)
    return False


def verify_generated_outputs(
    tbox_data: dict,
    abox_data: dict,
    tbox_mmd: str,
    tbox_svg: str,
    abox_mmd: str,
    abox_svg: str,
) -> list[str]:
    report: list[str] = []

    # 1. TBox 类、继承边、对象属性核对
    expected_classes = set(tbox_data["classes"].keys())
    svg_classes = set(re.findall(r'data-class="([^"]+)"', tbox_svg))
    assert svg_classes == expected_classes, f"TBox SVG 类集合不一致: 漏={expected_classes - svg_classes}, 多={svg_classes - expected_classes}"
    mmd_missing_cls = {c for c in expected_classes if f'{c}["{c}:' not in tbox_mmd}
    assert not mmd_missing_cls, f"TBox Mermaid 遗漏类: {mmd_missing_cls}"

    expected_sub_edges = set(tbox_data["sub_edges"])
    svg_sub_edges = set(
        re.findall(r'data-edge="subClassOf" data-source="([^"]+)" data-target="([^"]+)"', tbox_svg)
    )
    assert svg_sub_edges == expected_sub_edges, f"TBox SVG 继承边不一致"
    for p, c in expected_sub_edges:
        assert f"{p} -->|subClassOf| {c}" in tbox_mmd, f"TBox Mermaid 缺少继承边 {p} -> {c}"

    expected_props = {p["id"] for p in tbox_data["shown_props"]}
    svg_props = set(re.findall(r'data-prop="([^"]+)"', tbox_svg))
    assert svg_props == expected_props, f"TBox SVG 对象属性不一致: 漏={expected_props - svg_props}, 多={svg_props - expected_props}"
    for pid in expected_props:
        assert pid in tbox_mmd, f"TBox Mermaid 缺少对象属性 {pid}"

    report.append(
        f"TBox 核对通过：{len(expected_classes)}/{len(expected_classes)} 个核心类、"
        f"{len(expected_sub_edges)}/{len(expected_sub_edges)} 条继承边、"
        f"共 {len(tbox_data['raw_obj_props'])} 条对象属性（{len(expected_props)} 条主属性全量呈现，"
        f"{len(tbox_data['inverse_targets'])} 条逆属性标注 inv，{len(tbox_data['merged_sub_props'])} 条子属性并入父属性）"
    )

    # 2. ABox 物理连接边与实例核对
    expected_phys = {tuple(sorted(e)) for e in abox_data["phys_edges"]}
    svg_phys = {
        tuple(sorted(pair.split("--", 1)))
        for pair in re.findall(r'data-phys-edge="([^"]+)"', abox_svg)
    }
    assert svg_phys == expected_phys, f"ABox SVG 物理连接边不一致: 漏={expected_phys - svg_phys}, 多={svg_phys - expected_phys}"

    mmd_phys: set[tuple[str, str]] = set()
    for line in abox_mmd.splitlines():
        m1 = re.match(r"^\s*([A-Za-z0-9_\-]+)\s+---\s+([A-Za-z0-9_\-]+)\s*$", line)
        m2 = re.match(r"^\s*([A-Za-z0-9_\-]+)\s+-\.-\|联络连接\|\s+([A-Za-z0-9_\-]+)\s*$", line)
        m = m1 or m2
        if m:
            mmd_phys.add(tuple(sorted((m.group(1), m.group(2)))))
    assert mmd_phys == expected_phys, f"ABox Mermaid 物理连接边不一致: 漏={expected_phys - mmd_phys}, 多={mmd_phys - expected_phys}"

    all_customers = {c["id"] for t in abox_data["transformers"].values() for c in t["customers"]}
    for cid in all_customers:
        assert f"{cid}([" in abox_mmd, f"ABox Mermaid 遗漏用户节点 {cid}"

    seg_count = sum(1 for nt in abox_data["node_types"].values() if nt == "LineSegment")
    report.append(
        f"ABox 核对通过：{len(abox_data['feeders'])} 条馈线、{len(abox_data['tie_switches'])} 个联络开关、"
        f"{seg_count} 条线路段、{len(abox_data['transformers'])} 台配变、{len(all_customers)} 组用户、"
        f"{len(abox_data['protections'])} 台保护、{len(abox_data['orders'])} 张工单及 "
        f"{len(expected_phys)}/{len(expected_phys)} 条物理连接边在 Mermaid 与 SVG 中精确匹配"
    )

    # 3. 增强版 SVG 几何核对：合法 XML + 节点不重叠 + 标题不碰域框 + 配变严格在泳道内 + 联络线零穿模
    # 3a. TBox SVG 校验
    t_root = ET.fromstring(tbox_svg)
    tw, th = float(t_root.attrib["width"]), float(t_root.attrib["height"])
    t_nodes = []
    t_domain_boxes = []
    for elem in t_root.iter():
        if "data-domain-box" in elem.attrib:
            bx, by, bw, bh = (
                float(elem.attrib["x"]),
                float(elem.attrib["y"]),
                float(elem.attrib["width"]),
                float(elem.attrib["height"]),
            )
            t_domain_boxes.append((elem.attrib["data-domain-box"], bx, by, bx + bw, by + bh))
        if "data-class" in elem.attrib:
            rect = next(c for c in elem if c.tag.endswith("rect"))
            rx, ry, rw, rh = (
                float(rect.attrib["x"]),
                float(rect.attrib["y"]),
                float(rect.attrib["width"]),
                float(rect.attrib["height"]),
            )
            assert 0 <= rx and rx + rw <= tw and 0 <= ry and ry + rh <= th
            t_nodes.append((elem.attrib["data-class"], rx, ry, rx + rw, ry + rh))

    # 检查副标题文字底部 (y=64+4=68) 与全部域外框顶部保持清晰间距，且汇总文字不超出右边界
    for dname, _, by, _, _ in t_domain_boxes:
        assert by >= 82.0, f"tbox_ontology.svg 域框 {dname} (y={by}) 距副标题过近或重叠"
    for elem in t_root.iter():
        if "data-dp-text" in elem.attrib:
            tx = float(elem.attrib["x"])
            fs = float(elem.attrib.get("font-size", "11"))
            est_w = estimate_text_width(elem.text or "", fs)
            assert tx + est_w <= tw - 36.0, f"tbox_ontology.svg 底部汇总文字溢出右边界: {elem.text}"
    for i in range(len(t_nodes)):
        for j in range(i + 1, len(t_nodes)):
            n1, x1, y1, x2, y2 = t_nodes[i]
            n2, a1, b1, a2, b2 = t_nodes[j]
            assert x2 <= a1 or a2 <= x1 or y2 <= b1 or b2 <= y1, f"tbox_ontology.svg 节点重叠: {n1} 与 {n2}"

    # 3b. ABox SVG 校验（含泳道内嵌 + 联络线零穿模）
    a_root = ET.fromstring(abox_svg)
    aw, ah = float(a_root.attrib["width"]), float(a_root.attrib["height"])
    a_nodes: dict[str, tuple[float, float, float, float]] = {}
    a_lanes: dict[str, tuple[float, float, float, float]] = {}
    a_titles: list[tuple[str, float, float, float, float]] = []

    for elem in a_root.iter():
        if "data-lane" in elem.attrib:
            lx, ly, lw, lh = (
                float(elem.attrib["x"]),
                float(elem.attrib["y"]),
                float(elem.attrib["width"]),
                float(elem.attrib["height"]),
            )
            a_lanes[elem.attrib["data-lane"]] = (lx, ly, lx + lw, ly + lh)
        if "data-lane-title" in elem.attrib:
            tx = float(elem.attrib["x"])
            ty = float(elem.attrib["y"])
            fs = float(elem.attrib.get("font-size", "12.5"))
            est_w = estimate_text_width(elem.text or "", fs)
            a_titles.append((elem.attrib["data-lane-title"], tx, ty - fs, tx + est_w, ty + 4.0))
        if "data-node" in elem.attrib:
            nid = elem.attrib["data-node"]
            rect = next(c for c in elem if c.tag.endswith("rect"))
            rx, ry, rw, rh = (
                float(rect.attrib["x"]),
                float(rect.attrib["y"]),
                float(rect.attrib["width"]),
                float(rect.attrib["height"]),
            )
            assert 0 <= rx and rx + rw <= aw and 0 <= ry and ry + rh <= ah, f"abox_topology.svg 节点 {nid} 越界"
            a_nodes[nid] = (rx, ry, rx + rw, ry + rh)
            parent_lane = elem.attrib.get("data-parent-lane")
            if parent_lane and parent_lane in a_lanes:
                lx1, ly1, lx2, ly2 = a_lanes[parent_lane]
                assert lx1 <= rx and rx + rw <= lx2 and ly1 <= ry and ry + rh <= ly2, (
                    f"abox_topology.svg 节点 {nid} ({rx},{ry},{rx+rw},{ry+rh}) 超出泳道 {parent_lane} ({lx1},{ly1},{lx2},{ly2})"
                )

    node_items = list(a_nodes.items())
    for i in range(len(node_items)):
        for j in range(i + 1, len(node_items)):
            n1, (x1, y1, x2, y2) = node_items[i]
            n2, (a1, b1, a2, b2) = node_items[j]
            assert x2 <= a1 or a2 <= x1 or y2 <= b1 or b2 <= y1, f"abox_topology.svg 节点重叠: {n1} 与 {n2}"

    # 检查联络开关连线是否穿过任何节点/角标/泳道标题
    for elem in a_root.iter():
        if "data-tie-wire" in elem.attrib:
            edge_pair = elem.attrib["data-phys-edge"].split("--", 1)
            segs = _segments_from_orthogonal_path(elem.attrib["d"])
            for x1, y1, x2, y2 in segs:
                for nid, (rx1, ry1, rx2, ry2) in a_nodes.items():
                    if nid in edge_pair:
                        continue
                    assert not _segment_intersects_rect(x1, y1, x2, y2, rx1, ry1, rx2, ry2), (
                        f"abox_topology.svg 联络线 {edge_pair} 穿过节点/角标 {nid}"
                    )
                for tname, tx1, ty1, tx2, ty2 in a_titles:
                    assert not _segment_intersects_rect(x1, y1, x2, y2, tx1, ty1, tx2, ty2), (
                        f"abox_topology.svg 联络线 {edge_pair} 穿过泳道标题 {tname}"
                    )

    report.append(
        "SVG 几何与穿模核对通过：两张 SVG 均为合法 XML、画布内零节点重叠、副标题无碰撞、"
        "所有配变严格位于所属馈线泳道内、所有联络连线零穿模"
    )
    return report


def write_markdown(tbox_data: dict, abox_data: dict, tbox_mmd: str, abox_mmd: str, checks: list[str]) -> str:
    cls_rows = []
    for cid, info in sorted(tbox_data["classes"].items(), key=lambda x: (x[1]["root"], x[1]["parent"] or "", x[0])):
        parent = info["parent"] or "owl:Thing"
        cls_rows.append(f"| `{cid}` | {info['label']} | `{parent}` | {info['cim']} |")

    feeder_rows = []
    for fid in abox_data["feeder_order"]:
        f = abox_data["feeders"][fid]
        feeder_rows.append(
            f"| `{fid}` | {f['label']} | `{f['substation']}` | {f['rated_kw']:.0f} kW | {f['derived_kw']:.0f} kW ({f['load_rate']*100:.1f}%) | `{f['load_status']}` |"
        )

    cls_cnt = len(tbox_data["classes"])
    feeder_cnt = len(abox_data["feeders"])
    tie_cnt = len(abox_data["tie_switches"])

    return f"""# 配电网本体与沙盘拓扑可视化

> 本文档及对应 SVG 矢量图均由 [generate_visualizations.py](../scripts/generate_visualizations.py) 动态解析 [tbox.ttl](../ontology/tbox.ttl) 与 [abox_sandbox.ttl](../ontology/abox_sandbox.ttl) 生成（馈线负荷只读调用推理引擎实算），支持本体类、设备 ID 与负荷变更自动同步。

## 自动一致性与几何核对结果

{chr(10).join(f'- {line}' for line in checks)}

---

## 一、TBox 本体模型图（{cls_cnt} 个核心类继承与对象属性关系）

- 矢量图文件：[tbox_ontology.svg](./diagrams/tbox_ontology.svg)
- 属性统计口径：`tbox.ttl` 共定义 {len(tbox_data['raw_obj_props'])} 条对象属性（其中 {len(tbox_data['inverse_targets'])} 条纯逆属性在图中以 `inv:` 标注、{len(tbox_data['merged_sub_props'])} 条子属性并入父属性展示，图中完整呈现其余 {len(tbox_data['shown_props'])} 条主对象属性；Mermaid 图中同源同宿的平行属性合并为单边标注以适配 Mermaid 11 渲染）。

```mermaid
{tbox_mmd}
```

### {cls_cnt} 个核心类与 IEC CIM 映射对照表（提取自 `ontology/tbox.ttl`）

| 类名 | 中文标签 | 父类 | CIM 映射说明 |
| --- | --- | --- | --- |
{chr(10).join(cls_rows)}

---

## 二、ABox 沙盘配网拓扑图（{feeder_cnt} 条馈线、开关与 {tie_cnt} 个联络开关连接）

- 矢量图文件：[abox_topology.svg](./diagrams/abox_topology.svg)

```mermaid
{abox_mmd}
```

### {feeder_cnt} 条馈线基线动态聚合负荷（只读调用推理引擎实算，非静态双存）

| 馈线 ID | 名称 | 所属变电站 | 额定容量 | 基线动态聚合负荷（负载率） | 运行状态 |
| --- | --- | --- | --- | --- | --- |
{chr(10).join(feeder_rows)}
"""


def generate_all(
    tbox_path: Path = TBOX_PATH,
    abox_path: Path = ABOX_PATH,
    docs_dir: Path = DOCS_DIR,
    quiet: bool = False,
) -> list[str]:
    diagrams_dir = docs_dir / "diagrams"
    docs_dir.mkdir(parents=True, exist_ok=True)
    diagrams_dir.mkdir(parents=True, exist_ok=True)

    reasoner = GridOntologyReasoner(tbox_path, abox_path)
    tbox_data = extract_tbox(reasoner.tbox_graph)
    abox_data = extract_abox(reasoner)

    tbox_mmd = render_tbox_mermaid(tbox_data)
    tbox_svg = render_tbox_svg(tbox_data)
    abox_mmd = render_abox_mermaid(abox_data)
    abox_svg = render_abox_svg(abox_data)

    checks = verify_generated_outputs(tbox_data, abox_data, tbox_mmd, tbox_svg, abox_mmd, abox_svg)

    (diagrams_dir / "tbox_ontology.svg").write_text(tbox_svg, encoding="utf-8")
    (diagrams_dir / "abox_topology.svg").write_text(abox_svg, encoding="utf-8")
    md_content = write_markdown(tbox_data, abox_data, tbox_mmd, abox_mmd, checks)
    (docs_dir / "ontology_visualization.md").write_text(md_content, encoding="utf-8")

    if not quiet:
        print("静态可视化自动生成完成：")
        print(f"  - {diagrams_dir / 'tbox_ontology.svg'}")
        print(f"  - {diagrams_dir / 'abox_topology.svg'}")
        print(f"  - {docs_dir / 'ontology_visualization.md'}")
        print("\n自动核对结论：")
        for line in checks:
            print(f"  [PASS] {line}")
    return checks


def main() -> int:
    if hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    generate_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
