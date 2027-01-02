#!/usr/bin/env python3
"""
Zero-dependency local web app for Task 1:
  - Tab 1: Adjust line segmentation boundaries visually & re-crop PNGs
  - Tab 2: Type & proofread each line directly under its cropped image (RTL + Urdu Unicode check)
  - Tab 3: Blind double-check typing & live CER/WER calculation
  - One-click export to metadata.csv, Typed.docx, and LineAligned.docx

Run:
  python3 tools/annotator_server.py --book <book_folder>
  python3 tools/annotator_server.py   # auto-detects if 1 book folder is present
Open: http://localhost:8765
"""

import argparse
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_dataset as exp
import preprocess_and_segment as seg

ROOT = seg.ROOT
HOST = "127.0.0.1"
PORT = 8765
PATHS: Dict[str, Path] = {}

HTML_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Book073_z-197 — Task 1 Line Segmenter & RTL Urdu Annotator</title>
<style>
  :root {
    --bg: #0f172a; --panel: #1e293b; --card: #273449; --border: #334155;
    --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --ok: #22c55e;
    --warn: #f59e0b; --err: #ef4444;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }
  header {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
    padding: 10px 18px; background: #020617; border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 20;
  }
  header h1 { margin: 0; font-size: 16px; letter-spacing: .2px; }
  .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  select, input[type=text], input[type=number], button, textarea {
    background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; font-size: 13px;
  }
  button { cursor: pointer; font-weight: 600; transition: .15s; }
  button:hover { filter: brightness(1.12); }
  button.primary { background: #0284c7; border-color: #38bdf8; }
  button.success { background: #15803d; border-color: #22c55e; }
  button.danger { background: #b91c1c; border-color: #ef4444; }
  button.active-tab { background: #0284c7; border-color: #38bdf8; }
  .stats { font-size: 12px; color: var(--muted); }
  main { padding: 16px 18px; max-width: 1440px; margin: 0 auto; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 14px; }
  .hidden { display: none !important; }
  .line-row {
    display: grid; grid-template-columns: 74px 1fr; gap: 12px; align-items: start;
    background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 10px; margin-bottom: 10px;
  }
  .line-row.is-reviewed { border-color: var(--ok); }
  .line-meta { display: flex; flex-direction: column; gap: 6px; align-items: center; font-size: 12px; }
  .line-badge { font-weight: 700; font-size: 14px; color: var(--accent); }
  .crop-wrap { background: #f8fafc; border-radius: 6px; padding: 4px; text-align: center; margin-bottom: 6px; overflow-x: auto; }
  .crop-wrap img { max-width: 100%; height: auto; display: block; margin: 0 auto; }
  textarea.urdu {
    width: 100%; min-height: 50px; direction: rtl; text-align: right; font-size: 20px; line-height: 1.8;
    font-family: "Jameel Noori Nastaleeq", "Noto Nastaliq Urdu", "Urdu Typesetting", "Nafees", sans-serif;
    background: #0f172a;
  }
  .row-footer { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 6px; font-size: 12px; }
  .warn-box { color: #fde047; font-size: 12px; margin-top: 4px; }
  /* Segmenter canvas */
  .seg-layout { display: grid; grid-template-columns: minmax(0, 1fr) 330px; gap: 14px; align-items: start; }
  .seg-stage { background: #020617; border: 1px solid var(--border); border-radius: 8px; overflow: auto; max-height: 82vh; }
  .seg-inner { position: relative; width: 100%; }
  .seg-inner img { display: block; width: 100%; height: auto; user-select: none; }
  .seg-overlay { position: absolute; inset: 0; }
  .seg-box {
    position: absolute; border: 2px solid rgba(56,189,248,.85); background: rgba(56,189,248,.07);
    display: flex; align-items: center; justify-content: space-between; cursor: move;
  }
  .seg-box.heading { border-color: #f59e0b; background: rgba(245,158,11,.10); }
  .seg-box.verse { border-color: #a855f7; background: rgba(168,85,247,.10); }
  .seg-box.header, .seg-box.page_number, .seg-box.footer { border-color: #22c55e; background: rgba(34,197,94,.08); }
  .seg-label {
    background: rgba(15,23,42,.88); color: #fff; font-size: 11px; padding: 1px 5px; border-radius: 3px;
    pointer-events: none; position: absolute; left: 2px; top: 2px;
  }
  .seg-handle-t, .seg-handle-b {
    position: absolute; left: 0; right: 0; height: 7px; cursor: ns-resize;
  }
  .seg-handle-t { top: -3px; }
  .seg-handle-b { bottom: -3px; }
  .seg-handle-l, .seg-handle-r {
    position: absolute; top: 0; bottom: 0; width: 7px; cursor: ew-resize;
  }
  .seg-handle-l { left: -3px; }
  .seg-handle-r { right: -3px; }
  .seg-item { display: flex; align-items: center; gap: 6px; padding: 5px; background: var(--card); border-radius: 6px; margin-bottom: 6px; font-size: 12px; }
  .toast {
    position: fixed; bottom: 18px; right: 18px; background: #0284c7; color: #fff; padding: 10px 14px;
    border-radius: 8px; font-size: 13px; box-shadow: 0 8px 20px rgba(0,0,0,.45); z-index: 99;
  }
  .metric-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 10px; }
  .metric { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 12px; text-align: center; }
  .metric .val { font-size: 26px; font-weight: 700; color: var(--accent); }
  .metric .lbl { font-size: 12px; color: var(--muted); }
  @media (max-width: 960px) { .seg-layout { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <div>
    <h1>Book073_z-197 — Line Segmenter & RTL Urdu Annotator</h1>
    <div class="stats" id="globalStats">Loading dataset...</div>
  </div>
  <div class="controls">
    <button id="tabType" class="active-tab" onclick="switchTab('type')">1. Type & Proofread</button>
    <button id="tabSeg" onclick="switchTab('seg')">2. Adjust Line Cuts</button>
    <button id="tabCheck" onclick="switchTab('check')">3. Double-Check (CER/WER)</button>
    <select id="pageSelect" onchange="onPageChange()"></select>
    <input id="userName" type="text" placeholder="Your name" style="width:110px" />
    <button class="success" onclick="exportAll()">Export CSV & DOCX</button>
  </div>
</header>

<main>
  <!-- TAB 1: TYPE & PROOFREAD -->
  <section id="panelType">
    <div class="card" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
      <div>
        <strong>Tip:</strong> Type Urdu with Phonetic keyboard, keep exact printed spelling/digits, press <code>Ctrl+Enter</code> to save & jump to the next line.
        Arabic <code>ي</code>/<code>ك</code>/<code>ة</code>/<code>ه</code> are automatically flagged (click "Normalize Urdu" to fix).
      </div>
      <div class="controls">
        <button onclick="savePageLines()" class="primary">Save All on Page</button>
      </div>
    </div>
    <div id="linesContainer"></div>
  </section>

  <!-- TAB 2: ADJUST LINE CUTS -->
  <section id="panelSeg" class="hidden">
    <div class="seg-layout">
      <div class="seg-stage" id="segStage">
        <div class="seg-inner">
          <img id="segImg" alt="Deskewed page" />
          <div class="seg-overlay" id="segOverlay"></div>
        </div>
      </div>
      <div class="card">
        <h3 style="margin-top:0">Page Line Boxes</h3>
        <div style="font-size:12px;color:var(--muted);margin-bottom:8px;">
          Drag box top/bottom edges to fine-tune. Add missing lines or delete false ones, then click <b>Save & Re-crop</b>.
        </div>
        <div class="controls" style="margin-bottom:10px;">
          <label style="font-size:12px">Pad Top <input id="padTop" type="number" style="width:56px" value="16"></label>
          <label style="font-size:12px">Pad Bot <input id="padBot" type="number" style="width:56px" value="18"></label>
          <button onclick="addSegBox()">+ Add Box</button>
        </div>
        <button class="primary" style="width:100%;margin-bottom:10px;" onclick="saveLayout()">Save & Re-crop Line PNGs</button>
        <div id="segList" style="max-height:58vh;overflow-y:auto;"></div>
      </div>
    </div>
  </section>

  <!-- TAB 3: DOUBLE-CHECK CER/WER -->
  <section id="panelCheck" class="hidden">
    <div class="card">
      <h3 style="margin-top:0">Blind Double-Check Sample (for CER & WER Evaluation)</h3>
      <div style="font-size:13px;color:var(--muted);">
        Pick 4 sample pages (20% of dataset). Have a <b>different member</b> re-type them below <b>without seeing</b> the first version.
        CER and WER are computed automatically using Levenshtein edit distance.
      </div>
      <div class="metric-grid" id="metricsGrid"></div>
    </div>
    <div id="checkContainer"></div>
  </section>
</main>

<div id="toast" class="toast hidden"></div>

<script>
let pages = [];
let currentPage = null;
let currentRecords = [];
let currentLayout = null;
let currentTab = 'type';
let doubleChecks = {};

const BAD_CHARS = [
  ['\u064a', '\u06cc', 'Arabic ي → Urdu ی'],
  ['\u0643', '\u06a9', 'Arabic ك → Urdu ک'],
  ['\u0647', '\u06c1', 'Arabic ه → Urdu ہ'],
  ['\u0629', '\u06c3', 'Arabic ة → Urdu ۃ'],
  ['\u0649', '\u06cc', 'Alef Maqsura ى → Urdu ی'],
  ['\u06c0', '\u06c2', 'Persian ۀ → Urdu ۂ'],
  ['\u06c1\u0654', '\u06c2', 'Decomposed ۂ → NFC ۂ'],
  ['\u0648\u0654', '\u0624', 'Decomposed ؤ → NFC ؤ'],
];

function toast(msg, isErr=false) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.background = isErr ? '#b91c1c' : '#0284c7';
  el.classList.remove('hidden');
  clearTimeout(window._t);
  window._t = setTimeout(() => el.classList.add('hidden'), 2800);
}

function getUser() {
  const v = document.getElementById('userName').value.trim();
  localStorage.setItem('nlp_user', v);
  return v;
}

function detectBadChars(text) {
  const found = [];
  for (const [bad, good, label] of BAD_CHARS) {
    if (text.includes(bad)) found.push(label);
  }
  return found;
}

function normalizeUrdu(text) {
  let out = text;
  for (const [bad, good] of BAD_CHARS) out = out.split(bad).join(good);
  return out;
}

function switchTab(tab) {
  currentTab = tab;
  document.getElementById('panelType').classList.toggle('hidden', tab !== 'type');
  document.getElementById('panelSeg').classList.toggle('hidden', tab !== 'seg');
  document.getElementById('panelCheck').classList.toggle('hidden', tab !== 'check');
  document.getElementById('tabType').classList.toggle('active-tab', tab === 'type');
  document.getElementById('tabSeg').classList.toggle('active-tab', tab === 'seg');
  document.getElementById('tabCheck').classList.toggle('active-tab', tab === 'check');
  if (tab === 'seg') renderSegmenter();
  if (tab === 'check') renderDoubleCheck();
}

async function init() {
  document.getElementById('userName').value = localStorage.getItem('nlp_user') || '';
  const res = await fetch('/api/summary');
  const data = await res.json();
  pages = data.pages;
  const sel = document.getElementById('pageSelect');
  sel.innerHTML = pages.map(p => `<option value="${p.page}">Page ${p.page} (${p.typed}/${p.total} typed)</option>`).join('');
  updateStats(data);
  if (pages.length) {
    currentPage = pages[0].page;
    await loadPage(currentPage);
  }
}

function updateStats(data) {
  const s = data.stats;
  document.getElementById('globalStats').textContent =
    `${s.pages} pages | ${s.total} lines | ${s.typed} typed (${Math.round(s.typed/Math.max(s.total,1)*100)}%) | ${s.reviewed} reviewed`;
}

async function refreshSummary() {
  const res = await fetch('/api/summary');
  const data = await res.json();
  pages = data.pages;
  const sel = document.getElementById('pageSelect');
  const prev = sel.value;
  sel.innerHTML = pages.map(p => `<option value="${p.page}">Page ${p.page} (${p.typed}/${p.total} typed)</option>`).join('');
  sel.value = prev || String(currentPage);
  updateStats(data);
}

async function onPageChange() {
  currentPage = parseInt(document.getElementById('pageSelect').value, 10);
  await loadPage(currentPage);
}

async function loadPage(pageNum) {
  const res = await fetch(`/api/page?page=${pageNum}`);
  const data = await res.json();
  currentRecords = data.records;
  currentLayout = data.layout;
  doubleChecks = data.double_checks || {};
  renderTypingPanel();
  if (currentTab === 'seg') renderSegmenter();
  if (currentTab === 'check') renderDoubleCheck();
}

function renderTypingPanel() {
  const box = document.getElementById('linesContainer');
  box.innerHTML = '';
  const ts = Date.now();
  currentRecords.forEach((rec, i) => {
    const row = document.createElement('div');
    row.className = 'line-row' + (rec.reviewed ? ' is-reviewed' : '');
    row.id = `line-row-${rec.line_number}`;
    const warns = detectBadChars(rec.text || '');
    row.innerHTML = `
      <div class="line-meta">
        <div class="line-badge">#${rec.line_number}</div>
        <select id="reg-${i}" style="font-size:11px;padding:3px;">
          ${['header','page_number','heading','body','verse','footer'].map(r =>
            `<option value="${r}" ${rec.region===r?'selected':''}>${r}</option>`
          ).join('')}
        </select>
        <label style="display:flex;gap:4px;align-items:center;cursor:pointer;">
          <input type="checkbox" id="rev-${i}" ${rec.reviewed?'checked':''} onchange="saveOne(${i})" />
          <span>Rev</span>
        </label>
      </div>
      <div>
        <div class="crop-wrap">
          <img src="/files/${rec.line_image}?t=${ts}" alt="Line ${rec.line_number}" />
        </div>
        <textarea class="urdu" id="txt-${i}" dir="rtl" placeholder="یہاں اس سطر کا متن ہو بہو ٹائپ کریں..."></textarea>
        <div class="warn-box ${warns.length?'':'hidden'}" id="warn-${i}">
          ⚠ Non-Urdu codepoint detected: ${warns.join(', ')}
          <button style="padding:2px 8px;font-size:11px;margin-left:6px;" onclick="fixLineUnicode(${i})">Normalize Urdu</button>
        </div>
        <div class="row-footer">
          <div style="color:var(--muted);">
            Typed by: <b>${rec.typed_by||'—'}</b> | Reviewed by: <b>${rec.reviewed_by||'—'}</b>
          </div>
          <div class="controls">
            <input type="text" id="note-${i}" placeholder="Note (optional)" style="width:180px;padding:4px 8px;font-size:12px;" />
            <button onclick="saveOne(${i}, true)" class="primary" style="padding:4px 10px;font-size:12px;">Save & Next</button>
          </div>
        </div>
      </div>`;
    box.appendChild(row);
    const ta = document.getElementById(`txt-${i}`);
    ta.value = rec.text || '';
    document.getElementById(`note-${i}`).value = rec.notes || '';
    ta.addEventListener('input', () => {
      const w = detectBadChars(ta.value);
      const wb = document.getElementById(`warn-${i}`);
      if (w.length) {
        wb.classList.remove('hidden');
        wb.innerHTML = `⚠ Non-Urdu codepoint: ${w.join(', ')} <button style="padding:2px 8px;font-size:11px;margin-left:6px;" onclick="fixLineUnicode(${i})">Normalize Urdu</button>`;
      } else {
        wb.classList.add('hidden');
      }
    });
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        saveOne(i, true);
      }
    });
  });
}

function fixLineUnicode(i) {
  const ta = document.getElementById(`txt-${i}`);
  ta.value = normalizeUrdu(ta.value);
  document.getElementById(`warn-${i}`).classList.add('hidden');
  toast('Normalized to Urdu Unicode codepoints');
}

async function saveOne(i, focusNext=false) {
  const rec = currentRecords[i];
  const user = getUser();
  const payload = {
    page: rec.page,
    line_number: rec.line_number,
    region: document.getElementById(`reg-${i}`).value,
    text: document.getElementById(`txt-${i}`).value,
    reviewed: document.getElementById(`rev-${i}`).checked,
    notes: document.getElementById(`note-${i}`).value,
    user: user,
  };
  const res = await fetch('/api/save_line', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
  });
  if (!res.ok) { toast('Save failed', true); return; }
  const updated = await res.json();
  currentRecords[i] = updated.record;
  document.getElementById(`line-row-${rec.line_number}`).classList.toggle('is-reviewed', updated.record.reviewed);
  toast(`Saved Page ${rec.page}, Line ${rec.line_number}`);
  refreshSummary();
  if (focusNext && i + 1 < currentRecords.length) {
    const nextTa = document.getElementById(`txt-${i+1}`);
    if (nextTa) { nextTa.focus(); nextTa.scrollIntoView({behavior:'smooth', block:'center'}); }
  }
}

async function savePageLines() {
  const user = getUser();
  const items = currentRecords.map((rec, i) => ({
    page: rec.page,
    line_number: rec.line_number,
    region: document.getElementById(`reg-${i}`).value,
    text: document.getElementById(`txt-${i}`).value,
    reviewed: document.getElementById(`rev-${i}`).checked,
    notes: document.getElementById(`note-${i}`).value,
    user: user,
  }));
  const res = await fetch('/api/save_page', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({items})
  });
  if (res.ok) {
    toast(`Saved all ${items.length} lines on Page ${currentPage}`);
    refreshSummary();
    await loadPage(currentPage);
  }
}

/* ---------- SEGMENTER ---------- */
function renderSegmenter() {
  const overlay = document.getElementById('segOverlay');
  const list = document.getElementById('segList');
  if (!currentLayout) {
    document.getElementById('segImg').removeAttribute('src');
    overlay.innerHTML = '';
    list.innerHTML = '<div style="color:var(--muted);padding:10px;">No full-page scan attached for this page (imported from CSV). Use <b>Tab 1 (Type & Proofread)</b> and <b>Tab 3 (Double-Check)</b> directly.</div>';
    return;
  }
  document.getElementById('padTop').value = currentLayout.pad_top ?? 16;
  document.getElementById('padBot').value = currentLayout.pad_bottom ?? 18;
  const img = document.getElementById('segImg');
  img.src = `/files/${currentLayout.deskewed_image}?t=${Date.now()}`;
  img.onload = drawSegBoxes;
  drawSegBoxes();
}

function drawSegBoxes() {
  if (!currentLayout) return;
  const overlay = document.getElementById('segOverlay');
  const list = document.getElementById('segList');
  const W = currentLayout.width, H = currentLayout.height;
  overlay.innerHTML = '';
  list.innerHTML = '';

  currentLayout.lines.forEach((b, i) => {
    const el = document.createElement('div');
    el.className = `seg-box ${b.region}`;
    el.style.left = (b.x0 / W * 100) + '%';
    el.style.top = (b.y0 / H * 100) + '%';
    el.style.width = ((b.x1 - b.x0) / W * 100) + '%';
    el.style.height = ((b.y1 - b.y0) / H * 100) + '%';
    el.innerHTML = `<span class="seg-label">#${i+1} ${b.region}</span><div class="seg-handle-t"></div><div class="seg-handle-b"></div><div class="seg-handle-l"></div><div class="seg-handle-r"></div>`;

    const startDrag = (mode, e) => {
      e.preventDefault(); e.stopPropagation();
      const rect = overlay.getBoundingClientRect();
      const startX = e.clientX, startY = e.clientY;
      const origX0 = b.x0, origX1 = b.x1, origY0 = b.y0, origY1 = b.y1;
      const onMove = (me) => {
        const dx = (me.clientX - startX) * (W / rect.width);
        const dy = (me.clientY - startY) * (H / rect.height);
        if (mode === 'top') b.y0 = Math.max(0, Math.min(origY1 - 24, Math.round(origY0 + dy)));
        else if (mode === 'bot') b.y1 = Math.min(H, Math.max(origY0 + 24, Math.round(origY1 + dy)));
        else if (mode === 'left') b.x0 = Math.max(0, Math.min(origX1 - 24, Math.round(origX0 + dx)));
        else if (mode === 'right') b.x1 = Math.min(W, Math.max(origX0 + 24, Math.round(origX1 + dx)));
        else {
          const lh = origY1 - origY0;
          b.y0 = Math.max(0, Math.min(H - lh, Math.round(origY0 + dy)));
          b.y1 = b.y0 + lh;
        }
        el.style.left = (b.x0 / W * 100) + '%';
        el.style.width = ((b.x1 - b.x0) / W * 100) + '%';
        el.style.top = (b.y0 / H * 100) + '%';
        el.style.height = ((b.y1 - b.y0) / H * 100) + '%';
      };
      const onUp = () => {
        window.removeEventListener('mousemove', onMove);
        window.removeEventListener('mouseup', onUp);
      };
      window.addEventListener('mousemove', onMove);
      window.addEventListener('mouseup', onUp);
    };
    el.querySelector('.seg-handle-t').addEventListener('mousedown', e => startDrag('top', e));
    el.querySelector('.seg-handle-b').addEventListener('mousedown', e => startDrag('bot', e));
    el.querySelector('.seg-handle-l').addEventListener('mousedown', e => startDrag('left', e));
    el.querySelector('.seg-handle-r').addEventListener('mousedown', e => startDrag('right', e));
    el.addEventListener('mousedown', e => startDrag('move', e));
    overlay.appendChild(el);

    const item = document.createElement('div');
    item.className = 'seg-item';
    item.innerHTML = `
      <b style="width:28px">#${i+1}</b>
      <select onchange="currentLayout.lines[${i}].region=this.value;drawSegBoxes();" style="font-size:11px;padding:2px;">
        ${['header','page_number','heading','body','verse','footer'].map(r => `<option ${b.region===r?'selected':''}>${r}</option>`).join('')}
      </select>
      <span style="color:var(--muted);flex:1">${b.y0}–${b.y1}</span>
      <button class="danger" style="padding:2px 7px;font-size:11px;" onclick="currentLayout.lines.splice(${i},1);drawSegBoxes();">×</button>
    `;
    list.appendChild(item);
  });
}

function addSegBox() {
  const [ix0, iy0, ix1, iy1] = currentLayout.inner_box;
  currentLayout.lines.push({ x0: ix0, y0: iy0 + 100, x1: ix1, y1: iy0 + 230, region: 'body' });
  currentLayout.lines.sort((a,b) => a.y0 - b.y0);
  drawSegBoxes();
}

async function saveLayout() {
  currentLayout.pad_top = parseInt(document.getElementById('padTop').value, 10) || 16;
  currentLayout.pad_bottom = parseInt(document.getElementById('padBot').value, 10) || 18;
  currentLayout.lines.sort((a,b) => {
    const rank = r => (r==='header'?0 : r==='page_number'?1 : r==='footer'?3 : 2);
    return rank(a.region) - rank(b.region) || a.y0 - b.y0;
  });
  const res = await fetch('/api/save_layout', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(currentLayout)
  });
  if (res.ok) {
    toast(`Re-cropped ${currentLayout.lines.length} line PNGs for Page ${currentPage}`);
    await loadPage(currentPage);
    refreshSummary();
  } else {
    toast('Failed to save layout', true);
  }
}

/* ---------- DOUBLE CHECK ---------- */
async function renderDoubleCheck() {
  const mRes = await fetch('/api/metrics');
  const m = await mRes.json();
  document.getElementById('metricsGrid').innerHTML = `
    <div class="metric"><div class="val">${m.count}</div><div class="lbl">Double-Checked Lines</div></div>
    <div class="metric"><div class="val">${m.cer!==null ? m.cer+'%' : '—'}</div><div class="lbl">CER (with aerab)</div></div>
    <div class="metric"><div class="val">${m.wer!==null ? m.wer+'%' : '—'}</div><div class="lbl">WER (with aerab)</div></div>
    <div class="metric"><div class="val">${m.cer_no_aerab!==null && m.cer_no_aerab!==undefined ? m.cer_no_aerab+'%' : '—'}</div><div class="lbl">CER (without aerab)</div></div>
    <div class="metric"><div class="val">${m.wer_no_aerab!==null && m.wer_no_aerab!==undefined ? m.wer_no_aerab+'%' : '—'}</div><div class="lbl">WER (without aerab)</div></div>
  `;
  const box = document.getElementById('checkContainer');
  const ts = Date.now();
  box.innerHTML = currentRecords.map((rec, i) => {
    const val = doubleChecks[String(rec.line_number)] || '';
    return `
      <div class="line-row">
        <div class="line-meta"><div class="line-badge">#${rec.line_number}</div><span>${rec.region}</span></div>
        <div>
          <div class="crop-wrap"><img src="/files/${rec.line_image}?t=${ts}" /></div>
          <textarea class="urdu" id="dc-${i}" dir="rtl" placeholder="Blind second-pass typing..."></textarea>
          <div class="row-footer">
            <span style="color:var(--muted);">First draft is hidden for unbiased CER/WER measurement.</span>
            <button class="primary" onclick="saveDoubleCheck(${i})">Save Sample Line</button>
          </div>
        </div>
      </div>`;
  }).join('');
  currentRecords.forEach((rec, i) => {
    document.getElementById(`dc-${i}`).value = doubleChecks[String(rec.line_number)] || '';
  });
}

async function saveDoubleCheck(i) {
  const rec = currentRecords[i];
  const txt = document.getElementById(`dc-${i}`).value;
  const res = await fetch('/api/save_double_check', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ page: rec.page, line_number: rec.line_number, text: txt, checked_by: getUser() })
  });
  if (res.ok) {
    doubleChecks[String(rec.line_number)] = txt;
    toast(`Saved blind sample for P${rec.page} L${rec.line_number}`);
    renderDoubleCheck();
  }
}

async function exportAll() {
  toast('Exporting CSV & DOCX files...');
  const res = await fetch('/api/export', { method: 'POST' });
  const data = await res.json();
  if (res.ok) toast(`Exported: ${data.files.join(', ')}`);
  else toast('Export failed', true);
}

init();
</script>
</body>
</html>
"""


def load_meta() -> List[Dict]:
    return exp.load_metadata(PATHS["meta_path"])


def save_meta(records: List[Dict]) -> None:
    records.sort(key=lambda r: (r["page"], r["line_number"]))
    with PATHS["meta_path"].open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # Keep console clean

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> Dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            html = HTML_UI.replace("Book073_z-197", PATHS["book_name"])
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/summary":
            recs = load_meta()
            by_p: Dict[int, Dict] = {}
            for r in recs:
                p = r["page"]
                by_p.setdefault(p, {"page": p, "total": 0, "typed": 0, "reviewed": 0})
                by_p[p]["total"] += 1
                if (r.get("text") or "").strip():
                    by_p[p]["typed"] += 1
                if r.get("reviewed"):
                    by_p[p]["reviewed"] += 1
            pages = sorted(by_p.values(), key=lambda x: x["page"])
            stats = {
                "book": PATHS["book_name"],
                "pages": len(pages),
                "total": len(recs),
                "typed": sum(p["typed"] for p in pages),
                "reviewed": sum(p["reviewed"] for p in pages),
            }
            self.send_json({"pages": pages, "stats": stats})
            return

        if path == "/api/page":
            qs = parse_qs(parsed.query)
            page_num = int(qs["page"][0])
            recs = [r for r in load_meta() if r["page"] == page_num]
            lp = PATHS["layout_dir"] / f"page{page_num:03d}.json"
            layout = json.loads(lp.read_text(encoding="utf-8")) if lp.exists() else None
            dc = exp.load_double_checks(PATHS["double_check_path"])
            dc_page = {str(ln): rec.get("text", "") for (p, ln), rec in dc.items() if p == page_num}
            self.send_json({"records": recs, "layout": layout, "double_checks": dc_page})
            return

        if path == "/api/metrics":
            recs = load_meta()
            dc = exp.load_double_checks(PATHS["double_check_path"])
            self.send_json(exp.compute_cer_wer(recs, dc))
            return

        if path.startswith("/files/"):
            rel = unquote(path[len("/files/") :])
            fpath = (ROOT / rel).resolve()
            if not str(fpath).startswith(str(ROOT.resolve())) or not fpath.is_file():
                self.send_error(404)
                return
            mime = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
            data = fpath.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/save_line":
            body = self.read_json()
            recs = load_meta()
            updated = None
            for r in recs:
                if r["page"] == body["page"] and r["line_number"] == body["line_number"]:
                    r["region"] = body.get("region", r["region"])
                    r["text"] = body.get("text", "")
                    r["notes"] = body.get("notes", "")
                    was_rev = r.get("reviewed", False)
                    r["reviewed"] = bool(body.get("reviewed", False))
                    user = (body.get("user") or "").strip()
                    if user and r["text"].strip() and not r.get("typed_by"):
                        r["typed_by"] = user
                    if r["reviewed"] and user and (not was_rev or not r.get("reviewed_by")):
                        r["reviewed_by"] = user
                    updated = r
                    break
            save_meta(recs)
            if updated is None:
                self.send_json({"error": "Line not found"}, 404)
            else:
                self.send_json({"record": updated})
            return

        if path == "/api/save_page":
            body = self.read_json()
            items = body.get("items", [])
            by_key = {(it["page"], it["line_number"]): it for it in items}
            recs = load_meta()
            for r in recs:
                key = (r["page"], r["line_number"])
                if key in by_key:
                    it = by_key[key]
                    r["region"] = it.get("region", r["region"])
                    r["text"] = it.get("text", "")
                    r["notes"] = it.get("notes", "")
                    was_rev = r.get("reviewed", False)
                    r["reviewed"] = bool(it.get("reviewed", False))
                    user = (it.get("user") or "").strip()
                    if user and r["text"].strip() and not r.get("typed_by"):
                        r["typed_by"] = user
                    if r["reviewed"] and user and (not was_rev or not r.get("reviewed_by")):
                        r["reviewed_by"] = user
            save_meta(recs)
            self.send_json({"ok": True, "saved": len(items)})
            return

        if path == "/api/save_layout":
            layout = self.read_json()
            page_num = layout["page"]
            lp = PATHS["layout_dir"] / f"page{page_num:03d}.json"
            lp.write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")

            all_recs = load_meta()
            old_page = {r["line_number"]: r for r in all_recs if r["page"] == page_num}
            other_recs = [r for r in all_recs if r["page"] != page_num]

            new_recs = seg.crop_lines_from_layout(
                layout,
                PATHS,
                pad_top=int(layout.get("pad_top", seg.DEFAULT_PAD_TOP)),
                pad_bottom=int(layout.get("pad_bottom", seg.DEFAULT_PAD_BOTTOM)),
                pad_x=int(layout.get("pad_x", seg.DEFAULT_PAD_X)),
            )
            for nr in new_recs:
                if nr["line_number"] in old_page:
                    old = old_page[nr["line_number"]]
                    for f in ("text", "reviewed", "typed_by", "reviewed_by", "notes"):
                        nr[f] = old.get(f, nr[f])
            save_meta(other_recs + new_recs)
            self.send_json({"ok": True, "lines": len(new_recs)})
            return

        if path == "/api/save_double_check":
            body = self.read_json()
            dc = exp.load_double_checks(PATHS["double_check_path"])
            key = (int(body["page"]), int(body["line_number"]))
            dc[key] = {
                "book": PATHS["book_name"],
                "page": key[0],
                "line_number": key[1],
                "text": body.get("text", ""),
                "checked_by": body.get("checked_by", ""),
            }
            with PATHS["double_check_path"].open("w", encoding="utf-8") as f:
                for k in sorted(dc.keys()):
                    f.write(json.dumps(dc[k], ensure_ascii=False) + "\n")
            self.send_json({"ok": True})
            return

        if path == "/api/export":
            res = exp.export_all(PATHS)
            self.send_json(res)
            return

        self.send_error(404)


def main():
    global PATHS, PORT
    ap = argparse.ArgumentParser(description="Local RTL Urdu line segmenter & annotator web app.")
    ap.add_argument("--book", help="Folder name or path containing page images.")
    ap.add_argument("--out", help="Dataset directory (default: Dataset/<book_name>).")
    ap.add_argument("--port", type=int, default=8765, help="Port to serve UI on (default: 8765).")
    args = ap.parse_args()

    PATHS = seg.resolve_paths(book=args.book, out=args.out)
    PORT = args.port

    if not PATHS["meta_path"].exists():
        print(f"No metadata found yet for '{PATHS['book_name']}'. Running preprocessing & line segmentation first...")
        seg.process_all_pages(book=str(PATHS["src_dir"]), out=str(PATHS["dataset_dir"]))

    print(f"Book: {PATHS['book_name']}")
    print(f"Dataset dir: {PATHS['dataset_dir']}")
    print(f"Starting annotator UI at http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop.")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
