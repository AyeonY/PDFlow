"""
PDFlow 편집기 — 추출 결과를 바로 고칠 수 있는 간단한 문서 편집기 (HTML 한 파일)

기능
  - 문단 서식: 본문 / 제목 1·2·3 / 인용
  - 글자 서식: 굵게, 기울임, 밑줄, 취소선, 글자색, 형광펜(4색), 서식 지우기
  - 글머리 목록, 번호 목록, 왼쪽·가운데·오른쪽·양쪽 정렬
  - 메모: 문장을 골라 메모를 달면 형광 표시 + 오른쪽 메모 칸에 정리
  - 찾아 바꾸기: 추출하다 틀린 띄어쓰기('도서 관' -> '도서관')를 한 번에 고치기
  - 실행 취소 / 다시 실행, 글자 수, 브라우저 자동 저장
  - 저장: HTML, 워드(.doc), 텍스트 복사, 인쇄(PDF로 저장)

명령줄 실행(python pdflow.py 입력.pdf) 때 _편집기.html 로 저장되며, 브라우저에서 단독으로 열어 쓸 수 있다.
"""

from __future__ import annotations

import html as html_lib
import json

TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ — PDFlow 편집기</title>
<style>
:root{--line:#e3e3e3;--ink:#222;--muted:#777;--accent:#2f6fde;--bg:#f6f6f4}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);
  font-family:"Noto Sans KR","맑은 고딕","Malgun Gothic",system-ui,sans-serif}
#app{display:flex;flex-direction:column;height:100vh}
/* 도구 모음 */
#toolbar{display:flex;flex-wrap:wrap;gap:4px;align-items:center;padding:8px 10px;background:#fff;
  border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
.group{display:flex;gap:2px;align-items:center;padding-right:6px;margin-right:4px;border-right:1px solid var(--line)}
.group:last-child{border-right:none}
button,select{font:inherit;font-size:13px;border:1px solid transparent;background:none;border-radius:6px;
  height:30px;min-width:30px;padding:0 7px;cursor:pointer;color:var(--ink)}
