/* PDFlow 엔진 (브라우저용) — 파이썬 pdflow.py 의 규칙을 그대로 옮긴 것.
   입력: 쪽마다 글자 목록 [{t, x0, x1, top, bottom, size, bold}] 와 쪽 크기
   출력: 블록 목록 -> HTML / 마크다운 / 텍스트 */
(function (root) {
  "use strict";
  const B_ON = "\u0001", B_OFF = "\u0002";
  const plain = (s) => s.replace(/[\u0001\u0002]/g, "");
  const median = (a) => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : 0; };
  const BOLD_RE = /(bold|black|heavy|semibold|demibold|extrabold|ultrabold|bd$|ebd|cbd|sb$|-b$|,b$|_b$)/i;
  const UNMAPPED_RE = /[-�]|[\udb80-\udbff][\udc00-\udfff]/g;

  // ---------- 1. 글자 정리 ----------
  function cleanChars(chars, stats) {
    // 가짜 굵게: 같은 글자를 1.5pt 안쪽으로 비껴 두 번 찍은 것 -> 하나만 남김
    const grid = new Map(), out = [];
    const cell = (x, y) => Math.floor(x / 2) + "," + Math.floor(y / 2);
    for (const c of chars) {
      const t = c.t.replace(UNMAPPED_RE, "");
      if (!t) { stats["깨진 기호 제거"] = (stats["깨진 기호 제거"] || 0) + 1; continue; }
      if (t.trim()) {
        const gx = Math.floor(c.x0 / 2), gy = Math.floor(c.top / 2);
        let dup = false;
        for (let dx = -1; dx <= 1 && !dup; dx++) for (let dy = -1; dy <= 1 && !dup; dy++)
          for (const o of grid.get((gx + dx) + "," + (gy + dy)) || [])
            if (o.t === t && Math.abs(o.x0 - c.x0) <= 1.5 && Math.abs(o.top - c.top) <= 1.5) { dup = true; break; }
        if (dup) { stats["겹친 글자 제거"] = (stats["겹친 글자 제거"] || 0) + 1; continue; }
        const k = cell(c.x0, c.top); if (!grid.has(k)) grid.set(k, []); grid.get(k).push({ t, x0: c.x0, top: c.top });
      }
      out.push({ ...c, t });
    }
    return out;
  }

  // ---------- 2. 줄 조각 ----------
  function segmentText(chars, markBold) {
    const solid = chars.filter((c) => c.t.trim());
    if (!solid.length) return "";
    const explicit = solid.length < chars.length;
    const size = median(solid.map((c) => c.size)) || 10;
    let threshold;
    if (explicit) threshold = 0.6 * size;
    else {
      threshold = 0.25 * size;
      const g = [];
      for (let i = 1; i < solid.length; i++) { const d = solid[i].x0 - solid[i - 1].x1; if (d >= 0) g.push(d); }
      g.sort((a, b) => a - b);
      if (g.length >= 3) {
        const jumps = g.slice(1).map((v, i) => v - g[i]);
        const big = Math.max(...jumps);
        if (big >= 0.08 * size) {
          const i = jumps.findIndex((j) => j >= Math.max(0.08 * size, 0.4 * big));
          threshold = Math.max((g[i] + g[i + 1]) / 2, 0.15 * size);
        }
      }
    }
    let out = "", prev = null, spaced = false, bold = false;
    for (const c of chars) {
      if (!c.t.trim()) { spaced = true; continue; }
      if (prev && (spaced || c.x0 - prev.x1 > threshold)) out += " ";
      if (markBold && !!c.bold !== bold) { bold = !bold; out += bold ? B_ON : B_OFF; }
      out += c.t; prev = c; spaced = false;
    }
    if (bold) out += B_OFF;
    return out;
  }

  function makeSegment(chars, page, row, markBold) {
    const text = segmentText(chars, markBold);
    if (!plain(text).trim()) return null;
    const solid = chars.filter((c) => c.t.trim());
    return {
      kind: "line", page, row, column: 0,
      x0: Math.min(...solid.map((c) => c.x0)), x1: Math.max(...solid.map((c) => c.x1)),
      top: Math.min(...solid.map((c) => c.top)), bottom: Math.max(...solid.map((c) => c.bottom)),
      text, size: Math.round(median(solid.map((c) => c.size)) * 10) / 10,
      bold: solid.filter((c) => c.bold).length / solid.length >= 0.6,
      trail: !chars[chars.length - 1].t.trim(),
    };
  }

  function pageItems(chars, page, markBold) {
    const items = [];
    const mid = (c) => (c.top + c.bottom) / 2;
    const sorted = [...chars].sort((a, b) => mid(a) - mid(b) || a.x0 - b.x0);
    const rows = [];
    for (const c of sorted) {
      if (rows.length) {
        const ref = rows[rows.length - 1];
        const refMid = median(ref.slice(-8).map(mid));
        if (Math.abs(mid(c) - refMid) <= Math.max(1.5, 0.4 * c.size)) { ref.push(c); continue; }
      }
      rows.push([c]);
    }
    for (const row of rows) {
      row.sort((a, b) => a.x0 - b.x0);
      const key = Math.round(median(row.map((c) => c.bottom)) * 100) / 100;
      let seg = [], last = null;
      for (const c of row) {
        if (c.t.trim()) {
          if (last) {
            const size = Math.max(c.size, last.size, 1), gap = c.x0 - last.x1;
            const styleBreak = !!c.bold !== !!last.bold && gap > size;
            if (gap > Math.max(1.8 * size, 12) || styleBreak) {
              const it = makeSegment(seg, page, key, markBold); if (it) items.push(it); seg = [];
            }
          }
          last = c;
        }
        seg.push(c);
      }
      const it = makeSegment(seg, page, key, markBold); if (it) items.push(it);
    }
    return items;
  }

  // ---------- 2-1. 선이 그어진 표 ----------
  // edges: 쪽 위에 그려진 선 [{x0, x1, top, bottom}] -> 가로선·세로선으로 격자를 만들고 칸마다 글자를 모은다
  function findTables(edges) {
    const H = [], V = [];
    for (const e of edges || []) {
      const w = e.x1 - e.x0, h = e.bottom - e.top;
      if (h < 1.5 && w >= 6) H.push({ y: (e.top + e.bottom) / 2, x0: e.x0, x1: e.x1 });
      else if (w < 1.5 && h >= 6) V.push({ x: (e.x0 + e.x1) / 2, y0: e.top, y1: e.bottom });
    }
    const snap = (arr, key) => { arr.sort((a, b) => a[key] - b[key]); let grp = []; const flush = () => { const m = grp.reduce((s, a) => s + a[key], 0) / grp.length; grp.forEach((a) => (a[key] = m)); grp = []; };
      for (const a of arr) { if (grp.length && a[key] - grp[grp.length - 1][key] > 2.5) flush(); grp.push(a); } if (grp.length) flush(); };
    snap(H, "y"); snap(V, "x");
    const join = (arr, key, a0, a1) => { arr.sort((a, b) => a[key] - b[key] || a[a0] - b[a0]); const out = [];
      for (const a of arr) { const l = out[out.length - 1]; if (l && Math.abs(l[key] - a[key]) < 0.5 && a[a0] <= l[a1] + 3) l[a1] = Math.max(l[a1], a[a1]); else out.push({ ...a }); } return out; };
    const hs = join(H, "y", "x0", "x1"), vs = join(V, "x", "y0", "y1");
    // 서로 닿는 선끼리 한 묶음
    const segs = [...hs.map((h) => ({ h })), ...vs.map((v) => ({ v }))], parent = segs.map((_, i) => i);
    const find = (i) => (parent[i] === i ? i : (parent[i] = find(parent[i])));
    hs.forEach((h, i) => vs.forEach((v, k) => {
      if (v.x >= h.x0 - 2 && v.x <= h.x1 + 2 && h.y >= v.y0 - 2 && h.y <= v.y1 + 2) parent[find(i)] = find(hs.length + k);
    }));
    const comps = new Map();
    segs.forEach((s, i) => { const r = find(i); if (!comps.has(r)) comps.set(r, []); comps.get(r).push(s); });
    const tables = [];
    for (const c of comps.values()) {
      const ch = c.filter((s) => s.h).map((s) => s.h), cv = c.filter((s) => s.v).map((s) => s.v);
      if (ch.length < 2 || cv.length < 2) continue;
      const ys = [...new Set(ch.map((h) => +h.y.toFixed(1)))].sort((a, b) => a - b);
      const rows = [];
      for (let i = 1; i < ys.length; i++) {
        const t = ys[i - 1], b = ys[i]; if (b - t < 4) continue;
        const mid = (t + b) / 2;
        const xs = [...new Set(cv.filter((v) => v.y0 <= mid && v.y1 >= mid).map((v) => +v.x.toFixed(1)))].sort((a, b) => a - b);
        const cells = []; for (let k = 1; k < xs.length; k++) if (xs[k] - xs[k - 1] > 4) cells.push({ x0: xs[k - 1], x1: xs[k], top: t, bottom: b });
        if (cells.length) rows.push(cells);
      }
      if (rows.length < 2 && !rows.some((r) => r.length >= 2)) continue;
      const all = rows.flat();
      tables.push({ rows, x0: Math.min(...all.map((a) => a.x0)), x1: Math.max(...all.map((a) => a.x1)), top: Math.min(...all.map((a) => a.top)), bottom: Math.max(...all.map((a) => a.bottom)) });
    }
    return tables;
  }
  function cellText(chars) {
    if (!chars.length) return "";
    const mid = (c) => (c.top + c.bottom) / 2, lines = [];
    for (const c of [...chars].sort((a, b) => mid(a) - mid(b) || a.x0 - b.x0)) {
      const l = lines[lines.length - 1];
      if (l && Math.abs(mid(c) - median(l.slice(-8).map(mid))) <= Math.max(1.5, 0.4 * c.size)) l.push(c); else lines.push([c]);
    }
    // 칸 안의 줄바꿈은 일단 \n 으로 남겨 두었다가, 본문과 같은 규칙(Joiner)으로 붙일지 띄울지 정한다
    return lines.map((l) => plain(segmentText(l.sort((a, b) => a.x0 - b.x0), false)).trim()).filter(Boolean).join("\n");
  }
  function tableItems(chars, edges, page) {
    const items = [], used = new Set();
    const inBox = (c, b) => { const x = (c.x0 + c.x1) / 2, y = (c.top + c.bottom) / 2; return x >= b.x0 - 1 && x <= b.x1 + 1 && y >= b.top - 1 && y <= b.bottom + 1; };
    for (const t of findTables(edges)) {
      const inside = chars.filter((c) => inBox(c, t));
      let rows = t.rows.map((r) => r.map((cell) => cellText(inside.filter((c) => inBox(c, cell)))));
      rows = rows.filter((r) => r.some(Boolean));
      if (!rows.length) continue;
      const w = Math.max(...rows.map((r) => r.length));
      rows = rows.map((r) => [...r, ...Array(w - r.length).fill("")]);
      const keep = [...Array(w).keys()].filter((j) => rows.some((r) => r[j]));
      rows = rows.map((r) => keep.map((j) => r[j]));
      if (rows.length < 2 || keep.length < 2) continue;       // 글상자 테두리처럼 칸이 하나뿐이면 표가 아님
      inside.forEach((c) => used.add(c));
      items.push({ kind: "table", page, rows, row: t.top, column: 0, x0: t.x0, x1: t.x1, top: t.top, bottom: t.bottom });
    }
    return { items, rest: chars.filter((c) => !used.has(c)) };
  }

  // ---------- 3. 머리글·바닥글·쪽번호 ----------
  const PAGE_NUM_RE = /^\s*(?:[-–—·•|]\s*)?(?:p\.?\s*|page\s*)?\d{1,4}(?:\s*\/\s*\d{1,4})?(?:\s*쪽)?(?:\s*[-–—·•|])?\s*$/i;
  const EDGE_NUM_RE = /^\s*(\d{1,4})(?!\d)|(?<!\d)(\d{1,4})\s*$/;
  const normKey = (t) => t.replace(/\s+/g, "").replace(/\d+/g, "#");

  function removeHeaderFooter(pages, heights, widths) {
    const n = pages.length, need = Math.max(2, Math.round(n * 0.3));
    const margin = [];
    pages.forEach((items, i) => items.forEach((it) => {
      if (it.kind !== "line") return;
      const t = plain(it.text);
      if (it.kind === "line" && t.length <= 80 && it.x1 - it.x0 < widths[i] * 0.6 &&
          (it.bottom < heights[i] * 0.12 || it.top > heights[i] * 0.88)) margin.push([i, it, t]);
    }));
    const keyPages = {}, offPages = {};
    for (const [i, it, t] of margin) {
      (keyPages[normKey(t)] ||= new Set()).add(i);
      const m = t.match(EDGE_NUM_RE);
      if (m) (offPages[(+(m[1] || m[2]) - i) + "|" + (it.top > heights[i] / 2)] ||= new Set()).add(i);
    }
    let removed = 0;
    for (const [i, it, t] of margin) {
      const repeated = keyPages[normKey(t)].size >= need;
      const m = t.match(EDGE_NUM_RE);
      const numbered = m ? offPages[(+(m[1] || m[2]) - i) + "|" + (it.top > heights[i] / 2)].size >= need : false;
      if (repeated || numbered || PAGE_NUM_RE.test(t)) { pages[i].splice(pages[i].indexOf(it), 1); removed++; }
    }
    return removed;
  }

  // ---------- 4. 읽는 순서 (2단) ----------
  const byPos = (a, b) => a.row - b.row || a.x0 - b.x0;
  function orderPage(items, width, detect) {
    if (!detect || !items.length) return [[...items].sort(byPos), false];
    const mid = width / 2, tol = width * 0.03;
    const left = items.filter((it) => it.x1 <= mid + tol && it.x0 < mid);
    const right = items.filter((it) => it.x0 >= mid - tol && it.x1 > mid);
    const span = items.filter((it) => !left.includes(it) && !right.includes(it));
    const two = left.length >= 6 && right.length >= 6 &&
      median(left.map((i) => i.x1 - i.x0)) >= width * 0.25 && median(right.map((i) => i.x1 - i.x0)) >= width * 0.25 &&
      span.length <= 0.3 * items.length;
    if (!two) return [[...items].sort(byPos), false];
    left.forEach((it) => (it.column = 1)); right.forEach((it) => (it.column = 2));
    let L = left.sort(byPos), R = right.sort(byPos);
    const out = [];
    for (const s of span.sort(byPos)) {
      out.push(...L.filter((i) => i.top < s.top), ...R.filter((i) => i.top < s.top));
      L = L.filter((i) => i.top >= s.top); R = R.filter((i) => i.top >= s.top);
      out.push(s);
    }
    return [[...out, ...L, ...R], true];
  }

  // ---------- 5. 항목·내용 배치 -> 표 ----------
  // 나란히 놓인 글상자 두 개(왼쪽 상자 / 오른쪽 상자)는 표가 아니라 두 단의 글이다.
  // 한 줄에 조각이 둘이고, 양쪽 모두 폭이 넓은 줄이 3줄 이상 이어지면 왼쪽 상자를 다 읽고 오른쪽 상자를 읽는다.
  function textColumns(groups, j, width) {
    const g = groups[j], L = g[0], R = g[1];
    if (g.length !== 2 || R.x0 <= L.x1) return null;
    const gutter = (L.x1 + R.x0) / 2, onLeft = (x) => x.x1 <= gutter + 2, onRight = (x) => x.x0 >= gutter - 2;
    const run = [g]; let k = j + 1;
    while (k < groups.length) {
      const h = groups[k], last = run[run.length - 1];
      if (h[0].kind !== "line" || h.length > 2) break;
      const size = Math.max(...last.map((x) => x.size));
      if (Math.min(...h.map((x) => x.top)) - Math.max(...last.map((x) => x.bottom)) > 3 * size) break;
      if (!h.every((x) => onLeft(x) || onRight(x))) break;
      if (h.length === 2 && !(onLeft(h[0]) && onRight(h[1]))) break;
      run.push(h); k++;
    }
    const lefts = run.flatMap((r) => r.filter(onLeft)), rights = run.flatMap((r) => r.filter((x) => !onLeft(x)));
    // 상자 안에는 짧은 줄(문단 끝)도 섞이므로 '긴 쪽 4분의 1' 줄의 폭으로 판단
    const wide = (a) => { if (!a.length) return false; const w = a.map((x) => x.x1 - x.x0).sort((x, y) => x - y); return w[Math.floor(w.length * 0.75)] >= 0.26 * width; };
    if (run.filter((r) => r.length === 2).length < 3 || !wide(lefts) || !wide(rights)) return null;
    lefts.forEach((x) => (x.column = 1)); rights.forEach((x) => (x.column = 2));
    return { items: [...lefts, ...rights], next: k };
  }

  function groupKV(items, width, stats) {
    const groups = [];
    for (const it of items) {
      const g = groups[groups.length - 1];
      if (g && it.kind === "line" && g[0].kind === "line" && g[0].row === it.row) g.push(it); else groups.push([it]);
    }
    const out = [];
    for (let j = 0; j < groups.length;) {
      const g = groups[j], n = g.length;
      if (n === 2 && g[0].kind === "line" && g[0].column === 0) {
        const tc = textColumns(groups, j, width);
        if (tc) { out.push(...tc.items); stats["나란한 글상자"] = (stats["나란한 글상자"] || 0) + 1; j = tc.next; continue; }
      }
      if (n >= 2 && g[0].kind === "line" && g[0].column === 0) {
        const run = [g]; let k = j + 1;
        while (k < groups.length) {
          const h = groups[k], last = run[run.length - 1];
          const size = Math.max(...last.map((x) => x.size));
          if (h[0].kind !== "line" || h[0].top - Math.max(...last.map((x) => x.bottom)) > 3 * size) break;
          if (h.length === n && Math.abs(h[0].x0 - g[0].x0) < 8) run.push(h);
          else if (h.length === 1 && h[0].x0 > last[0].x1 + 5 && last.length === n) run.push(h);
          else break;
          k++;
        }
        if (run.filter((r) => r.length === n).length >= 2) {
          const rows = [];
          for (const r of run) {
            if (r.length === n) rows.push(r.map((x) => plain(x.text).trim()));
            else rows[rows.length - 1][n - 1] += " " + plain(r[0].text).trim();
          }
          const cells = run.flat();
          out.push({ kind: n === 2 ? "kv" : "table", page: g[0].page, rows, row: g[0].row, column: 0,
            x0: Math.min(...cells.map((x) => x.x0)), x1: Math.max(...cells.map((x) => x.x1)),
            top: g[0].top, bottom: Math.max(...cells.map((x) => x.bottom)) });
          stats["항목·내용 표"] = (stats["항목·내용 표"] || 0) + 1;
          j = k; continue;
        }
      }
      out.push(...g); j++;
    }
    return out;
  }

  // ---------- 6. 띄어쓰기 보정 ----------
  const UNITS = "학년도|학년|학기|교시|시간|개월|퍼센트|페이지|년|월|일|시|분|초|인|명|개|점|회|차|번|주|장|절|쪽|원|만|억|층|호|세|살|권|건|곳|배|위|등";
  const AFTER = "(?=$|[^가-힣]|당|간|도|째|까지|부터|의|에|은|는|이|가|을|를|로|과|와|씩|짜리|이내|이상|이하|정도|동안|부|중|전|후|말|초)";
  const NUM_UNIT_RE = new RegExp(`(\\d)\\s+(?=(?:${UNITS})${AFTER})`, "g");
  function fixSpacing(text, cnt) {
    const sub = (re, rep, label) => { text = text.replace(re, (...a) => { cnt[label] = (cnt[label] || 0) + 1; return typeof rep === "function" ? rep(...a) : rep.replace("$1", a[1]); }); };
    sub(/[ \t 　]{2,}/g, " ", "겹친 공백");
    sub(/(?<![가-힣])((?:[가-힣] ){3,}[가-힣])(?![가-힣])/g, (m) => m.replace(/ /g, ""), "글자 사이 공백");
    sub(NUM_UNIT_RE, "$1", "숫자+단위 공백");
    sub(/\s+([,.:;!?%)\]}」』])/g, "$1", "문장부호 앞 공백");
    sub(/([(\[{「『])\s+/g, "$1", "여는 괄호 뒤 공백");
    return text.trim();
  }

  // ---------- 7. 줄 잇기 ----------
  const JOSA = new Set(("은 는 이 가 을 를 의 에 와 과 로 도 만 요 다 며 고 서 게 지 죠 나 랑 께 엔 야 여 라 란 든 " +
    "에서 에게 으로 까지 부터 처럼 보다 께서 이다 이며 이고 이나 이라 이란 라고 마다 조차 밖에 한테 이랑 " +
    "입니다 습니다 니다 합니다 됩니다 했습니다 했다 한다 하다 하는 하고 하며 해서 하여 되어 되는 되었다 된다 시오 " +
    "들 들은 들이 들을 들의 들에 들에게 들과 들도 들로 들만 다면 다는 다고 다가 다니").split(" "));
  const ENDING_PREFIX = ["습니다", "니다", "입니다", "합니다", "됩니다", "했습니다", "하였", "되었", "였다", "었다", "겠다"];
  const SINGLE = new Set("할 될 갈 볼 올 해 그 이 저 수 것 더 잘 못 안 또 꼭 좀 한 두 세 네 각 전 총 약 및 등 데 때 줄 듯 뿐 채 건 걸 게 곳 분 개 번 왜 늘 곧 참 막 큰 새 첫 온 단 내 제 너 날 땅 집 차 책 길 일 말 눈 손 물 불 산 강".split(" "));
  const R_SINGLE = new Set("수 것 더 잘 못 안 또 꼭 좀 등 및 때 줄 듯 뿐 채 곳 번 중".split(" "));
  const WORD_FINAL = new Set("은는이가을를의에로며고서게한할될된던와과도만");
  const core = (t) => t.replace(/^[^가-힣A-Za-z0-9]+|[^가-힣A-Za-z0-9]+$/g, "");

  class Joiner {
    constructor(lines) {
      this.vocab = new Map();
      for (const it of lines) {
        const toks = plain(it.text).split(/\s+/).filter(Boolean);
        for (const t of toks.slice(1, -1)) { const c = core(t); if (c) this.vocab.set(c, (this.vocab.get(c) || 0) + 1); }
      }
      this.prefixes = new Set();
      for (const w of this.vocab.keys()) for (let k = 2; k <= w.length; k++) this.prefixes.add(w.slice(0, k));
      this.prior = { join: 0, space: 0 };
    }
    decide(prev, left, right) {
      if (prev.trail) return "space";
      const lt = left.split(/\s+/).filter(Boolean).pop() || "", rt = right.split(/\s+/).filter(Boolean)[0] || "";
      const L = core(lt), R = core(rt);
      if (!L || !R || !/[가-힣]$/.test(lt) || !/^[가-힣]/.test(rt)) return "space";
      if (L.length >= 2 && "게고어아지도".includes(L.at(-1)) && "되하있없주보싶않못".includes(R[0])) return "space";
      if (JOSA.has(R) || ENDING_PREFIX.some((p) => R.startsWith(p))) return "join";
      const J = L + R;
      for (let k = J.length; k > L.length; k--) {
        const piece = J.slice(0, k);
        if (this.vocab.get(piece) || (k >= L.length + 1 + (L.length > 1 ? 1 : 0) && this.prefixes.has(piece))) return "join";
      }
      if ((L.length > 1 && this.vocab.get(L)) || (L.length === 1 && SINGLE.has(L))) return "space";
      if (this.vocab.get(R) || (R.length === 1 && R_SINGLE.has(R))) return "space";
      if (L.length >= 2 && WORD_FINAL.has(L.at(-1))) return "space";
      return null;
    }
    fallback(lt) {
      const total = this.prior.join + this.prior.space;
      if (!total || this.prior.join / total < 0.25) return "space";
      const c = core(lt), last = c.at(-1) || " ";
      if (c.length >= 2 && last >= "가" && last <= "힣" && [4, 8].includes((last.charCodeAt(0) - 0xac00) % 28)) return "space";
      return "join";
    }
    join(left, right, prev) {
      const pl = plain(left), pr = plain(right);
      if (!pl.trim() || !pr.trim()) return left + right;
      if (/[A-Za-z]-$/.test(pl) && /^[a-z]/.test(pr)) return left.replace(/-(\u0002?)$/, "$1") + right;
      const d = this.decide(prev, pl, pr) || this.fallback(pl.split(/\s+/).filter(Boolean).pop() || "");
      return left + (d === "join" ? "" : " ") + right;
    }
  }

  // ---------- 8. 블록 만들기 ----------
  const BULLET_RE = /^\s*([•●○◦▪■□◆◇▶▷►‣∙·\-–*※]|\(?\d{1,2}[.)]|[①-⑳]|[가-하][.)]|[a-zA-Z][.)])\s*/;
  const SYMBOL_BULLET_RE = /^\s*([•●○◦▪■□◆◇▶▷►‣∙·\-–*※]|[①-⑳])/;
  const SENT_END_RE = /([.!?。…]|다|요|음|함|됨|임)["'”’)\]]*$/;

  function buildBlocks(ordered, widths, opts, stats) {
    const lines = ordered.flat().filter((i) => i.kind === "line");
    const sc = new Map();
    for (const it of lines) sc.set(it.size, (sc.get(it.size) || 0) + plain(it.text).length);
    const body = [...sc.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || 10;
    const hSizes = [...new Set(lines.filter((i) => i.size >= body * 1.15).map((i) => i.size))].sort((a, b) => b - a);
    const sizeLevel = new Map(hSizes.map((s, i) => [s, Math.min(i + 1, 3)]));
    const boldLevel = Math.min(hSizes.length + 1, 4);

    const gaps = [];
    for (const page of ordered) {
      const ls = page.filter((i) => i.kind === "line");
      for (let i = 1; i < ls.length; i++) {
        const a = ls[i - 1], b = ls[i], g = b.top - a.bottom;
        if (a.column === b.column && Math.abs(a.size - b.size) < 0.6 && g >= 0 && g < 2 * a.size) gaps.push(g);
      }
    }
    const paraGap = (gaps.length ? median(gaps) : body * 0.4) * 1.6 + 1;

    const xs0 = {}, xs1 = {};
    for (const it of lines) { const k = it.page + "|" + it.column; (xs0[k] ||= []).push(Math.round(it.x0)); (xs1[k] ||= []).push(Math.round(it.x1)); }
    const second = (xs, fromRight) => { const s = [...xs].sort((a, b) => (fromRight ? b - a : a - b)); return s.length >= 2 ? s[1] : s[0]; };
    const leftEdge = {}, rightEdge = {};
    for (const k in xs0) { leftEdge[k] = second(xs0[k], false); rightEdge[k] = second(xs1[k], true); }
    const kOf = (l) => l.page + "|" + l.column;
    // 줄이 오른쪽 끝까지 찼는가: 한 단이면 쪽 폭의 12%, 좁은 단(2단·글상자)이면 그 단 폭의 12%까지 봐준다
    const isFull = (l) => {
      const R = rightEdge[kOf(l)] ?? l.x1, L = leftEdge[kOf(l)] ?? l.x0;
      return l.x1 >= R - 0.12 * (l.column ? R - L : widths[l.page - 1]);
    };
    const alignOf = (l) => {
      if (!opts.keepStyle) return "left";
      const w = widths[l.page - 1], L = leftEdge[kOf(l)] ?? l.x0, R = rightEdge[kOf(l)] ?? l.x1;
      if (isFull(l) && l.x0 <= L + 0.04 * w) return "justify";
      if (Math.abs((l.x0 + l.x1) / 2 - (L + R) / 2) <= 0.04 * w && l.x0 > L + 0.04 * w) return "center";
      if (Math.abs(l.x1 - R) <= 0.03 * w && l.x0 > L + 0.25 * w) return "right";
      return "left";
    };
    const indented = (l) => l.x0 > (leftEdge[kOf(l)] ?? l.x0) + 0.6 * l.size;

    const headingLevel = (it) => {
      if (!opts.headings) return 0;
      const t = plain(it.text);
      if (sizeLevel.has(it.size) && t.length <= 80 && !(t.length > 25 && SENT_END_RE.test(t))) return sizeLevel.get(it.size);
      if (it.bold && t.length <= 40 && !isFull(it) && it.size >= body * 0.95 && !BULLET_RE.test(t) &&
          !SENT_END_RE.test(t) && !/["“”'‘’?!,]/.test(t)) return boldLevel;
      return 0;
    };

    const joiner = new Joiner(lines);
    for (let i = 1; i < lines.length; i++) {
      const a = lines[i - 1], b = lines[i];
      if (a.page === b.page && a.column === b.column && isFull(a)) {
        const d = joiner.decide(a, plain(a.text), plain(b.text)); if (d) joiner.prior[d]++;
      }
    }

    const blocks = []; let prev = null;
    const add = (k, v) => (stats[k] = (stats[k] || 0) + v);
    for (const page of ordered) {
      if (opts.pageMarkers && page.length) { blocks.push({ kind: "page", page: page[0].page }); prev = null; }
      for (const it of page) {
        if (it.kind === "image") { blocks.push({ kind: "image", page: it.page, src: it.src }); prev = null; continue; }
        if (it.kind === "kv" || it.kind === "table") {
          const rows = it.rows.map((r) => r.map((c) => String(c).split("\n").reduce((a, b) => (a ? joiner.join(a, b, { trail: false }) : b), "")));
          const last = blocks[blocks.length - 1];
          // 쪽이 바뀌며 잘린 표(바로 앞 쪽 끝의 표와 칸 수가 같음)는 하나로 이어 붙임
          if (it.kind === "table" && last && last.kind === "table" && last.page === it.page - 1 && last.rows[0].length === rows[0].length) {
            last.rows.push(...rows); last.page = it.page; add("이어 붙인 표", 1); prev = null; continue;
          }
          blocks.push({ kind: it.kind, rows, page: it.page }); if (it.kind === "table") add("표", 1); prev = null; continue; }
        const text = it.text, t = plain(text);
        const bullet = BULLET_RE.test(t), weak = bullet && !SYMBOL_BULLET_RE.test(t);
        const last = blocks[blocks.length - 1];
        if (opts.mergeLines && prev && last && (last.kind === "paragraph" || last.kind === "list") &&
            (!bullet || (weak && !SENT_END_RE.test(plain(prev.text)))) && isFull(prev)) {
          const same = prev.page === it.page && prev.column === it.column;
          const unfinished = !SENT_END_RE.test(plain(prev.text));
          const sameSize = Math.abs(prev.size - it.size) < 0.6;
          let close;
          if (same) {
            const gap = it.top - prev.bottom;
            close = gap >= 0 && gap <= paraGap * (sameSize ? 1 : 1.8);
            if (!unfinished && indented(it) && !indented(prev)) close = false;
          } else close = unfinished;
          if (last.kind === "list") close = close && it.x0 > prev.x0 - 2;
          if (close && (sameSize || unfinished)) { last.text = joiner.join(last.text, text, prev); add("이어 붙인 줄", 1); prev = it; continue; }
        }
        const lvl = headingLevel(it);
        if (lvl) {
          if (prev && last && last.kind === "heading" && last.level === lvl && prev.page === it.page && it.top - prev.bottom >= 0 && it.top - prev.bottom <= paraGap) last.text += " " + t.trim();
          else { blocks.push({ kind: "heading", text: t.trim(), level: lvl, page: it.page, align: alignOf(it) }); add("제목", 1); }
          prev = it; continue;
        }
        if (bullet) { blocks.push({ kind: "list", text, page: it.page }); add("목록", 1); }
        else blocks.push({ kind: "paragraph", text, page: it.page, align: alignOf(it) });
        prev = it;
      }
    }
    return blocks;
  }

  // ---------- 9. 출력 ----------
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tidy = (t) => t.split(B_OFF + B_ON).join("").split(B_OFF + " " + B_ON).join(" ");
  function wrapBold(text, open, close, e = (s) => s) {
    text = tidy(text);
    return text.replace(/\u0001([^\u0002]*)\u0002|([^\u0001\u0002]+)/g, (m, b, p) => {
      if (p !== undefined) return e(p);
      const lead = b.match(/^\s*/)[0], trail = b.match(/\s*$/)[0], c = b.trim();
      return c ? lead + open + e(c) + close + trail : e(b);
    }).replace(/[\u0001\u0002]/g, "");
  }
  function splitBullet(text) {
    const p = plain(text), m = p.match(BULLET_RE);
    if (!m) return ["", text];
    let count = 0, idx = 0, open = false;
    while (idx < text.length && count < m[0].length) {
      const ch = text[idx];
      if (ch === B_ON) open = true; else if (ch === B_OFF) open = false; else count++;
      idx++;
    }
    return [m[1], (open ? B_ON : "") + text.slice(idx)];
  }
  const listMark = (m) => (/^(\(?\d{1,2}[.)]|[①-⑳]|[가-하][.)]|[a-zA-Z][.)]|※)$/.test(m) ? m : "-");

  // 표 다듬기
  //  - 짧은 말만 있는 칸(번호, 《매장》 등)은 줄바꿈하지 않게 -> 긴 글 칸에 밀려 한 글자씩 세로로 끊기지 않음
  //  - 첫 칸에만 글이 있는 줄(표 제목, 설명 줄)은 칸을 합쳐 표 전체 폭으로
  function tableNoWrap(rows) {
    const n = Math.max(...rows.map((r) => r.length)), body = rows.filter((r) => r.filter((c) => String(c).trim()).length >= 2);
    return [...Array(n).keys()].map((j) => body.length > 0 && body.every((r) => String(r[j] ?? "").length <= 12) && n > 1);
  }
  const spanRow = (r) => r.length > 1 && String(r[0]).trim() && r.slice(1).every((c) => !String(c).trim());
  function tableHTML(rows) {
    const nw = tableNoWrap(rows), n = Math.max(...rows.map((r) => r.length));
    const cell = (tag, c, j) => `<${tag}${nw[j] ? ' class="nw"' : ""}>${esc(c)}</${tag}>`;
    const row = (r, tag) => spanRow(r) ? `<tr><${tag} colspan="${n}">${esc(r[0])}</${tag}></tr>` : `<tr>${r.map((c, j) => cell(tag, c, j)).join("")}</tr>`;
    const [h, ...rest] = rows;
    return `<table><thead>${row(h, "th")}</thead><tbody>${rest.map((r) => row(r, "td")).join("")}</tbody></table>`;
  }

  function toHTML(blocks) {
    const out = []; let inList = false;
    const close = () => { if (inList) { out.push("</ul>"); inList = false; } };
    for (const b of blocks) {
      if (b.kind === "list") {
        const [m, rest] = splitBullet(b.text), mk = listMark(m);
        if (mk === "-") { if (!inList) { out.push("<ul>"); inList = true; } out.push(`<li>${wrapBold(rest, "<b>", "</b>", esc)}</li>`); continue; }
        close(); out.push(`<p>${esc(mk)} ${wrapBold(rest, "<b>", "</b>", esc)}</p>`); continue;
      }
      close();
      if (b.kind === "page") out.push(`<div class="pgmark" contenteditable="false">${b.page}쪽</div>`);
      else if (b.kind === "heading") { const l = Math.min(b.level, 4); out.push(`<h${l}${b.align === "center" || b.align === "right" ? ` class="${b.align}"` : ""}>${esc(b.text)}</h${l}>`); }
      else if (b.kind === "image") out.push(`<figure><img src="${b.src}" alt="${b.page}쪽 그림"></figure>`);
      else if (b.kind === "kv") { const nw = tableNoWrap(b.rows); out.push(`<table class="kv">${b.rows.map(([k, v]) => `<tr><th${nw[0] ? ' class="nw"' : ""}>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("")}</table>`); }
      else if (b.kind === "table") out.push(tableHTML(b.rows));
      else out.push(`<p class="${b.align || "left"}">${wrapBold(b.text, "<b>", "</b>", esc)}</p>`);
    }
    close();
    return out.join("\n");
  }
  function toMarkdown(blocks) {
    const parts = [];
    for (const b of blocks) {
      if (b.kind === "page") parts.push(["page", `<!-- ${b.page}쪽 -->`]);
      else if (b.kind === "heading") parts.push(["h", "#".repeat(b.level) + " " + b.text]);
      else if (b.kind === "kv") parts.push(["kv", b.rows.map(([k, v]) => `- **${k}**: ${v}`).join("\n")]);
      else if (b.kind === "table") { const [h, ...r] = b.rows; parts.push(["t", [`| ${h.join(" | ")} |`, "|" + "---|".repeat(h.length), ...r.map((x) => `| ${x.join(" | ")} |`)].join("\n")]); }
      else if (b.kind === "image") parts.push(["img", `*(${b.page}쪽: 그림만 있는 쪽)*`]);
      else if (b.kind === "list") { const [m, rest] = splitBullet(b.text); parts.push([listMark(m) === "※" ? "note" : "list", `${listMark(m)} ${wrapBold(rest, "**", "**")}`]); }
      else parts.push(["p", wrapBold(b.text, "**", "**")]);
    }
    return parts.map(([k, p], i) => (i && !(k === "list" && parts[i - 1][0] === "list") ? "\n" : "") + p).join("\n").trim() + "\n";
  }
  function toText(blocks) {
    return blocks.map((b) => {
      if (b.kind === "page") return `[${b.page}쪽]`;
      if (b.kind === "kv") return b.rows.map(([k, v]) => `${k}: ${v}`).join("\n");
      if (b.kind === "table") return b.rows.map((r) => r.join("\t")).join("\n");
      if (b.kind === "image") return `[${b.page}쪽: 그림]`;
      if (b.kind === "list") { const [m, rest] = splitBullet(b.text), mk = listMark(m); return `${mk === "-" ? "•" : mk} ${plain(rest)}`; }
      return plain(b.text);
    }).join("\n\n").trim() + "\n";
  }

  // ---------- 전체 ----------
  // doc = { pages: [{ chars, width, height, image? }] }
  function process(doc, opts) {
    opts = Object.assign({ headerFooter: true, mergeLines: true, headings: true, tables: true, columns: true, spacing: true, keepStyle: true, images: true, pageMarkers: false }, opts || {});
    const stats = { "쪽 수": doc.pages.length };
    const all = doc.pages.flatMap((p) => p.chars.filter((c) => c.t.trim()));
    const nb = all.filter((c) => c.bold).length;
    const markBold = opts.keepStyle && nb > 0 && nb < 0.5 * all.length;
    const pages = [], heights = [], widths = [];
    doc.pages.forEach((p, i) => {
      let chars = cleanChars(p.chars, stats), tabs = [];
      if (opts.tables && p.edges && p.edges.length) { const t = tableItems(chars, p.edges, i + 1); tabs = t.items; chars = t.rest; }
      const items = [...tabs, ...pageItems(chars, i + 1, markBold)];
      if (!items.some((it) => it.kind === "line" || it.kind === "table")) {
        stats["글자 없는 쪽"] = (stats["글자 없는 쪽"] || 0) + 1;
        if (opts.images && p.image) { items.push({ kind: "image", page: i + 1, src: p.image, row: 0, x0: 0, x1: p.width, top: 0, bottom: p.height, column: 0 }); stats["그림으로 넣은 쪽"] = (stats["그림으로 넣은 쪽"] || 0) + 1; }
      }
      pages.push(items); heights.push(p.height); widths.push(p.width);
    });
    if (opts.headerFooter) stats["지운 머리글·쪽번호"] = removeHeaderFooter(pages, heights, widths);
    const ordered = pages.map((items, i) => {
      let [o, two] = orderPage(items, widths[i], opts.columns);
      if (opts.tables && !two) o = groupKV(o, widths[i], stats);
      if (two) stats["2단 편집 쪽"] = (stats["2단 편집 쪽"] || 0) + 1;
      return o;
    });
    const cnt = {};
    if (opts.spacing) for (const page of ordered) for (const it of page) {
      if (it.kind === "line") it.text = fixSpacing(it.text, cnt);
      else if (it.rows) it.rows = it.rows.map((r) => r.map((c) => fixSpacing(c, cnt)));
    }
    stats["띄어쓰기 보정"] = Object.values(cnt).reduce((a, b) => a + b, 0);
    const blocks = buildBlocks(ordered, widths, opts, stats);
    return { blocks, stats, html: toHTML(blocks), markdown: toMarkdown(blocks), text: toText(blocks),
      tables: blocks.filter((b) => b.kind === "table" || b.kind === "kv").map((b) => ({ page: b.page, rows: b.kind === "kv" ? [["항목", "내용"], ...b.rows] : b.rows })) };
  }

  const api = { process, plain, BOLD_RE, toHTML, toMarkdown, toText };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.PDFlowEngine = api;
})(typeof window !== "undefined" ? window : globalThis);
