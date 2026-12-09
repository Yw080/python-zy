"""界面组件层：设计系统（配色 / 字体 / 卡片）+ 可复用的 HTML 组件。

为什么单独一层
--------------
- 视觉规范集中在一处：`app.py` 只描述"放什么"，不写样式；
- 组件与图表解耦：同一套组件既能驱动 Streamlit 页面，也能给静态报告复用；
- 改主题只改这一个文件，不用在业务代码里到处找颜色。

设计取向：现代 SaaS 风（浅紫渐变底 + 白色圆角卡 + 柔和阴影 + 靛蓝主色），
而不是监控大屏，也不走杂志排版。
颜色语义固定：靛蓝=规模/主序列，琥珀=对比/强调，朱红=风险，灰=辅助。
"""

from __future__ import annotations

import html
import re
from contextlib import contextmanager
from typing import Iterable, Sequence

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------- 设计令牌
# 与 CSS 里的 :root 变量同源：图表/内联 SVG 直接引用这些常量，避免两套色。
PAPER = "#F5F6FC"
CARD = "#FFFFFF"
INK = "#1B2030"
INK_2 = "#48526B"
MUTED = "#8A93A8"
LINE = "#E8ECF7"
LINE_2 = "#D5DCEC"
NAVY = "#4F46E5"
NAVY_2 = "#6366F1"
NAVY_SOFT = "#A5B4FC"
AMBER = "#B45309"
AMBER_2 = "#F59E0B"
AMBER_SOFT = "#FDE68A"
RISK = "#DC2626"
OK = "#16A34A"