button:hover,select:hover{background:#f0f0f0}
button.on{background:#e6eefc;border-color:#c9d8f6;color:var(--accent)}
button:focus-visible,select:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
select{border-color:var(--line);padding:0 6px}
.sw{width:18px;height:18px;min-width:18px;padding:0;border-radius:4px;border:1px solid rgba(0,0,0,.15)}
.colorpick{position:relative;display:inline-flex}
.colorpick input{position:absolute;inset:0;opacity:0;cursor:pointer}
svg{width:16px;height:16px;vertical-align:middle}
.primary{background:var(--accent);color:#fff}
.primary:hover{background:#2559b8}
/* 찾아 바꾸기 / 알림 줄 */
.bar{display:none;gap:6px;align-items:center;padding:6px 10px;background:#fffbe6;border-bottom:1px solid #f0e2a8;font-size:13px}
.bar.show{display:flex}
.bar input{font:inherit;font-size:13px;height:28px;border:1px solid var(--line);border-radius:6px;padding:0 8px;width:180px}
/* 본문 + 메모 */
#main{flex:1;display:flex;overflow:hidden}
#scroll{flex:1;overflow:auto;padding:28px 16px 80px}
#doc{max-width:760px;margin:0 auto;background:#fff;min-height:100%;padding:48px 56px;border:1px solid var(--line);
  border-radius:4px;box-shadow:0 1px 4px rgba(0,0,0,.05);outline:none;line-height:1.85;font-size:16px;word-break:keep-all;
  font-family:"Noto Serif KR","KoPubWorld Batang","바탕",Batang,serif}
#doc h1,#doc h2,#doc h3,#doc h4{font-family:"Noto Sans KR","맑은 고딕","Malgun Gothic",sans-serif;line-height:1.4;margin:1.4em 0 .5em}
#doc h1{font-size:1.8em}#doc h2{font-size:1.45em}#doc h3{font-size:1.2em}#doc h4{font-size:1.05em}
#doc p{margin:0 0 1em}
#doc blockquote{margin:0 0 1em;padding:.2em 1em;border-left:3px solid #ccc;color:#555}
#doc .justify{text-align:justify}#doc .center{text-align:center}#doc .right{text-align:right}
#doc table{border-collapse:collapse;margin:1em 0 1.4em;width:100%;font-size:.95em}
#doc td,#doc th{border:1px solid #ccc;padding:6px 10px;vertical-align:top;text-align:left}
#doc thead th{background:#f3f3f3}#doc table.kv th{width:32%;background:#f7f7f7}#doc .nw{white-space:nowrap;width:1%}
#doc figure{margin:1.4em 0;text-align:center}#doc figure img{max-width:100%}
#doc .page{color:#999;font-size:.8em;text-align:center;border-top:1px dashed #ccc;margin:2.4em 0 1.2em;padding-top:.4em}
#doc mark.memo{background:#ffe58f;border-bottom:2px solid #f0b400;cursor:pointer;padding:0 1px}
#doc mark.memo.active{background:#ffd23f}
#side{width:280px;border-left:1px solid var(--line);background:#fff;overflow:auto;padding:14px;font-size:13px}
#side h2{font-size:14px;margin:0 0 10px}
#side .empty{color:var(--muted);line-height:1.6}
.card{border:1px solid var(--line);border-radius:8px;padding:10px;margin-bottom:10px;background:#fffdf3}
.card.active{border-color:#f0b400;box-shadow:0 0 0 2px #ffe58f}
.card .quote{color:var(--muted);font-size:12px;margin-bottom:6px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.card textarea{width:100%;min-height:56px;font:inherit;font-size:13px;border:1px solid var(--line);border-radius:6px;padding:6px;resize:vertical}
.card .row{display:flex;justify-content:space-between;align-items:center;margin-top:4px}
.card .del{font-size:12px;color:#b33;height:24px}
#status{font-size:12px;color:var(--muted);padding:4px 12px;background:#fff;border-top:1px solid var(--line);display:flex;gap:16px}
@media (max-width:820px){#side{display:none}#doc{padding:28px 20px}}
@media print{#toolbar,#side,#status,.bar{display:none!important}#scroll{overflow:visible;padding:0}
  #doc{border:none;box-shadow:none;padding:0;max-width:none}#app,#main{display:block;height:auto}}
</style>
</head>
<body>
<div id="app">
  <div id="toolbar" role="toolbar" aria-label="편집 도구">
    <div class="group">
      <button data-cmd="undo" title="실행 취소 (Ctrl+Z)">↶</button>
      <button data-cmd="redo" title="다시 실행 (Ctrl+Y)">↷</button>
    </div>
    <div class="group">
      <select id="block" title="문단 서식" aria-label="문단 서식">
        <option value="p">본문</option><option value="h1">제목 1</option><option value="h2">제목 2</option>
        <option value="h3">제목 3</option><option value="blockquote">인용</option>
      </select>
    </div>
    <div class="group">
      <button data-cmd="bold" title="굵게 (Ctrl+B)"><b>B</b></button>
      <button data-cmd="italic" title="기울임 (Ctrl+I)"><i>I</i></button>
      <button data-cmd="underline" title="밑줄 (Ctrl+U)"><u>U</u></button>
      <button data-cmd="strikeThrough" title="취소선"><s>S</s></button>
      <span class="colorpick" title="글자색"><button tabindex="-1" aria-hidden="true"><span style="border-bottom:3px solid #d33;line-height:1">A</span></button>
        <input type="color" id="fore" value="#d33333" aria-label="글자색"></span>
    </div>
    <div class="group" aria-label="형광펜">
      <span style="font-size:12px;color:var(--muted);margin-right:2px">형광펜</span>
      <button class="sw" data-hl="#fff176" style="background:#fff176" title="노랑 형광펜"></button>
      <button class="sw" data-hl="#b9f6ca" style="background:#b9f6ca" title="초록 형광펜"></button>
      <button class="sw" data-hl="#ffcdd2" style="background:#ffcdd2" title="분홍 형광펜"></button>
      <button class="sw" data-hl="#bbdefb" style="background:#bbdefb" title="파랑 형광펜"></button>
      <button data-hl="transparent" title="형광펜 지우기" style="font-size:12px">지움</button>
    </div>
    <div class="group">
      <button data-cmd="insertUnorderedList" title="글머리 목록">• 목록</button>
      <button data-cmd="insertOrderedList" title="번호 목록">1. 목록</button>
    </div>
    <div class="group" aria-label="정렬">
      <button data-cmd="justifyLeft" title="왼쪽 정렬"><svg viewBox="0 0 16 16"><path d="M2 3h12M2 6.5h8M2 10h12M2 13.5h8" stroke="currentColor" stroke-width="1.6"/></svg></button>
      <button data-cmd="justifyCenter" title="가운데 정렬"><svg viewBox="0 0 16 16"><path d="M2 3h12M4 6.5h8M2 10h12M4 13.5h8" stroke="currentColor" stroke-width="1.6"/></svg></button>
      <button data-cmd="justifyRight" title="오른쪽 정렬"><svg viewBox="0 0 16 16"><path d="M2 3h12M6 6.5h8M2 10h12M6 13.5h8" stroke="currentColor" stroke-width="1.6"/></svg></button>
      <button data-cmd="justifyFull" title="양쪽 정렬"><svg viewBox="0 0 16 16"><path d="M2 3h12M2 6.5h12M2 10h12M2 13.5h12" stroke="currentColor" stroke-width="1.6"/></svg></button>
    </div>
    <div class="group">
      <button data-cmd="removeFormat" title="서식 지우기">서식 지우기</button>
      <button id="memoBtn" title="고른 부분에 메모 달기">💬 메모</button>
      <button id="findBtn" title="찾아 바꾸기 (Ctrl+H)">찾아 바꾸기</button>
    </div>
    <div class="group">
      <button id="saveHtml" class="primary" title="HTML 파일로 저장">HTML 저장</button>
      <button id="saveDoc" title="워드에서 열 수 있는 파일로 저장">워드 저장</button>
      <button id="copyText" title="글자만 복사">텍스트 복사</button>
      <button id="printBtn" title="인쇄하거나 PDF로 저장">인쇄/PDF</button>
    </div>
  </div>

  <div class="bar" id="restoreBar">
    이 문서를 편집하던 내용이 브라우저에 저장되어 있어요.
    <button id="restoreYes" class="primary">이어서 편집</button>
    <button id="restoreNo">추출 결과로 새로 시작</button>
  </div>

  <div class="bar" id="findBar">
    <input id="findText" placeholder="찾을 말 (예: 도서 관)" aria-label="찾을 말">
    <input id="replText" placeholder="바꿀 말 (예: 도서관)" aria-label="바꿀 말">
    <button id="replAll" class="primary">모두 바꾸기</button>
    <span id="findInfo" style="color:var(--muted)"></span>
    <button id="findClose" style="margin-left:auto">닫기</button>
  </div>

  <div id="main">
    <div id="scroll"><div id="doc" contenteditable="true" spellcheck="false">__BODY__</div></div>
    <aside id="side" aria-label="메모">
      <h2>메모</h2>
      <div id="memos"></div>
    </aside>
  </div>
  <div id="status"><span id="count"></span><span id="saved"></span></div>
</div>

<script>
const TITLE = __TITLE_JSON__;
const KEY = "pdflow-edit:" + TITLE;
const doc = document.getElementById("doc");
const memosEl = document.getElementById("memos");
const ORIGINAL = doc.innerHTML;

try { document.execCommand("styleWithCSS", false, true); } catch (e) {}

// ---------- 도구 모음 ----------
function exec(cmd, val = null) { doc.focus(); document.execCommand(cmd, false, val); refresh(); }
document.querySelectorAll("#toolbar button").forEach(b => b.addEventListener("mousedown", e => e.preventDefault()));
document.querySelectorAll("[data-cmd]").forEach(b => b.addEventListener("click", () => exec(b.dataset.cmd)));
document.querySelectorAll("[data-hl]").forEach(b => b.addEventListener("click", () => {
  if (window.getSelection().isCollapsed) { flash("형광펜을 칠할 부분을 먼저 드래그해서 골라 주세요."); return; }
  exec("hiliteColor", b.dataset.hl);
}));
document.getElementById("fore").addEventListener("input", e => exec("foreColor", e.target.value));
const blockSel = document.getElementById("block");
blockSel.addEventListener("change", () => { exec("formatBlock", "<" + blockSel.value + ">"); });

function refresh() {
  ["bold", "italic", "underline", "strikeThrough", "insertUnorderedList", "insertOrderedList",
   "justifyLeft", "justifyCenter", "justifyRight", "justifyFull"].forEach(c => {
    const b = document.querySelector(`[data-cmd="${c}"]`);
    let on = false; try { on = document.queryCommandState(c); } catch (e) {}
    if (b) b.classList.toggle("on", on);
  });
  let block = ""; try { block = (document.queryCommandValue("formatBlock") || "").toLowerCase(); } catch (e) {}
  blockSel.value = ["h1", "h2", "h3", "blockquote"].includes(block) ? block : "p";
}
document.addEventListener("selectionchange", () => { if (doc.contains(window.getSelection().anchorNode)) refresh(); });

// ---------- 메모 ----------
function blockOf(node) {
  while (node && node !== doc) {
    if (node.nodeType === 1 && /^(P|H[1-6]|LI|BLOCKQUOTE|TD|TH|FIGCAPTION)$/.test(node.tagName)) return node;
    node = node.parentNode;
  }
  return null;
}
document.getElementById("memoBtn").addEventListener("click", () => {
  const sel = window.getSelection();
  if (!sel.rangeCount || sel.isCollapsed || !doc.contains(sel.anchorNode)) { flash("메모를 달 부분을 먼저 드래그해서 골라 주세요."); return; }
  const range = sel.getRangeAt(0);
  if (blockOf(range.startContainer) !== blockOf(range.endContainer)) { flash("메모는 한 문단 안에서만 달 수 있어요."); return; }
  const mark = document.createElement("mark");
  mark.className = "memo"; mark.dataset.id = "m" + Date.now(); mark.dataset.note = "";
  mark.appendChild(range.extractContents()); range.insertNode(mark);
  sel.removeAllRanges();
  renderMemos(mark.dataset.id); changed();
});
function renderMemos(focusId) {
  const marks = [...doc.querySelectorAll("mark.memo")];
  memosEl.innerHTML = marks.length ? "" : '<p class="empty">문장을 드래그해서 고른 뒤 <b>💬 메모</b>를 누르면 여기에 메모가 생겨요.</p>';
  marks.forEach((m, i) => {
    const card = document.createElement("div");
    card.className = "card"; card.dataset.id = m.dataset.id;
    const q = document.createElement("div"); q.className = "quote"; q.textContent = (i + 1) + ". “" + m.textContent + "”";
    const ta = document.createElement("textarea"); ta.value = m.dataset.note || ""; ta.placeholder = "메모를 입력하세요";
    ta.setAttribute("aria-label", "메모 " + (i + 1));
    ta.addEventListener("input", () => { m.dataset.note = ta.value; m.title = ta.value; changed(); });
    ta.addEventListener("focus", () => activate(m.dataset.id));
    const row = document.createElement("div"); row.className = "row";
    const del = document.createElement("button"); del.className = "del"; del.textContent = "메모 삭제";
    del.addEventListener("click", () => { m.replaceWith(...m.childNodes); renderMemos(); changed(); });
    row.append(document.createElement("span"), del);
    card.append(q, ta, row); memosEl.append(card);
    if (m.dataset.id === focusId) setTimeout(() => ta.focus(), 0);
  });
}
function activate(id) {
  doc.querySelectorAll("mark.memo").forEach(m => m.classList.toggle("active", m.dataset.id === id));
  memosEl.querySelectorAll(".card").forEach(c => c.classList.toggle("active", c.dataset.id === id));
}
doc.addEventListener("click", e => {
  const m = e.target.closest("mark.memo");
  if (m) { activate(m.dataset.id); const c = memosEl.querySelector(`[data-id="${m.dataset.id}"]`); if (c) c.scrollIntoView({block: "nearest"}); }
});

// ---------- 찾아 바꾸기 ----------
const findBar = document.getElementById("findBar");
function toggleFind(show) { findBar.classList.toggle("show", show); if (show) document.getElementById("findText").focus(); }
document.getElementById("findBtn").addEventListener("click", () => toggleFind(!findBar.classList.contains("show")));
document.getElementById("findClose").addEventListener("click", () => toggleFind(false));
document.getElementById("replAll").addEventListener("click", () => {
  const from = document.getElementById("findText").value, to = document.getElementById("replText").value;
  const info = document.getElementById("findInfo");
  if (!from) { info.textContent = "찾을 말을 입력해 주세요."; return; }
  let n = 0;
  const walker = document.createTreeWalker(doc, NodeFilter.SHOW_TEXT);
  const nodes = []; while (walker.nextNode()) nodes.push(walker.currentNode);
  nodes.forEach(t => { const parts = t.nodeValue.split(from); if (parts.length > 1) { n += parts.length - 1; t.nodeValue = parts.join(to); } });
  info.textContent = n ? `${n}곳을 바꿨어요.` : "찾는 말이 없어요.";
  if (n) changed();
});

// ---------- 자동 저장 ----------
let saveTimer = null;
function store(get, set) { try { return set === undefined ? localStorage.getItem(get) : localStorage.setItem(get, set); } catch (e) { return null; } }
function changed() {
  updateCount();
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    store(KEY, doc.innerHTML);
    document.getElementById("saved").textContent = "브라우저에 자동 저장됨 " + new Date().toLocaleTimeString("ko-KR");
  }, 600);
}
doc.addEventListener("input", () => { changed(); if (memosEl.children.length !== doc.querySelectorAll("mark.memo").length) renderMemos(); });
function updateCount() {
  const t = doc.innerText.replace(/\s/g, "");
  document.getElementById("count").textContent = `글자 수 ${t.length.toLocaleString()}자 (공백 제외)`;
}
const savedHtml = store(KEY);
if (savedHtml && savedHtml !== ORIGINAL) {
  const bar = document.getElementById("restoreBar"); bar.classList.add("show");
  document.getElementById("restoreYes").onclick = () => { doc.innerHTML = savedHtml; renderMemos(); updateCount(); bar.classList.remove("show"); };
  document.getElementById("restoreNo").onclick = () => { store(KEY, ORIGINAL); bar.classList.remove("show"); };
}

// ---------- 저장 ----------
function download(name, data, type) {
  const blob = new Blob([data], {type});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}
const EXPORT_CSS = `body{font-family:"Noto Serif KR","바탕",Batang,serif;max-width:720px;margin:40px auto;padding:0 24px;line-height:1.85;color:#222;word-break:keep-all}
h1,h2,h3,h4{font-family:"Noto Sans KR","맑은 고딕",sans-serif;line-height:1.4}
.justify{text-align:justify}.center{text-align:center}.right{text-align:right}
blockquote{border-left:3px solid #ccc;margin:0 0 1em;padding:.2em 1em;color:#555}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px 10px;text-align:left;vertical-align:top}
figure{text-align:center}img{max-width:100%}
.memo{background:#ffe58f}.memo-ref{color:#b07800;font-size:.75em}
.memo-list{margin-top:3em;border-top:1px solid #ccc;padding-top:1em;font-size:.92em}`;
function exportBody() {
  // 메모 표시는 번호 붙은 형광 표시로, 메모 내용은 문서 끝 목록으로
  const clone = doc.cloneNode(true);
  const notes = [];
  clone.querySelectorAll("mark.memo").forEach((m, i) => {
    const span = document.createElement("span");
    span.className = "memo"; span.style.background = "#ffe58f"; span.append(...m.childNodes);
    const sup = document.createElement("sup"); sup.className = "memo-ref"; sup.textContent = `[메모${i + 1}]`;
    m.replaceWith(span, sup);
    notes.push(`<li><b>메모${i + 1}</b> “${escapeHtml(span.textContent)}” — ${escapeHtml(m.dataset.note || "")}</li>`);
  });
  let html = clone.innerHTML;
  if (notes.length) html += `<div class="memo-list"><h3>메모</h3><ol>${notes.join("")}</ol></div>`;
  return html;
}
function escapeHtml(s) { return s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c])); }
document.getElementById("saveHtml").addEventListener("click", () => {
  download(TITLE + ".html", `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>${escapeHtml(TITLE)}</title><style>${EXPORT_CSS}</style></head><body>${exportBody()}</body></html>`, "text/html");
});
document.getElementById("saveDoc").addEventListener("click", () => {
  const html = `<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word" xmlns="http://www.w3.org/TR/REC-html40"><head><meta charset="utf-8"><title>${escapeHtml(TITLE)}</title><style>${EXPORT_CSS}</style></head><body>${exportBody()}</body></html>`;
  download(TITLE + ".doc", "﻿" + html, "application/msword");
});
document.getElementById("copyText").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(doc.innerText); flash("글자를 복사했어요."); }
  catch (e) { const r = document.createRange(); r.selectNodeContents(doc); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); document.execCommand("copy"); s.removeAllRanges(); flash("글자를 복사했어요."); }
});
document.getElementById("printBtn").addEventListener("click", () => window.print());

// ---------- 단축키 ----------
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "h") { e.preventDefault(); toggleFind(true); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); document.getElementById("saveHtml").click(); }
});

let flashTimer = null;
function flash(msg) {
  const s = document.getElementById("saved"); s.textContent = msg; s.style.color = "#b33";
  clearTimeout(flashTimer); flashTimer = setTimeout(() => { s.style.color = ""; s.textContent = ""; }, 2500);
}

renderMemos(); updateCount(); refresh();
</script>
</body>
</html>
"""


def build_editor(body_html: str, title: str = "PDFlow") -> str:
    """추출 결과 본문(HTML)을 넣은 편집기 페이지를 만든다."""
    return (
        TEMPLATE.replace("__TITLE_JSON__", json.dumps(title, ensure_ascii=False).replace("<", "\\u003c"))
        .replace("__TITLE__", html_lib.escape(title))
        .replace("__BODY__", body_html)
    )
