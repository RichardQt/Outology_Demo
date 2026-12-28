import type { StylesheetCSS } from 'cytoscape'

/**
 * ABox 配网拓扑样式表（严格对齐全站 Light Slate 语义色板与高亮优先级）：
 * 变电站 #1D4ED8 | 正常带电 #059669 | 普通用户 #0284C7 | VIP 重要用户 #E11D48
 * 重载/嫌疑/计划 #D97706 | 过载/VIP告警/故障 #DC2626 | 失电 #64748B | 转供/反转 #2563EB | Active 闭锁 #7C3AED
 */
export const ABOX_STYLESHEET: StylesheetCSS[] = [
  // 1. 馈线 Compound 容器
  {
    selector: 'node.feeder-container',
    css: {
      'background-color': '#ffffff',
      'background-opacity': 0.86,
      'border-width': 1.25,
      'border-style': 'solid',
      'border-color': '#cbd5e1',
      shape: 'round-rectangle',
      padding: '18px',
      label: 'data(label)',
      'text-valign': 'top',
      'text-halign': 'center',
      'text-margin-x': 0,
      'text-margin-y': -6,
      'font-size': 13.5,
      'font-weight': 600,
      color: '#1e293b',
      'text-background-opacity': 0,
    },
  },
  {
    selector: 'node.feeder-normal',
    css: {
      'border-color': '#34d399',
      'border-width': 1.6,
      'background-color': '#ecfdf5',
      'background-opacity': 0.65,
      color: '#065f46',
    },
  },
  {
    selector: 'node.feeder-heavyload',
    css: {
      'border-color': '#d97706',
      'border-width': 1.75,
      'background-color': '#fffbeb',
      'background-opacity': 0.55,
      color: '#92400e',
    },
  },
  {
    selector: 'node.feeder-overloaded',
    css: {
      'border-color': '#dc2626',
      'border-width': 1.75,
      'background-color': '#fef2f2',
      'background-opacity': 0.5,
      color: '#991b1b',
    },
  },

  // 2. 通用设备节点
  {
    selector: 'node[node_type != "Feeder"]',
    css: {
      label: 'data(label)',
      'font-size': 13,
      'font-weight': 600,
      'font-family': '"JetBrains Mono", "Cascadia Code", ui-monospace, Consolas, "PingFang SC", "Microsoft YaHei", sans-serif',
      color: '#0f172a',
      'text-valign': 'bottom',
      'text-halign': 'center',
      'text-margin-y': 5,
      'text-wrap': 'wrap',
      'text-max-width': '180px',
      'text-background-opacity': 0,
      'background-color': '#ffffff',
      'border-width': 2.2,
      'border-color': '#059669',
      width: 38,
      height: 38,
      'overlay-padding': 4,
    },
  },

  // 3. 节点几何形态区分
  {
    selector: 'node.type-Substation',
    css: {
      shape: 'round-rectangle',
      width: 164,
      height: 68,
      'background-color': '#eff6ff',
      'border-width': 2.8,
      'border-color': '#1d4ed8',
      'text-valign': 'center',
      'text-halign': 'center',
      'text-margin-y': 0,
      'text-max-width': '152px',
      'text-background-opacity': 0,
      'font-size': 12.5,
      'line-height': 1.32,
      color: '#1e3a8a',
    },
  },
  {
    selector: 'node.type-Busbar',
    css: {
      shape: 'round-rectangle',
      width: 44,
      height: 54,
      'background-color': '#ecfdf5',
      'border-width': 2.5,
      'border-color': '#059669',
    },
  },
  {
    selector: 'node.type-CircuitBreaker',
    css: {
      shape: 'rectangle',
      width: 34,
      height: 34,
      'background-color': '#ffffff',
    },
  },
  {
    selector: 'node.type-SectionSwitch',
    css: {
      shape: 'diamond',
      width: 38,
      height: 38,
      'background-color': '#ffffff',
    },
  },
  {
    selector: 'node.type-TieSwitch',
    css: {
      shape: 'diamond',
      width: 42,
      height: 42,
      'background-color': '#f8fafc',
      'border-color': '#64748b',
      'border-style': 'dashed',
    },
  },
  {
    selector: 'node.type-LineSegment',
    css: {
      shape: 'round-rectangle',
      width: 72,
      height: 26,
      'background-color': '#ecfdf5',
    },
  },
  {
    selector: 'node.type-DistributionTransformer',
    css: {
      shape: 'ellipse',
      width: 42,
      height: 42,
      'background-color': '#ffffff',
      'font-size': 12,
      'line-height': 1.24,
      'text-max-width': '164px',
    },
  },
  {
    selector: 'node.type-OrdinaryCustomer',
    css: {
      shape: 'round-rectangle',
      width: 158,
      height: 48,
      'background-color': '#f0f9ff',
      'border-color': '#0284c7',
      'border-width': 1.8,
      'text-valign': 'center',
      'text-halign': 'center',
      'text-margin-y': 0,
      'text-max-width': '146px',
      'text-background-opacity': 0,
      'font-size': 11.5,
      'font-weight': 600,
      'line-height': 1.3,
      color: '#075985',
    },
  },
  {
    selector: 'node.type-ImportantCustomer',
    css: {
      shape: 'round-rectangle',
      width: 196,
      height: 56,
      'background-color': '#fff1f2',
      'border-color': '#e11d48',
      'border-width': 2.6,
      'text-valign': 'center',
      'text-halign': 'center',
      'text-margin-y': 0,
      'text-max-width': '182px',
      'text-background-opacity': 0,
      'font-size': 11.5,
      'font-weight': 700,
      'line-height': 1.32,
      color: '#9f1239',
    },
  },
  {
    selector: 'node.type-ProtectionDevice',
    css: {
      shape: 'round-hexagon',
      width: 24,
      height: 24,
      'font-size': 11,
      'font-weight': 500,
      'text-valign': 'top',
      'text-margin-y': -3,
      'background-color': '#f8fafc',
      'border-color': '#94a3b8',
      'border-width': 1.5,
      color: '#475569',
    },
  },
  {
    selector: 'node.type-MaintenanceOrder',
    css: {
      shape: 'round-rectangle',
      width: 138,
      height: 38,
      'text-valign': 'center',
      'text-halign': 'center',
      'text-margin-y': 0,
      'text-background-opacity': 0,
      'font-size': 11.5,
      'font-weight': 600,
      'line-height': 1.25,
    },
  },
  {
    selector: 'node.order-planned',
    css: {
      'background-color': '#fffbeb',
      'border-color': '#d97706',
      'border-width': 1.8,
      'border-style': 'dashed',
      color: '#92400e',
    },
  },
  {
    selector: 'node.order-active',
    css: {
      'background-color': '#f5f3ff',
      'border-color': '#7c3aed',
      'border-width': 2.2,
      'border-style': 'solid',
      color: '#5b21b6',
    },
  },

  // 4. 运行态基色（按优先级递增声明）
  {
    selector: 'node.state-deenergized',
    css: {
      'background-color': '#f1f5f9',
      'border-color': '#64748b',
      'border-style': 'dashed',
      color: '#475569',
      opacity: 0.92,
    },
  },
  {
    selector: 'node.switch-open',
    css: {
      'background-color': '#f8fafc',
      'border-color': '#64748b',
      'border-style': 'dashed',
    },
  },
  {
    selector: 'node.state-planned',
    css: {
      'border-color': '#d97706',
      'border-style': 'dashed',
      'background-color': '#fffbeb',
    },
  },
  {
    selector: 'node.state-transferred',
    css: {
      'background-color': '#eff6ff',
      'border-color': '#2563eb',
      'border-style': 'solid',
    },
  },
  {
    selector: 'node.hl-heavyload',
    css: {
      'border-color': '#d97706',
      'background-color': '#fffbeb',
      'border-width': 2.5,
    },
  },
  {
    selector: 'node.hl-transfer',
    css: {
      'border-color': '#2563eb',
      'border-width': 3,
      'border-style': 'solid',
      'background-color': '#eff6ff',
      'underlay-color': '#2563eb',
      'underlay-opacity': 0.14,
      'underlay-padding': 6,
    },
  },
  {
    selector: 'node.hl-locked',
    css: {
      'border-color': '#7c3aed',
      'border-width': 3,
      'border-style': 'dashed',
      'background-color': '#f5f3ff',
      color: '#5b21b6',
    },
  },
  {
    selector: 'node.hl-overloaded',
    css: {
      'border-color': '#dc2626',
      'border-width': 3,
      'border-style': 'solid',
      'background-color': '#fef2f2',
      color: '#991b1b',
    },
  },
  {
    selector: 'node.hl-isolated',
    css: {
      'border-color': '#d97706',
      'border-width': 3,
      'border-style': 'dotted',
      'background-color': '#fef3c7',
    },
  },
  {
    selector: 'node.hl-vip-alert',
    css: {
      'border-color': '#dc2626',
      'border-width': 3.5,
      'border-style': 'solid',
      'background-color': '#fee2e2',
      'underlay-color': '#dc2626',
      'underlay-opacity': 0.24,
      'underlay-padding': 8,
      color: '#991b1b',
    },
  },
  {
    selector: 'node.hl-suspect',
    css: {
      'border-color': '#dc2626',
      'border-width': 3.5,
      'border-style': 'double',
      'background-color': '#fef3c7',
      'underlay-color': '#d97706',
      'underlay-opacity': 0.25,
      'underlay-padding': 8,
      color: '#92400e',
    },
  },
  {
    selector: 'node.hl-focus',
    css: {
      'underlay-color': '#2563eb',
      'underlay-opacity': 0.26,
      'underlay-padding': 10,
      'border-width': 3.5,
    },
  },
  {
    selector: 'node:selected',
    css: {
      'underlay-color': '#0f172a',
      'underlay-opacity': 0.16,
      'underlay-padding': 8,
    },
  },

  // 5. 边样式
  {
    selector: 'edge.edge-substation-busbar',
    css: {
      width: 2.6,
      'line-color': '#2563eb',
      'target-arrow-color': '#2563eb',
      'target-arrow-shape': 'triangle',
      'arrow-scale': 0.85,
      'curve-style': 'straight',
      label: 'data(label)',
      'font-size': 10,
      color: '#1d4ed8',
      'text-background-color': '#fafbfc',
      'text-background-opacity': 0.96,
      'text-background-padding': '2px',
    },
  },
  {
    selector: 'edge.edge-energizes',
    css: {
      width: 2.6,
      'line-color': '#059669',
      'target-arrow-color': '#059669',
      'target-arrow-shape': 'triangle',
      'arrow-scale': 0.9,
      'curve-style': 'bezier',
    },
  },
  {
    selector: 'edge.edge-physical-off',
    css: {
      width: 2,
      'line-color': '#94a3b8',
      'line-style': 'dashed',
      'curve-style': 'bezier',
    },
  },
  {
    selector: 'edge.edge-serves-customer',
    css: {
      width: 1.8,
      'line-color': '#0284c7',
      'target-arrow-color': '#0284c7',
      'target-arrow-shape': 'triangle',
      'arrow-scale': 0.75,
      'curve-style': 'straight',
    },
  },
  {
    selector: 'edge.edge-serves-vip',
    css: {
      width: 2.2,
      'line-color': '#e11d48',
      'target-arrow-color': '#e11d48',
    },
  },
  {
    selector: 'edge.edge-serves-off',
    css: {
      width: 1.6,
      'line-color': '#94a3b8',
      'target-arrow-color': '#94a3b8',
      'line-style': 'dashed',
    },
  },
  {
    selector: 'edge.edge-tie-open',
    css: {
      width: 2,
      'line-color': '#94a3b8',
      'line-style': 'dashed',
      'line-dash-pattern': [6, 4],
      'curve-style': 'bezier',
      label: 'data(label)',
      'font-size': 10,
      color: '#64748b',
      'text-background-color': '#fafbfc',
      'text-background-opacity': 0.96,
      'text-background-padding': '2px',
    },
  },
  {
    selector: 'edge.edge-tie-locked',
    css: {
      'line-color': '#7c3aed',
      color: '#6d28d9',
      width: 2.4,
    },
  },
  {
    selector: 'edge.edge-transfer',
    css: {
      width: 3.2,
      'line-color': '#2563eb',
      'target-arrow-color': '#2563eb',
      'target-arrow-shape': 'triangle',
      color: '#1d4ed8',
    },
  },
  {
    selector: 'edge.edge-reversed',
    css: {
      width: 3.6,
      'line-color': '#2563eb',
      'line-style': 'dashed',
      'line-dash-pattern': [8, 4],
      'target-arrow-color': '#2563eb',
      'target-arrow-shape': 'triangle',
      'arrow-scale': 1.15,
      label: 'data(label)',
      'font-size': 10,
      'font-weight': 600,
      color: '#1d4ed8',
      'text-background-color': '#eff6ff',
      'text-background-opacity': 0.95,
      'text-background-padding': '2px',
    },
  },
  {
    selector: 'edge.edge-protects',
    css: {
      width: 1.2,
      'line-color': '#94a3b8',
      'line-style': 'dotted',
      'curve-style': 'straight',
    },
  },
  {
    selector: 'edge.edge-maintenance-planned',
    css: {
      width: 1.5,
      'line-color': '#d97706',
      'line-style': 'dashed',
      'curve-style': 'straight',
    },
  },
  {
    selector: 'edge.edge-maintenance-active',
    css: {
      width: 2,
      'line-color': '#7c3aed',
      'line-style': 'dashed',
      'curve-style': 'straight',
    },
  },
  {
    selector: 'edge.edge-arc-pos',
    css: {
      'curve-style': 'unbundled-bezier',
      'control-point-distances': [215],
      'control-point-weights': [0.46],
    },
  },
  {
    selector: 'edge.edge-arc-neg',
    css: {
      'curve-style': 'unbundled-bezier',
      'control-point-distances': [-215],
      'control-point-weights': [0.46],
    },
  },
]