CSS = """
<style>
:root {
  --paper:#F5F6FC; --card:#FFFFFF; --ink:#1B2030; --ink-2:#48526B; --muted:#8A93A8;
  --line:#E8ECF7; --line-2:#D5DCEC;
  --navy:#4F46E5; --navy-2:#6366F1; --navy-soft:#A5B4FC;
  --amber:#B45309; --amber-2:#F59E0B; --amber-soft:#FDE68A;
  --risk:#DC2626; --ok:#16A34A;
  --accent-soft:#EEF0FF;
  --shadow:0 12px 28px rgba(23,31,56,.055);
  --shadow-lg:0 18px 40px rgba(38,45,80,.09);
  --sans:"Microsoft YaHei","PingFang SC","Segoe UI","Noto Sans SC",sans-serif;
  --display:"Segoe UI Semibold","Microsoft YaHei","PingFang SC",sans-serif;
  --mono:"Cascadia Mono","Consolas","SFMono-Regular",monospace;
  --radius:20px;
}

/* ---------- 全局 ---------- */
.stApp {
  background:
    radial-gradient(1200px 620px at 10% -12%, #E7EBFF 0%, rgba(231,235,255,0) 58%),
    radial-gradient(940px 540px at 96% -6%, #F3ECFF 0%, rgba(243,236,255,0) 55%),
    var(--paper);
  color: var(--ink);
  font-family: var(--sans);
}
.block-container { padding-top: 1.5rem; padding-bottom: 2.4rem; max-width: 1480px; }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
[data-testid="stAppDeployButton"], .stDeployButton { display:none; }
div[data-testid="stToolbar"] { right: 12px; }
.stApp::before { content:none; }

/* ---------- 品牌条 ---------- */
.brandbar {
  display:flex; align-items:center; gap:12px; margin:0 0 16px; padding:12px 18px;
  background:var(--card); border:1px solid rgba(226,231,242,.9); border-radius:16px;
  box-shadow:var(--shadow);
}
.brandmark {
  display:grid; place-items:center; width:34px; height:34px; border-radius:10px;
  background:linear-gradient(135deg,#6366F1,#8B5CF6); color:#FFFFFF;
  font-family:var(--sans); font-size:12.5px; font-weight:700; letter-spacing:.04em;
  box-shadow:0 8px 18px rgba(99,102,241,.34);
}
.brandcopy strong { display:block; font-size:14.5px; font-weight:700; color:var(--ink);
  letter-spacing:-.01em; line-height:1.2; }
.brandcopy span { display:block; font-family:var(--mono); font-size:8.5px; color:var(--muted);
  letter-spacing:.16em; text-transform:uppercase; margin-top:3px; }
.brandmeta { margin-left:auto; display:flex; align-items:center; gap:8px;
  font-family:var(--mono); font-size:9px; color:var(--muted); letter-spacing:.12em; }
.livedot { width:6px; height:6px; border-radius:50%; background:#22C55E;
  box-shadow:0 0 0 3px rgba(34,197,94,.18); }
/* 品牌条右上角：中 / EN 语言开关（两个链接，当前语言实心高亮） */
.langsw { display:inline-flex; align-items:center; gap:2px; margin-left:8px;
  padding:2px 3px; border:1px solid #E9EDF7; border-radius:999px; background:#F8F9FE;
  letter-spacing:normal; }
.langsw a { white-space:nowrap; padding:2px 10px; border-radius:999px; text-decoration:none;
  font-family:var(--sans); font-size:10.5px; font-weight:600; color:#7C86A0;
  transition:color .15s, background .15s; }
.langsw a:hover { color:#4F46E5; background:#EEF0FF; }
.langsw a.on { background:#4F46E5; color:#FFFFFF; box-shadow:0 4px 10px rgba(79,70,229,.26); }
.langsw i { width:1px; height:11px; background:#E3E8F5; }

/* ---------- 英雄区 ---------- */
.hero { display:grid; grid-template-columns:minmax(0,1.42fr) minmax(320px,.74fr);
  gap:16px; align-items:stretch; margin:0 0 16px; }
.hero > div:first-child {
  background:var(--card); border:1px solid rgba(226,231,242,.9); border-radius:var(--radius);
  padding:22px 24px 20px; box-shadow:var(--shadow); display:flex; flex-direction:column;
  justify-content:center;
}
.eyebrow { display:flex; align-items:center; gap:8px; font-size:10px; font-weight:600;
  color:var(--navy-2); letter-spacing:.1em; text-transform:uppercase; }
.eyebrow b { color:var(--navy); font-weight:700; }
.eyebrow b::after { content:"·"; margin-left:2px; color:var(--navy-soft); }
.hero h1 { margin:10px 0 0; font-family:var(--display); font-weight:700;
  font-size:clamp(23px,2.3vw,33px); line-height:1.34; letter-spacing:-.025em; color:var(--ink); }
.hero h1 em { font-style:normal; color:var(--navy); }
.hero-lede { margin:10px 0 0; max-width:680px; font-size:12.5px; line-height:1.85; color:#6C7590; }
.hero-facts { display:flex; gap:28px; margin-top:18px; padding-top:14px; border-top:1px solid #F0F2FA;
  max-width:700px; flex-wrap:wrap; }
.hero-facts strong { display:block; font-size:19px; font-weight:700; color:var(--ink);
  font-variant-numeric:tabular-nums; letter-spacing:-.02em; line-height:1.15; }
.hero-facts span { display:block; margin-top:4px; font-size:9.5px; color:var(--muted); letter-spacing:.04em; }

/* 观察窗卡（浅色渐变） */
.wincard { position:relative; display:flex; flex-direction:column; min-height:250px;
  padding:20px 20px 16px; border-radius:var(--radius); overflow:hidden; color:var(--ink);
  background:linear-gradient(152deg,#EEF2FF 0%,#F7F9FF 58%,#FFFFFF 100%);
  border:1px solid #E3E8FA; box-shadow:var(--shadow); }
.wincard > * { position:relative; z-index:2; }
.winkicker { display:flex; justify-content:space-between; align-items:center;
  font-family:var(--mono); font-size:9px; letter-spacing:.12em; color:#929CBB; }
.winkicker i { display:inline-block; width:5px; height:5px; border-radius:50%;
  background:var(--navy-2); margin-right:5px; }
.windate { display:flex; align-items:baseline; gap:8px; margin-top:20px; color:var(--ink);
  font-size:clamp(27px,2.6vw,34px); font-weight:700; letter-spacing:-.03em; line-height:1;
  font-variant-numeric:tabular-nums; }
.windate em { font-style:normal; font-size:16px; color:var(--navy-2); transform:translateY(-2px); }
.winsub { margin-top:9px; font-size:10px; color:#8A93A8; letter-spacing:.02em; }
.winmonths { display:flex; align-items:flex-end; gap:3px; height:40px; margin-top:16px; }
.winmonths span { flex:1; min-height:3px; border-radius:3px 3px 0 0; background:#DCE2F6; }
.winmonths span.peak { background:linear-gradient(180deg,#818CF8,#6366F1); }
.winfoot { display:flex; justify-content:space-between; gap:10px; margin-top:auto; padding-top:12px;
  border-top:1px solid #E8ECFA; font-family:var(--mono); font-size:8.5px;
  letter-spacing:.04em; color:#9AA3B8; }

/* ---------- 筛选摘要条 ---------- */
.filterbar { display:flex; align-items:center; gap:9px; flex-wrap:wrap; margin:0 0 14px;
  padding:10px 14px; border:1px solid #EDF0F7; border-radius:14px; background:var(--card);
  box-shadow:var(--shadow); }
.filterbar .fidx { font-family:var(--mono); font-size:9px; color:var(--navy-2); letter-spacing:.14em; }
.filterbar .ftitle { font-size:12.5px; font-weight:700; color:var(--ink); margin-right:4px; }
.fchip { display:inline-flex; align-items:center; gap:5px; padding:4px 11px; border-radius:999px;
  border:1px solid #E9EDF7; background:#F8F9FE; font-size:11.5px; color:#5A6480; }
.fchip b { color:var(--navy); font-weight:600; }
.fchip.warn { border-color:#FBE0C4; background:#FEF6EC; color:#B45309; }
.fchip.warn b { color:#9A4A0B; }
.fchip.mute { color:var(--muted); }

/* ---------- KPI ---------- */
.kpigrid { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
  gap:12px; margin:2px 0 4px; }
.kpi { position:relative; background:var(--card);
  border:1px solid #EDF0F7; border-radius:16px; padding:14px 16px 13px; height:100%;
  box-shadow:var(--shadow); overflow:hidden; }
.kpi::before { content:none; }
.kpi-top { display:flex; align-items:center; gap:6px; }
.kpi-idx { order:3; margin-left:auto; font-family:var(--mono); font-size:8.5px;
  color:var(--muted); letter-spacing:.05em; opacity:.55; }
.kpi-label { font-size:11.5px; font-weight:600; color:#8A93A8; letter-spacing:.01em;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.kpi-label::before { content:""; display:inline-block; width:6px; height:6px; border-radius:2px;
  background:var(--navy-2); margin-right:6px; vertical-align:middle; }
.kpi-unit { font-family:var(--mono); font-size:8.5px; color:#B4BCCD; letter-spacing:.1em; }
.kpi-value { margin-top:9px; font-family:var(--display); font-size:clamp(18px,1.75vw,25px);
  font-weight:700; color:var(--ink); letter-spacing:-.03em; line-height:1.12;
  font-variant-numeric:tabular-nums; white-space:nowrap; }
.kpi-bottom { display:flex; align-items:center; gap:7px; margin-top:10px; min-height:20px; }
.delta { display:inline-flex; align-items:center; gap:3px; padding:2px 8px; border-radius:999px;
  font-size:10px; font-weight:600; letter-spacing:-.01em; white-space:nowrap; }
.delta.up { background:#EAF7F1; color:#15803D; }
.delta.down { background:#FDECEE; color:#DC2626; }
.delta.flat { background:#F1F3F9; color:#7C86A0; }
.kpi-hint { font-size:10.5px; color:#98A1B6; line-height:1.45; }
.kpi-spark { position:absolute; right:12px; bottom:12px; opacity:.9; }
.kpi-caption { display:flex; align-items:center; gap:8px; margin:8px 0 16px; font-size:11px; color:var(--muted); }
.kpi-caption i { width:12px; height:1px; background:var(--navy-soft); }

/* ---------- 图表卡 ---------- */
div[data-testid="stVerticalBlockBorderWrapper"] {
  background:var(--card); border:1px solid #EDF0F7;
  border-radius:var(--radius); box-shadow:var(--shadow);
  padding:8px 18px 14px; transition:box-shadow .2s, border-color .2s;
}
div[data-testid="stVerticalBlockBorderWrapper"]:hover { border-color:#E1E6F5;
  box-shadow:0 16px 34px rgba(38,45,80,.075); }
.cardhead { display:flex; align-items:flex-start; gap:10px; padding:8px 0 2px; }
.cardidx { flex:0 0 auto; padding-top:3px; font-family:var(--mono); font-size:9px;
  color:var(--navy-2); letter-spacing:.06em; }
.cardtitle { flex:1; min-width:0; }
.cardtitle h3 { margin:0; font-size:14.5px; font-weight:700; color:var(--ink); letter-spacing:-.01em; }
.cardtitle p { margin:3px 0 0; font-size:11px; color:#929CB2; line-height:1.55; }
.cardstat { flex:0 0 auto; text-align:right; padding-top:2px; }
.cardstat strong { display:block; font-size:15.5px; font-weight:700; color:var(--navy);
  font-variant-numeric:tabular-nums; letter-spacing:-.02em; line-height:1.1; white-space:nowrap; }
.cardstat span { display:block; margin-top:3px; font-size:9px; color:var(--muted);
  letter-spacing:.02em; white-space:nowrap; }
.infobtn { position:relative; flex:0 0 auto; display:grid; place-items:center; width:20px; height:20px;
  margin-top:2px; border:1px solid #E5E9F2; border-radius:50%; color:#9AA3B8;
  font-family:var(--sans); font-size:11px; font-style:normal; cursor:help; background:#FBFCFE; }
.infobtn:hover { border-color:var(--navy-2); background:var(--navy-2); color:#fff; }
.infobtn::after { content:attr(data-tip); position:absolute; top:calc(100% + 8px); right:-2px; z-index:40;
  width:238px; padding:9px 11px; border-radius:10px; background:#1B2030; color:#EEF1FA;
  font-family:var(--sans); font-size:11px; font-style:normal; line-height:1.65; text-align:left;
  box-shadow:0 16px 32px -20px rgba(0,0,0,.55); opacity:0; visibility:hidden; pointer-events:none;
  transform:translateY(-3px); transition:opacity .18s, transform .18s; }
.infobtn:hover::after { opacity:1; visibility:visible; transform:translateY(0); }
.typestrip { display:block; text-align:right; margin:4px 0 0; }
.typestrip span { display:inline-block; white-space:nowrap; padding:2px 9px;
  border-radius:6px; background:var(--accent-soft); font-size:9.5px;
  color:#4F46E5; letter-spacing:.02em; }
.cardfoot { margin-top:8px; padding-top:9px; border-top:1px solid #F1F3FA;
  font-size:11px; color:#8A93A8; line-height:1.65; }
.cardfoot b { color:#48526B; font-weight:600; }

/* ---------- 小统计块 ---------- */
.statgrid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:10px; margin:8px 0 2px; }
.stat { border:1px solid #EDF0F7; border-radius:12px; padding:9px 12px; background:#F8F9FE; }
.stat span { display:block; font-size:10.5px; color:#8A93A8; }
.stat strong { display:block; margin-top:3px; font-size:18px; font-weight:700;
  color:var(--navy); font-variant-numeric:tabular-nums; letter-spacing:-.02em; }

/* ---------- 分区标题 ---------- */
.sec { display:flex; align-items:baseline; gap:10px; margin:14px 0 6px; }
.sec h4 { margin:0; font-size:16px; font-weight:700; color:var(--ink); letter-spacing:-.01em; }
.sec span { font-size:11px; color:#98A1B6; }
.sec { scroll-margin-top: 16px; }
html { scroll-behavior: smooth; }

/* ---------- 分节导航 ---------- */
.secnav { display:inline-flex; flex-wrap:wrap; gap:4px; margin:10px 0 6px; padding:5px;
  border:1px solid #EDF0F7; border-radius:999px; background:var(--card); box-shadow:var(--shadow); }
.secnav a { padding:4px 13px; border-radius:999px; text-decoration:none;
  font-size:11.5px; color:#5A6480; border:1px solid transparent; transition:all .15s; }
.secnav a:hover { background:var(--accent-soft); color:var(--navy); border-color:#DFE3FF; }

/* ---------- 占比条 / 排名条 ---------- */
.share { margin:6px 0 12px; }
.share-top { display:flex; justify-content:space-between; align-items:baseline; font-size:11.5px; color:#6C7590; }
.share-top strong { font-size:15px; font-weight:700; color:var(--navy); }
.share-track { height:7px; border-radius:999px; background:#EEF0F9; margin-top:6px; overflow:hidden; }
.share-track i { display:block; height:100%; border-radius:999px;
  background:linear-gradient(90deg,#6366F1,#8B5CF6); }
.share p { margin:6px 0 0; font-size:11px; color:#98A1B6; line-height:1.65; }
.rankrow { display:grid; grid-template-columns:22px minmax(0,1fr) 56px 84px 62px;
  align-items:center; gap:8px;
  padding:6px 0; border-top:1px solid #F2F4FB; font-size:12px; }
.rankrow:first-child { border-top:0; }
.rankrow .rk { font-family:var(--mono); font-size:9.5px; color:#A5B4FC; }
.rankrow .nm { overflow:hidden; display:-webkit-box; -webkit-box-orient:vertical;
  -webkit-line-clamp:2; line-height:1.3; color:#48526B; }
.rankrow .bar { height:6px; border-radius:999px; background:#EEF0F9; overflow:hidden; }
.rankrow .bar i { display:block; height:100%; border-radius:999px;
  background:linear-gradient(90deg,#818CF8,#6366F1); }
.rankrow .val { text-align:right; font-family:var(--mono); font-size:10.5px; color:var(--navy);
  font-variant-numeric:tabular-nums; }
.badge { display:inline-block; padding:2px 7px; border-radius:999px; font-size:9.5px; white-space:nowrap; }
.badge.ok { background:#EAF7F1; color:#15803D; }
.badge.warn { background:#FEF3E7; color:#B45309; }
.badge.risk { background:#FDECEE; color:#DC2626; }
.gradlegend { display:flex; align-items:center; gap:8px; margin-top:6px; font-size:11px; color:var(--muted); }
.gradlegend i { flex:1; height:6px; border-radius:999px;
  background:linear-gradient(90deg,#EDEFF8,#A5B4FC,#6366F1,#F59E0B,#DC2626); }
.dotlegend { display:flex; flex-wrap:wrap; align-items:center; gap:14px; margin-top:8px;
  font-size:11px; color:#8A93A8; }
.dotlegend span { display:inline-flex; align-items:center; gap:6px; }
.dotlegend em { width:7px; height:7px; border-radius:50%; background:var(--navy-2); opacity:.55; }
.dotlegend em.diamond { width:8px; height:8px; border-radius:1px; opacity:1;
  background:var(--amber-2); transform:rotate(45deg); }
.dotlegend em.dash { width:16px; height:0; border-radius:0; background:none;
  border-top:2px dashed var(--amber-2); opacity:.95; }
.dotlegend em.dot { width:16px; height:0; border-radius:0; background:none;
  border-top:1px dotted #B4BCCD; opacity:.9; }
.binlegend { display:flex; flex-wrap:wrap; align-items:center; gap:5px 14px; margin:6px 0 2px;
  font-size:10.5px; color:#8A93A8; }
.binlegend span { display:inline-flex; align-items:center; gap:6px; }
.binlegend i { width:11px; height:11px; border-radius:3px; display:inline-block; }
/* 地球卡下方的国家名单：色点与球上柱子同色，一眼对上号 */
.cchips { display:flex; flex-wrap:wrap; gap:6px; margin:10px 0 2px; }
.cchip { display:inline-flex; align-items:center; gap:6px; padding:4px 10px 4px 8px;
  border:1px solid #E8ECF7; border-radius:999px; background:#F8F9FE;
  font-size:11.5px; color:#48526B; line-height:1; white-space:nowrap; }
.cchip i { width:8px; height:8px; border-radius:50%; display:inline-block; flex:0 0 auto; }
.cchip b { font-weight:600; color:#1B2030; }
.cchip em { font-style:normal; font-size:10.5px; color:#8A93A8; }

/* ---------- 信号面板（浅色卡片） ---------- */
.signal { position:relative; border-radius:var(--radius); padding:22px 22px 18px;
  background:var(--card); border:1px solid #EDF0F7; box-shadow:var(--shadow); color:var(--ink); }
.signal::before { content:none; }
.signal .eyebrow { color:#98A1B6; font-size:9px; }
.signal .eyebrow b { color:var(--navy-2); }
.signal h3 { margin:8px 0 0; font-family:var(--display); font-weight:700; font-size:20px;
  letter-spacing:-.02em; color:var(--ink); }
.signal-lede { margin:7px 0 14px; max-width:680px; font-size:11.5px; line-height:1.8; color:#6C7590; }
.signal-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px 12px; }
.sigitem { padding:12px 14px; border:1px solid #EDF0F7; border-radius:14px; background:#FBFBFE; }
.sigitem .sn { display:inline-block; padding:2px 8px; border-radius:6px; background:var(--accent-soft);
  font-size:9px; font-weight:600; color:#4F46E5; letter-spacing:.02em; }
.sigitem p { margin:8px 0 0; font-size:11.5px; line-height:1.75; color:#525C74; }
.sigitem p b { color:var(--ink); font-weight:700; }
.sigactions { margin-top:14px; padding-top:14px; border-top:1px solid #F1F3FA; }
.sigactions > span { display:block; margin-bottom:8px; font-size:9.5px; font-weight:600;
  letter-spacing:.08em; color:#98A1B6; }
.sigactions .grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px 12px; }
.sigact { padding:10px 12px; border:1px solid #EDF0F7; border-radius:12px; background:#FBFBFE; }
.sigact strong { display:block; font-size:11.5px; font-weight:700; color:var(--ink); margin-bottom:3px; }
.sigact span { display:block; font-size:11px; line-height:1.65; color:#6C7590; }

/* ---------- 方法条与页脚 ---------- */
.method { display:grid; grid-template-columns:minmax(0,1.6fr) minmax(300px,.8fr); gap:32px;
  align-items:center; margin:18px 0 14px; padding:22px 24px; background:var(--card);
  border:1px solid #EDF0F7; border-radius:var(--radius); box-shadow:var(--shadow); }
.method .midx { font-size:9px; font-weight:600; color:var(--navy-2); letter-spacing:.12em; }
.method h3 { margin:6px 0 8px; font-family:var(--display); font-weight:700; font-size:19px;
  letter-spacing:-.02em; color:var(--ink); line-height:1.35; }
.method p { margin:0; max-width:780px; font-size:11.5px; line-height:1.85; color:#6C7590; }
.method-meta { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px;
  padding-left:22px; border-left:1px solid #F1F3FA; }
.method-meta strong { display:block; font-size:16px; font-weight:700; color:var(--navy);
  font-variant-numeric:tabular-nums; }
.method-meta span { display:block; margin-top:4px; font-size:9px; color:#98A1B6; letter-spacing:.04em; }
.foot { display:flex; justify-content:space-between; gap:14px; flex-wrap:wrap;
  font-size:9.5px; color:#A2AABD; letter-spacing:.03em; padding:6px 2px 18px; }

/* ---------- 下钻提示 ---------- */
.drill { background:#EEF0FF; border:1px solid #DDE1FF; color:#4A4FBF; font-size:12px;
  padding:9px 13px; border-radius:12px; margin:2px 0 12px; }
.drill b { color:#3F46B5; }

/* ---------- 控件 ---------- */
section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stSidebarCollapseButton"] { display:none !important; }
section[data-testid="stSidebar"] { background:#FBFCFE; border-right:1px solid var(--line); }
section[data-testid="stSidebar"] .block-container { padding-top:1.1rem; }
.side-title { font-size:13px; font-weight:700; color:var(--ink); margin:2px 0 10px;
  display:flex; align-items:center; gap:7px; }
.side-title i { width:14px; height:2px; background:var(--navy-2); }
section[data-testid="stSidebar"] label, section[data-testid="stSidebar"] p { font-size:12px; }

button[kind="secondary"], button[kind="primary"], button[kind="tertiary"] {
  border-radius:10px !important; font-size:12px !important; font-weight:600 !important; }
button[kind="secondary"] { background:#FFFFFF !important; border:1px solid #E5E9F2 !important;
  color:#48526B !important; box-shadow:0 2px 6px rgba(23,31,56,.04) !important; }
button[kind="secondary"]:hover { border-color:#C7CCFF !important; color:#4F46E5 !important;
  background:#FBFBFF !important; }
button[kind="primary"] { background:#4F46E5 !important; border:1px solid #4F46E5 !important;
  color:#FFFFFF !important; box-shadow:0 8px 18px rgba(79,70,229,.28) !important; }
button[kind="primary"]:hover { background:#4338CA !important; border-color:#4338CA !important; }
button[kind="tertiary"] { color:#6C7590 !important; }
button[kind="tertiary"]:hover { color:var(--navy) !important; background:#F3F4FF !important; }
button[data-baseweb="tab"] { font-size:13px !important; font-weight:600 !important; color:#8A93A8 !important; }
button[data-baseweb="tab"][aria-selected="true"] { color:var(--navy) !important; }
div[data-baseweb="tab-highlight"] { background:var(--navy) !important; }
div[data-testid="stDataFrame"] { border-radius:12px; overflow:hidden; }

/* 输入控件统一圆角与描边 */
div[data-baseweb="select"] > div { border-radius:10px !important; border-color:#E5E9F2 !important;
  background:#FFFFFF !important; }
div[data-baseweb="select"] > div:hover { border-color:#C7CCFF !important; }
div[data-testid="stDateInput"] div[data-baseweb="input"],
div[data-testid="stDateInput"] input { border-radius:10px !important; }
div[data-testid="stDateInput"] div[data-baseweb="input"] { border-color:#E5E9F2 !important; }
span[data-baseweb="tag"] { background:#EEF0FF !important; color:#4F46E5 !important; border-radius:8px !important; }
span[data-baseweb="tag"] span { color:#4F46E5 !important; }

/* ---------- 筛选卡：标题在左、工具按钮在右 ---------- */
div[data-testid="stVerticalBlockBorderWrapper"]:has(.fh-left) {
  padding:18px 20px 14px; border-radius:var(--radius); box-shadow:var(--shadow);
}
.fh-left .sec { margin:0; }
.fh-left .sec h4 { font-size:16px; letter-spacing:-.01em; }
.fh-left .sec span { font-size:11px; }
div[data-testid="stPills"] button { border-radius:999px !important; min-height:30px;
  padding:1px 12px !important; border:1px solid #E9EDF7 !important; background:#FFFFFF !important;
  color:#5A6480 !important; }
div[data-testid="stPills"] button:hover { border-color:#C7CCFF !important; color:#4F46E5 !important; }
div[data-testid="stPills"] button[aria-checked="true"],
div[data-testid="stPills"] button[aria-pressed="true"] {
  background:#EEF0FF !important; border-color:#C7CCFF !important; color:#4F46E5 !important; }
div[data-testid="stPills"] button p { font-size:11.5px !important; font-weight:600 !important; }

/* ---------- 响应式 ---------- */
@media (max-width: 1180px) {
  .hero { grid-template-columns:1fr; gap:14px; }
  .wincard { min-height:210px; }
  .method { grid-template-columns:1fr; gap:16px; }
  .method-meta { padding-left:0; border-left:0; padding-top:14px; border-top:1px solid #F1F3FA; }
  .signal-grid, .sigactions .grid { grid-template-columns:1fr; }
  .cardstat { display:none; }
}
@media (max-width: 760px) {
  .brandmeta { display:none; }
  .hero-facts { gap:18px; }
  .kpi-spark { display:none; }
}
</style>
"""


