import type { StylesheetCSS } from 'cytoscape'

/** TBox 21 类本体模型样式表（对外讲解友好：柔和五大领域色块 + 清晰根类层次 + 聚光灯聚焦 + 清爽中文关系胶囊） */
export const TBOX_STYLESHEET: StylesheetCSS[] = [
  // 1. 五大业务领域分组容器（柔和低饱和底色 + 圆润外框 + 清晰中文域标题）
  {
    selector: 'node.tbox-domain',
    css: {
      shape: 'round-rectangle',
      padding: '26px',
      'background-color': '#f8fafc',
      'background-opacity': 0.85,
      'border-width': 1.25,
      'border-color': '#cbd5e1',
      label: 'data(label)',
      'text-valign': 'top',
      'text-halign': 'center',
      'text-margin-x': 0,
      'text-margin-y': -8,
      'font-size': 14,
      'font-weight': 700,
      'font-family': '"Geist Variable", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
      color: '#334155',
      'text-background-color': '#ffffff',
      'text-background-opacity': 0.98,
      'text-background-padding': '4px',
      'text-background-shape': 'roundrectangle',
    },
  },
  {
    selector: 'node.tbox-domain.domain-container',
    css: {
      'border-color': '#bfdbfe',
      'background-color': '#f4f8fd',
      color: '#1e40af',
    },
  },
  {
    selector: 'node.tbox-domain.domain-equipment',
    css: {
      'border-color': '#a7f3d0',
      'background-color': '#f3faf7',
      color: '#065f46',
    },
  },
  {
    selector: 'node.tbox-domain.domain-customer',
    css: {
      'border-color': '#fde68a',
      'background-color': '#fdfaf2',
      color: '#92400e',
    },
  },
  {
    selector: 'node.tbox-domain.domain-event',
    css: {
      'border-color': '#fecaca',
      'background-color': '#fef6f6',
      color: '#991b1b',
    },
  },
  {
    selector: 'node.tbox-domain.domain-plan',
    css: {
      'border-color': '#ddd6fe',
      'background-color': '#f7f5fd',
      color: '#5b21b6',
    },
  },

  // 2. 概念节点卡片（默认纯中文优雅卡片；双语模式自动增宽增高）
  {
    selector: 'node.tbox-class',
    css: {
      shape: 'round-rectangle',
      width: 138,
      height: 44,
      label: 'data(label)',
      'text-wrap': 'wrap',
      'text-max-width': '128px',
      'text-valign': 'center',
      'text-halign': 'center',
      'font-size': 13.5,
      'line-height': 1.28,
      'font-weight': 600,
      'font-family': '"Geist Variable", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
      color: '#0f172a',
      'background-color': '#ffffff',
      'border-width': 1.5,
      'border-color': '#94a3b8',
      'transition-property': 'opacity, border-width, background-color',
      'transition-duration': 180,
      'z-index': 15,
    },
  },
  {
    selector: 'node.tbox-class.tbox-bilingual',
    css: {
      width: 158,
      height: 52,
      'text-max-width': '148px',
      'font-size': 12,
      'line-height': 1.3,
    },
  },
  // 领域色边框
  {
    selector: 'node.tbox-class.domain-container',
    css: { 'border-color': '#60a5fa' },
  },
  {
    selector: 'node.tbox-class.domain-equipment',
    css: { 'border-color': '#34d399' },
  },
  {
    selector: 'node.tbox-class.domain-customer',
    css: { 'border-color': '#f59e0b' },
  },
  {
    selector: 'node.tbox-class.domain-event',
    css: { 'border-color': '#f87171' },
  },
  {
    selector: 'node.tbox-class.domain-plan',
    css: { 'border-color': '#a78bfa' },
  },

  // 3. 五大核心根类（柔和领域底色 + 较粗描边 + 突出支柱层级）
  {
    selector: 'node.tbox-root-class',
    css: {
      'border-width': 2.2,
      'font-weight': 700,
    },
  },
  {
    selector: 'node.tbox-root-class.domain-container',
    css: { 'background-color': '#eff6ff', 'border-color': '#2563eb', color: '#1e3a8a' },
  },
  {
    selector: 'node.tbox-root-class.domain-equipment',
    css: { 'background-color': '#ecfdf5', 'border-color': '#059669', color: '#064e3b' },
  },
  {
    selector: 'node.tbox-root-class.domain-customer',
    css: { 'background-color': '#fffbeb', 'border-color': '#d97706', color: '#78350f' },
  },
  {
    selector: 'node.tbox-root-class.domain-event',
    css: { 'background-color': '#fef2f2', 'border-color': '#dc2626', color: '#7f1d1d' },
  },
  {
    selector: 'node.tbox-root-class.domain-plan',
    css: { 'background-color': '#f5f3ff', 'border-color': '#7c3aed', color: '#4c1d95' },
  },

  // 4. 聚光灯选中与淡化态
  {
    selector: 'node.tbox-node-dim',
    css: {
      opacity: 0.32,
    },
  },
  {
    selector: 'node.tbox-node-neighbor',
    css: {
      opacity: 1,
      'border-width': 2,
      'z-index': 25,
    },
  },
  {
    selector: 'node.tbox-selected, node.tbox-class:selected',
    css: {
      opacity: 1,
      'border-color': '#0f172a',
      'border-width': 2.8,
      'underlay-color': '#2563eb',
      'underlay-opacity': 0.14,
      'underlay-padding': 7,
      'z-index': 35,
    },
  },
  {
    selector: 'node.hl-focus',
    css: {
      opacity: 1,
      'underlay-color': '#2563eb',
      'underlay-opacity': 0.22,
      'underlay-padding': 8,
      'z-index': 35,
    },
  },

  // 5. 分类层级边（父 <- 子 空心三角）
  {
    selector: 'edge.tbox-subclass',
    css: {
      width: 1.7,
      opacity: 0.85,
      'line-color': '#64748b',
      'source-arrow-color': '#64748b',
      'source-arrow-shape': 'triangle',
      'source-arrow-fill': 'hollow',
      'arrow-scale': 0.9,
      'curve-style': 'taxi',
      'taxi-direction': 'vertical',
      'taxi-turn': 20,
      'transition-property': 'opacity, width',
      'transition-duration': 180,
      'z-index': 10,
    },
  },
  {
    selector: 'edge.tbox-subclass-active',
    css: {
      width: 2.3,
      opacity: 1,
      'line-color': '#334155',
      'source-arrow-color': '#334155',
      'z-index': 22,
    },
  },
  {
    selector: 'edge.tbox-subclass-dim',
    css: {
      opacity: 0.16,
    },
  },

  // 6. 业务关系边（全览柔和降噪，悬停/选中/动态视角清晰展示精致中文胶囊）
  {
    selector: 'edge.tbox-objprop',
    css: {
      width: 1.35,
      opacity: 0.44,
      'curve-style': 'bezier',
      'target-arrow-shape': 'vee',
      'arrow-scale': 0.85,
      label: '',
      'text-wrap': 'wrap',
      'text-max-width': '190px',
      'font-size': 12.5,
      'font-weight': 600,
      'font-family': '"Geist Variable", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
      'text-rotation': 'none',
      'text-background-color': '#ffffff',
      'text-background-opacity': 0.96,
      'text-background-padding': '4px',
      'text-background-shape': 'roundrectangle',
      'text-border-width': 1,
      'text-border-opacity': 0.92,
      'text-border-color': '#cbd5e1',
      'transition-property': 'opacity, width',
      'transition-duration': 180,
      'z-index': 18,
    },
  },
  {
    selector: 'edge.tbox-routed',
    css: {
      'curve-style': 'unbundled-bezier',
      'control-point-distances': 'data(cp_dist)',
      'control-point-weights': 'data(cp_weight)',
    },
  },
  {
    selector: 'edge.tbox-loop-left',
    css: {
      'loop-direction': '-62deg',
      'loop-sweep': '-44deg',
      'control-point-step-size': 72,
    },
  },
  {
    selector: 'edge.tbox-loop-right',
    css: {
      'loop-direction': '62deg',
      'loop-sweep': '44deg',
      'control-point-step-size': 72,
    },
  },
  {
    selector: 'edge.tbox-objprop-static',
    css: {
      'line-color': '#94a3b8',
      'target-arrow-color': '#64748b',
      color: '#334155',
    },
  },
  {
    selector: 'edge.tbox-objprop-dynamic',
    css: {
      width: 1.65,
      opacity: 0.68,
      'line-color': '#2563eb',
      'target-arrow-color': '#2563eb',
      'line-style': 'dashed',
      'line-dash-pattern': [6, 4],
      color: '#1d4ed8',
      'text-border-color': '#93c5fd',
      'text-background-color': '#eff6ff',
    },
  },
  {
    selector: 'edge.tbox-objprop-active, edge.tbox-objprop-hover',
    css: {
      label: 'data(label)',
      width: 2.5,
      opacity: 1,
      'text-background-opacity': 1,
      'z-index': 45,
    },
  },
  {
    selector: 'edge.tbox-objprop-dim',
    css: {
      opacity: 0.08,
      label: '',
      'z-index': 1,
    },
  },
]