def inject() -> None:
    """把设计系统注入页面（每个会话只需调用一次）。"""
    st.markdown(CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------- 小工具
def esc(text) -> str:
    return html.escape(str(text))


def spark_svg(values: Iterable[float], width: int = 92, height: int = 28,
              color: str = NAVY, cls: str = "kpi-spark") -> str:
    """把一段序列画成内联 SVG 迷你走势线（不额外加载图表库）。"""
    vals = [float(v) for v in values if v is not None and not pd.isna(v)]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    step = width / (len(vals) - 1)
    pts = [(i * step, height - 3 - (v - lo) / rng * (height - 6)) for i, v in enumerate(vals)]
    path = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    lx, ly = pts[-1]
    return (
        f'<svg class="{cls}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.7" '
        f'stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>'
        f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="2.2" fill="{color}"/></svg>'
    )


def bold_numbers(text: str) -> str:
    """把结论句里的金额、百分比、数量加粗，让"数字"在深色面板里跳出来。

    日期（2011-11、2011-12-09）先被保护起来，避免把年月当成普通数字加粗。
    """
    kept: list[str] = []

    def _keep(match: re.Match) -> str:
        kept.append(match.group(0))
        token = "".join(chr(ord("A") + int(ch)) for ch in str(len(kept) - 1))
        return f"\u0000{token}\u0000"

    masked = re.sub(r"\d{4}[-.]\d{1,2}(?:[-.]\d{1,2})?", _keep, text)
    masked = re.sub(r"(£[\d,\.]+[KM]?|\d+(?:\.\d+)?%|\d[\d,]{2,})", r"<b>\1</b>", masked)
    return re.sub(r"\u0000([A-Z]+)\u0000",
                  lambda m: kept[int("".join(str(ord(c) - ord("A")) for c in m.group(1)))],
                  masked)


# ---------------------------------------------------------------- 顶部：品牌条 / 英雄区
def brand_bar(title: str, subtitle: str, meta: str, switch: str = "") -> str:
    return (
        f'<div class="brandbar"><div class="brandmark">RI</div>'
        f'<div class="brandcopy"><strong>{esc(title)}</strong><span>{esc(subtitle)}</span></div>'
        f'<div class="brandmeta"><span class="livedot"></span>{esc(meta)}{switch}</div></div>'
    )


def window_card(start: str, end: str, sub: str, months: Sequence[float],
                foot_left: str, foot_right: str) -> str:
    """右侧深色"观察窗"卡：当前窗口 + 月度柱 + 说明。"""
    vals = [float(v) for v in months if v is not None and not pd.isna(v)]
    peak = max(vals) if vals else 0.0
    bars = "".join(
        f'<span class="{"peak" if v == peak and peak > 0 else ""}" '
        f'style="height:{max(4.0, (v / peak * 100) if peak else 4.0):.0f}%"></span>'
        for v in vals
    ) or '<span style="height:4%"></span>'
    return (
        f'<div class="wincard"><div class="winkicker"><span>OBSERVATION WINDOW</span>'
        f'<span><i></i>LIVE QUERY</span></div>'
        f'<div class="windate"><span>{esc(start)}</span><em>→</em><span>{esc(end)}</span></div>'
        f'<div class="winsub">{esc(sub)}</div>'
        f'<div class="winmonths" aria-hidden="true">{bars}</div>'
        f'<div class="winfoot"><span>{esc(foot_left)}</span><span>{esc(foot_right)}</span></div></div>'
    )


def hero_block(eyebrow_tag: str, eyebrow_text: str, headline_html: str, lede: str,
               facts: Sequence[tuple[str, str]], window_html: str) -> str:
    """英雄区 = 左文案 + 右观察窗卡（一次渲染，避免 Streamlit 把两者拆成两块）。"""
    facts_html = "".join(
        f"<div><strong>{esc(v)}</strong><span>{esc(label)}</span></div>" for v, label in facts
    )
    return (
        f'<div class="hero"><div>'
        f'<div class="eyebrow"><b>{esc(eyebrow_tag)}</b>{esc(eyebrow_text)}</div>'
        f"<h1>{headline_html}</h1>"
        f'<p class="hero-lede">{lede}</p>'
        f'<div class="hero-facts">{facts_html}</div>'
        f"</div>{window_html}</div>"
    )


def filter_bar(chips: Sequence[tuple[str, str, str]]) -> str:
    """筛选摘要条：让"当前在看什么"一眼可见。chips = (标签, 值, 类型)。"""
    items = "".join(
        f'<span class="fchip {kind}">{esc(label)}：<b>{esc(value)}</b></span>'
        for label, value, kind in chips
    )
    return (
        f'<div class="filterbar"><span class="fidx">FILTER</span>'
        f'<span class="ftitle">当前观察</span>{items}</div>'
    )


# ---------------------------------------------------------------- KPI
def kpi(index: str, label: str, value: str, unit: str = "", delta: str = "",
        hint: str = "", spark: str = "", risk: bool = False) -> str:
    bottom = delta or (f'<div class="kpi-hint">{hint}</div>' if hint else "")
    if delta and hint:
        bottom = f'{delta}<div class="kpi-hint">{hint}</div>'
    return (
        f'<div class="kpi{" risk" if risk else ""}">'
        f'<div class="kpi-top"><span class="kpi-idx">{esc(index)}</span>'
        f'<span class="kpi-label">{esc(label)}</span>'
        f'<span class="kpi-unit">{esc(unit)}</span></div>'
        f'<div class="kpi-value">{esc(value)}</div>'
        f'<div class="kpi-bottom">{bottom}</div>{spark}</div>'
    )


def kpi_row(cards: Sequence[str]) -> str:
    """把若干 KPI 卡排成自适应网格：窄屏自动换行，不再挤成一列。"""
    return f'<div class="kpigrid">{"".join(cards)}</div>'


def delta_pill(current: float, previous: float, label: str = "较上期") -> str:
    """环比标签：涨绿、跌红、持平灰。"""
    if not previous or pd.isna(previous) or previous == 0:
        return f'<div class="kpi-hint">{esc(label)}无可比数据</div>'
    change = (current - previous) / abs(previous)
    cls = "up" if change > 0.0005 else ("down" if change < -0.0005 else "flat")
    arrow = "▲" if change > 0.0005 else ("▼" if change < -0.0005 else "■")
    return f'<span class="delta {cls}">{arrow} {abs(change):.1%} {esc(label)}</span>'


def kpi_caption(text: str) -> str:
    return f'<div class="kpi-caption"><i></i>{esc(text)}</div>'


# ---------------------------------------------------------------- 图表卡
def card_head(index: str, title: str, subtitle: str = "", stat: str = "",
              stat_label: str = "", tip: str = "") -> str:
    stat_html = (f'<div class="cardstat"><strong>{esc(stat)}</strong>'
                 f"<span>{esc(stat_label)}</span></div>") if stat else ""
    tip_html = f'<div class="infobtn" data-tip="{esc(tip)}">i</div>' if tip else ""
    sub_html = f"<p>{esc(subtitle)}</p>" if subtitle else ""
    return (
        f'<div class="cardhead"><span class="cardidx">{esc(index)}</span>'
        f'<div class="cardtitle"><h3>{esc(title)}</h3>{sub_html}</div>'
        f"{stat_html}{tip_html}</div>"
    )


def type_strip(text: str) -> str:
    """图上方的小标签：写清"这是什么类型的图、回答什么问题"。"""
    return f'<div class="typestrip"><span>{esc(text)}</span></div>'


def card_foot(html_text: str) -> str:
    return f'<div class="cardfoot">{html_text}</div>'


def in_card(fig):
    """把图表放进卡片：去掉自带标题（卡片头已经有标题与口径），收紧上边距。"""
    fig.update_layout(title=None, margin=dict(l=8, r=8, t=12, b=8))
    return fig


@contextmanager
def chart_card(index: str, title: str, subtitle: str = "", stat: str = "", stat_label: str = "",
               chart_type: str = "", tip: str = "", foot: str = ""):
    """图表卡：编号 + 标题 + 口径副标题 + 关键统计 + 说明气泡 + 类型标签 + 脚注。"""
    with st.container(border=True):
        st.markdown(card_head(index, title, subtitle, stat, stat_label, tip), unsafe_allow_html=True)
        if chart_type:
            st.markdown(type_strip(chart_type), unsafe_allow_html=True)
        yield
        if foot:
            st.markdown(card_foot(foot), unsafe_allow_html=True)


_WHEEL_GATE_JS = """
<script>
(function () {
  // 只让「Ctrl + 滚轮」缩放图表：plotly 自己只认 scrollZoom 开关，
  // 这里在 document 捕获阶段拦一道——按 Ctrl 放行（并阻止浏览器整页缩放），
  // 不按 Ctrl 就拦住事件，滚轮回到"滚动页面"的本职。
  var w = (window.parent !== window) ? window.parent : window;
  var doc;
  try { doc = w.document; } catch (err) { return; }
  if (!doc || w.__riCtrlWheelZoom) { return; }
  w.__riCtrlWheelZoom = true;
  doc.addEventListener('wheel', function (e) {
    var t = e.target;
    if (!t || !t.closest || !t.closest('.js-plotly-plot')) { return; }
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();   // 别让浏览器把整个网页放大
      return;               // 交给 plotly：缩放到鼠标位置
    }
    e.stopPropagation();    // 平时滚轮只滚页面，图不跟着缩放
  }, { capture: true, passive: false });
})();
</script>
"""


WHEEL_GATE_HTML = _WHEEL_GATE_JS


def browser_hints(lang: str = "zh-CN") -> None:
    """告诉浏览器"这页是什么语言、别翻译我"。

    起因（真实故障）：Streamlit 自带的 `index.html` 把 `<html lang="en">` 写死了，可页面内容
    是中文。Edge / Chrome 据此判断"这是一张英文页面"，于是**自动翻译成中文**——中文当然没得翻，
    但翻译器会把每个文本节点换成一堆 `<font>` 包装。React 下一次重跑要替换这些节点时找不到
    原来的子节点，整块区域直接抛 `NotFoundError: 在"节点"上执行 removeChild 失败`，
    表现就是「05 结论与口径」那一栏变成一屏红色报错。

    修法：一条 1px 的脚本组件，尽早把父页面的 `lang` 改对，并打上 `translate="no"` +
    `notranslate` 类 + `<meta name="google" content="notranslate">`，把自动翻译关掉。
    """
    js = """
<script>
(function () {
  var w = (window.parent !== window) ? window.parent : window;
  var d;
  try { d = w.document; } catch (err) { return; }
  if (!d || !d.documentElement) { return; }
  var html = d.documentElement;
  html.setAttribute("lang", "__LANG__");
  html.setAttribute("translate", "no");
  if (html.className.indexOf("notranslate") < 0) html.className += " notranslate";
  if (!d.querySelector('meta[name="google"][content="notranslate"]')) {
    var m = d.createElement("meta");
    m.setAttribute("name", "google");
    m.setAttribute("content", "notranslate");
    (d.head || html).appendChild(m);
  }
})();
</script>
"""
    st.iframe(js.replace("__LANG__", lang), height=1)


def wheel_zoom_gate() -> None:
    """装一个 0 高度的脚本组件，把"滚轮缩放"限定为 Ctrl + 滚轮。

    Streamlit 的 `st.markdown` 不执行 `<script>`，所以走 `components.html`
    （同源 iframe，可直接给父页面挂监听）。页面每次 rerun 会重建 iframe，
    脚本里用 `__riCtrlWheelZoom` 做幂等，事件监听不会重复叠加。
    """
    # 高度只能是正整数：1px 的透明 iframe，肉眼看不见，也不占版面
    st.iframe(_WHEEL_GATE_JS, height=1)


def plot(fig, key: str, **kwargs):
    """统一的图表渲染入口：自动适配卡片（去标题）。

    交互口径：拖拽平移（dragmode=pan，见图表收尾）、**Ctrl + 滚轮缩放**、双击复位。
    滚轮缩放只认 Ctrl（见 `wheel_zoom_gate`）：不按 Ctrl 时滚轮照常滚动页面，
    不会因为鼠标路过图就把整页"卡"在图里缩放。

    性能：把 figure 转成 dict 后直接下发，避免 `fig.to_html` 那种再序列化一次的开销；
    单页 12 张图，这一步能省下几百毫秒的客户端解析时间。
    """
    return st.plotly_chart(
        in_card(fig), width="stretch", key=key,
        config={"displayModeBar": False, "scrollZoom": True, "displaylogo": False,
                "doubleClick": "reset"},
        **kwargs,
    )


def stat_row(items: Sequence[tuple[str, str, str]]) -> str:
    """小统计块：items = (标签, 值, 悬停说明)。窄屏自动换行，不会把数字截断。"""
    blocks = "".join(
        f'<div class="stat" title="{esc(tip)}"><span>{esc(label)}</span>'
        f"<strong>{esc(value)}</strong></div>"
        for label, value, tip in items
    )
    return f'<div class="statgrid">{blocks}</div>'


def section(title: str, note: str = "", anchor: str = "") -> str:
    """分节标题；给 anchor 后可作为页面内跳转的目标（单页长滚动必备）。"""
    note_html = f"<span>{esc(note)}</span>" if note else ""
    id_attr = f' id="{esc(anchor)}"' if anchor else ""
    return f'<div class="sec"{id_attr}><h4>{esc(title)}</h4>{note_html}</div>'


def section_nav(items: Sequence[tuple[str, str]]) -> str:
    """页面内分节导航：items = (锚点, 短标签)，像参考作品顶部的栏目跳转。"""
    links = "".join(f'<a href="#{esc(anchor)}">{esc(label)}</a>' for anchor, label in items)
    return f'<nav class="secnav">{links}</nav>'


# ---------------------------------------------------------------- 条形与图例
def share_track(label: str, pct: float, note: str = "") -> str:
    """占比条：比饼图更省空间，也更容易读数。"""
    note_html = f"<p>{esc(note)}</p>" if note else ""
    return (
        f'<div class="share"><div class="share-top"><span>{esc(label)}</span>'
        f"<strong>{pct:.1%}</strong></div>"
        f'<div class="share-track"><i style="width:{max(2.0, pct * 100):.1f}%"></i></div>'
        f"{note_html}</div>"
    )


def ranked_list(rows: Sequence[tuple[str, float, str]], unit: str = "") -> str:
    """排名条列表：rows = (名称, 数值, 右侧徽标文字)。"""
    if not rows:
        return ""
    top = max((r[1] for r in rows), default=0.0) or 1.0
    out = []
    for i, (name, value, badge) in enumerate(rows, start=1):
        badge_html = ""
        if badge:
            import re as _re
            _m = _re.search(r"(\d+(?:\.\d+)?)%", badge)
            kind = "risk" if _m and float(_m.group(1)) >= 10 else "warn"
            badge_html = f'<span class="badge {kind}">{esc(badge)}</span>'
        out.append(
            f'<div class="rankrow"><span class="rk">{i:02d}</span>'
            f'<span class="nm" title="{esc(name)}">{esc(name)}</span>{badge_html}'
            f'<span class="bar"><i style="width:{value / top * 100:.0f}%"></i></span>'
            f'<span class="val">{esc(unit)}{value:,.0f}</span></div>'
        )
    return "".join(out)


def gradient_legend(left: str, right: str) -> str:
    return (
        f'<div class="gradlegend"><span>{esc(left)}</span><i></i><span>{esc(right)}</span></div>'
    )


def bin_legend(labels: Sequence[str], colors: Sequence[str]) -> str:
    """分级设色的图例：一排色块 + 档位文字（3D 地球没法用 plotly 的 colorbar）。"""
    items = "".join(
        f'<span><i style="background:{esc(c)}"></i>{esc(lab)}</span>'
        for lab, c in zip(labels, colors)
    )
    return f'<div class="binlegend">{items}</div>'


def country_chips(rows, money, colors) -> str:
    """地球卡下方的国家名单：档位色点 + 中文名 + 金额 + 占比，按销售额降序。

    `rows` 来自 `charts.map_country_rank()`：(中文名, 金额, 占比, 档位序号)；
    `money` 是金额格式化函数，`colors` 是 6 档配色，保证与球上柱子同色同口径。
    """
    if not rows:
        return ""
    items = "".join(
        f'<span class="cchip"><i style="background:{esc(colors[c])}"></i>{esc(name)}'
        f'<b>{esc(money(value))}</b><em>{share:.1%}</em></span>'
        for name, value, share, c in rows
    )
    return f'<div class="cchips">{items}</div>'


def scatter_legend() -> str:
    """G05 散点图的图例：点 / 菱形 / 趋势线 / 中位线，颜色与图内保持一致。

    三个记号的颜色与图内一致（亮蓝 / 亮橙 / 朱红）。
    """
    return (
        '<div class="dotlegend">'
        '<span><em style="background:#6D28D9;opacity:.75"></em>每个点 = 1 个 SKU</span>'
        '<span><em class="diamond" style="background:#FF8A1F"></em>销售额 Top 8</span>'
        '<span><em class="dash" style="border-top-color:#E23A1F"></em>趋势线</span>'
        '<span><em class="dot"></em>中位线</span>'
        "</div>"
    )


# ---------------------------------------------------------------- 信号面板
def signal_panel(title: str, lede: str, signals: Sequence[str],
                 actions: Sequence[tuple[str, str]], eyebrow: str = "SIGNALS") -> str:
    """深色信号面板：把结论句与行动建议放在一起，强调"从图到动作"。"""
    sig_html = "".join(
        f'<div class="sigitem"><span class="sn">SIGNAL {i:02d}</span>'
        f"<p>{bold_numbers(esc(s))}</p></div>"
        for i, s in enumerate(signals, start=1)
    )
    act_html = "".join(
        f'<div class="sigact"><strong>{esc(t)}</strong><span>{esc(d)}</span></div>'
        for t, d in actions
    )
    return (
        f'<div class="signal"><div class="eyebrow"><b>{esc(eyebrow)}</b>WHAT TO DO NEXT</div>'
        f"<h3>{esc(title)}</h3>"
        f'<p class="signal-lede">{esc(lede)}</p>'
        f'<div class="signal-grid">{sig_html}</div>'
        f'<div class="sigactions"><span>行动建议</span><div class="grid">{act_html}</div></div></div>'
    )


def method_strip(headline: str, body: str, meta: Sequence[tuple[str, str]]) -> str:
    meta_html = "".join(
        f"<div><strong>{esc(v)}</strong><span>{esc(label)}</span></div>" for v, label in meta
    )
    return (
        f'<div class="method"><div><span class="midx">METHOD</span>'
        f"<h3>{esc(headline)}</h3><p>{esc(body)}</p></div>"
        f'<div class="method-meta">{meta_html}</div></div>'
    )


def footer(left: str, middle: str, right: str) -> str:
    return (
        f'<div class="foot"><span>{esc(left)}</span><span>{esc(middle)}</span>'
        f"<span>{esc(right)}</span></div>"
    )


def drill_note(html_text: str) -> str:
    return f'<div class="drill">{html_text}</div>'

# ---------------------------------------------------------------- 双语出口
# 所有拼 HTML 的函数在返回前统一过一道翻译：中文界面原样返回，英文界面整段换成英文。
# 放在文件末尾统一包装，是为了让每个函数保持"只管排版"的单一职责，不各写一份语言分支。
def _bilingual(func):
    def wrapper(*args, **kwargs):
        from src import i18n

        return i18n.tr(func(*args, **kwargs))

    wrapper.__name__ = func.__name__
    wrapper.__doc__ = func.__doc__
    return wrapper


for _fn in (brand_bar, window_card, hero_block, filter_bar, kpi, kpi_row, delta_pill,
            kpi_caption, card_head, type_strip, card_foot, stat_row, section, section_nav,
            share_track, ranked_list, gradient_legend, bin_legend, country_chips,
            scatter_legend, signal_panel, method_strip, footer, drill_note):
    globals()[_fn.__name__] = _bilingual(_fn)
