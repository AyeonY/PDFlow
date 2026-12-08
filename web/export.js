/* PDFlow 내보내기: 편집기 화면(DOM)을 워드(.docx) / 마크다운 / HTML 로 바꾼다.
   .docx 는 외부 라이브러리 없이 직접 만든다 (XML 몇 개를 zip 으로 묶은 파일). */
(function (root) {
  "use strict";

  // ---------- zip (압축 없이 저장) ----------
  const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  const crc32 = (b) => { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  function zip(files) {
    const enc = new TextEncoder(), parts = [], central = []; let off = 0;
    for (const f of files) {
      const name = enc.encode(f.name), data = typeof f.data === "string" ? enc.encode(f.data) : f.data, crc = crc32(data);
      const h = new DataView(new ArrayBuffer(30));
      h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true);
      h.setUint32(14, crc, true); h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, name.length, true);
      parts.push(new Uint8Array(h.buffer), name, data);
      const c = new DataView(new ArrayBuffer(46));
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true);
      c.setUint32(16, crc, true); c.setUint32(20, data.length, true); c.setUint32(24, data.length, true); c.setUint16(28, name.length, true); c.setUint32(42, off, true);
      central.push(new Uint8Array(c.buffer), name);
      off += 30 + name.length + data.length;
    }
    const csize = central.reduce((s, p) => s + p.length, 0);
    const e = new DataView(new ArrayBuffer(22));
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, csize, true); e.setUint32(16, off, true);
    const all = [...parts, ...central, new Uint8Array(e.buffer)], out = new Uint8Array(all.reduce((s, p) => s + p.length, 0));
    let p = 0; for (const a of all) { out.set(a, p); p += a.length; }
    return out;
  }

  // ---------- 화면 글자 모양 읽기 ----------
  const x = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hex = (rgb) => { const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?/.exec(rgb || ""); if (!m || (m[4] !== undefined && +m[4] < 0.05)) return null; return [m[1], m[2], m[3]].map((v) => (+v).toString(16).padStart(2, "0")).join("").toUpperCase(); };
  function styleOf(el, base) {
    const cs = getComputedStyle(el), s = { ...base };
    if (+cs.fontWeight >= 600) s.b = true; else if (el.matches("p,li,td,blockquote")) s.b = false;
    if (cs.fontStyle === "italic") s.i = true;
    const deco = cs.textDecorationLine || cs.textDecoration || "";
    if (deco.includes("underline")) s.u = true;
    if (deco.includes("line-through")) s.s = true;
    const bg = hex(cs.backgroundColor); if (bg && el.matches("mark,span,b,i,u,s,strong,em,font")) s.bg = bg;
    const fg = hex(cs.color); if (fg) s.color = fg;
    return s;
  }
  // 블록 하나 안의 글자를 [{text, style}] 로
  function runsOf(block, memoNo) {
    const runs = [];
    const walk = (node, st) => {
      for (const n of node.childNodes) {
        if (n.nodeType === 3) { if (n.nodeValue) runs.push({ text: n.nodeValue.replace(/\s+/g, " "), s: st }); continue; }
        if (n.nodeType !== 1) continue;
        if (n.tagName === "BR") { runs.push({ br: true }); continue; }
        const s = styleOf(n, st);
        walk(n, s);
        if (n.matches("mark.memo")) runs.push({ text: `[메모${memoNo(n)}]`, s: { ...s, sup: true, bg: null, color: "8A6D1F" } });
      }
    };
    walk(block, styleOf(block, {}));
    return runs;
  }

  // ---------- .docx ----------
  const CM = 360000;
  function docx(docEl, title) {
    const memos = [...docEl.querySelectorAll("mark.memo")];
    const memoNo = (m) => memos.indexOf(m) + 1;
    const media = []; let picId = 1;
    const rPr = (s) => {
      if (!s) return "";
      let r = "";
      if (s.b) r += "<w:b/>"; if (s.i) r += "<w:i/>"; if (s.u) r += '<w:u w:val="single"/>'; if (s.s) r += "<w:strike/>";
      if (s.color && s.color !== "000000" && !/^(1|2|3)[0-9A-F]{5}$/.test(s.color)) r += `<w:color w:val="${s.color}"/>`;
      if (s.bg) r += `<w:shd w:val="clear" w:color="auto" w:fill="${s.bg}"/>`;
      if (s.sup) r += '<w:vertAlign w:val="superscript"/>';
      return r ? `<w:rPr>${r}</w:rPr>` : "";
    };
    const runXml = (runs) => runs.map((r) => (r.br ? "<w:r><w:br/></w:r>" : `<w:r>${rPr(r.s)}<w:t xml:space="preserve">${x(r.text)}</w:t></w:r>`)).join("");
    const jc = (el) => { const a = getComputedStyle(el).textAlign; return { center: "center", right: "right", justify: "both", end: "right" }[a] || ""; };
    const para = (el, style, prefix) => {
      const runs = runsOf(el, memoNo);
      if (prefix) runs.unshift({ text: prefix, s: {} });
      const j = jc(el);
      const pPr = (style ? `<w:pStyle w:val="${style}"/>` : "") + (j ? `<w:jc w:val="${j}"/>` : "");
      return `<w:p>${pPr ? `<w:pPr>${pPr}</w:pPr>` : ""}${runXml(runs)}</w:p>`;
    };
    const image = (img) => {
      const m = /^data:image\/(jpeg|png);base64,(.*)$/.exec(img.src || "");
      if (!m) return "";
      const bin = atob(m[2]), bytes = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      const id = picId++, ext = m[1] === "png" ? "png" : "jpeg";
      media.push({ id, ext, bytes });
      const w = img.naturalWidth || 600, h = img.naturalHeight || 800, maxW = 15 * CM, maxH = 21 * CM;
      const k = Math.min(maxW / w, maxH / h), cx = Math.round(w * k), cy = Math.round(h * k);
      return `<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline><wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${id}" name="그림 ${id}"/>` +
        `<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">` +
        `<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="${id}" name="그림 ${id}"/><pic:cNvPicPr/></pic:nvPicPr>` +
        `<pic:blipFill><a:blip r:embed="rIdImg${id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>` +
        `<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>`;
    };
    const table = (t) => {
      const rows = [...t.rows];
      const cols = Math.max(...rows.map((r) => r.cells.length), 1);
      // 칸 폭: 줄바꿈 안 하는 짧은 칸(.nw)은 좁게, 나머지가 남은 폭을 나눠 가짐 (전체 9300)
      const first = rows.find((r) => r.cells.length === cols) || rows[0];
      const narrow = [...first.cells].map((c) => c.classList.contains("nw"));
      const widths = narrow.map((nw, i) => {
        if (nw) return Math.min(2200, 260 + 190 * Math.max(...rows.map((r) => (r.cells.length === cols ? r.cells[i].innerText.length : 0))));
        return 0;
      });
      const rest = Math.max(1500, 9300 - widths.reduce((a, b) => a + b, 0)), wide = widths.filter((w) => !w).length || 1;
      const ws = widths.map((w) => w || Math.floor(rest / wide));
      const grid = `<w:tblGrid>${ws.map((w) => `<w:gridCol w:w="${w}"/>`).join("")}</w:tblGrid>`;
      const body = rows.map((r) => `<w:tr>${[...r.cells].map((c) => {
        const span = c.colSpan > 1 ? `<w:gridSpan w:val="${c.colSpan}"/>` : "";
        const shade = span + (c.tagName === "TH" ? '<w:shd w:val="clear" w:color="auto" w:fill="EEF0EC"/>' : "");
        const runs = runsOf(c, memoNo).map((rr) => (c.tagName === "TH" && !rr.br ? { ...rr, s: { ...rr.s, b: true } } : rr));
        return `<w:tc><w:tcPr>${shade}</w:tcPr><w:p>${runXml(runs)}</w:p></w:tc>`;
      }).join("")}</w:tr>`).join("");
      return `<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="5000" w:type="pct"/><w:tblLayout w:type="autofit"/><w:tblBorders>` +
        ["top", "left", "bottom", "right", "insideH", "insideV"].map((s) => `<w:${s} w:val="single" w:sz="4" w:color="C9C2B6"/>`).join("") +
        `</w:tblBorders></w:tblPr>${grid}${body}</w:tbl><w:p/>`;
    };
    const out = [];
    for (const el of docEl.children) {
      const tag = el.tagName;
      if (/^H[1-4]$/.test(tag)) out.push(para(el, "Heading" + tag[1]));
      else if (tag === "UL" || tag === "OL") [...el.children].forEach((li, i) => out.push(para(li, "ListParagraph", tag === "OL" ? `${i + 1}. ` : "• ")));
      else if (tag === "TABLE") out.push(table(el));
      else if (tag === "FIGURE" || tag === "IMG") { const img = tag === "IMG" ? el : el.querySelector("img"); if (img) out.push(image(img)); }
      else if (el.classList.contains("pgmark")) out.push('<w:p><w:r><w:br w:type="page"/></w:r></w:p>');
      else if (tag === "BLOCKQUOTE") out.push(para(el, "Quote"));
      else out.push(para(el, ""));
    }
    if (memos.length) {
      out.push(`<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>메모</w:t></w:r></w:p>`);
      memos.forEach((m, i) => out.push(`<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">메모${i + 1}  </w:t></w:r><w:r><w:rPr><w:color w:val="5F6A63"/></w:rPr><w:t xml:space="preserve">“${x(m.textContent)}” — </w:t></w:r><w:r><w:t xml:space="preserve">${x(m.dataset.note || "")}</w:t></w:r></w:p>`));
    }
    const W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"';
    const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document ${W}><w:body>${out.join("")}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1300" w:bottom="1440" w:left="1300" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>`;
    const font = (f) => `<w:rFonts w:ascii="${f}" w:hAnsi="${f}" w:eastAsia="${f}" w:cs="${f}"/>`;
    const hs = [1, 2, 3, 4].map((n) => `<w:style w:type="paragraph" w:styleId="Heading${n}"><w:name w:val="heading ${n}"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="${360 - n * 40}" w:after="120"/><w:outlineLvl w:val="${n - 1}"/></w:pPr><w:rPr>${font("맑은 고딕")}<w:b/><w:color w:val="2F3B33"/><w:sz w:val="${[36, 30, 26, 23][n - 1]}"/></w:rPr></w:style>`).join("");
    const stylesXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:docDefaults><w:rPrDefault><w:rPr>${font("바탕")}<w:sz w:val="21"/><w:lang w:eastAsia="ko-KR"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="360" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>` +
      `<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>${hs}` +
      `<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="60"/><w:ind w:left="400"/></w:pPr></w:style>` +
      `<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="567"/></w:pPr><w:rPr><w:color w:val="5F6A63"/></w:rPr></w:style>` +
      `<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style></w:styles>`;
    const rels = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>${media.map((m) => `<Relationship Id="rIdImg${m.id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image${m.id}.${m.ext}"/>`).join("")}</Relationships>`;
    const types = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="jpeg" ContentType="image/jpeg"/><Default Extension="png" ContentType="image/png"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>`;
    const rootRels = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>`;
    const core = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>${x(title)}</dc:title><dc:creator>PDFlow</dc:creator></cp:coreProperties>`;
    return zip([
      { name: "[Content_Types].xml", data: types }, { name: "_rels/.rels", data: rootRels }, { name: "docProps/core.xml", data: core },
      { name: "word/document.xml", data: documentXml }, { name: "word/styles.xml", data: stylesXml }, { name: "word/_rels/document.xml.rels", data: rels },
      ...media.map((m) => ({ name: `word/media/image${m.id}.${m.ext}`, data: m.bytes })),
    ]);
  }

  // ---------- 마크다운 ----------
  function markdown(docEl) {
    const memos = [...docEl.querySelectorAll("mark.memo")];
    const inline = (el) => runsOf(el, (m) => memos.indexOf(m) + 1).map((r) => {
      if (r.br) return "  \n";
      let t = r.text; if (!t.trim()) return t;
      const lead = t.match(/^\s*/)[0], trail = t.match(/\s*$/)[0]; t = t.trim();
      if (r.s.sup) return lead + t + trail;
      if (r.s.s) t = `~~${t}~~`; if (r.s.i) t = `*${t}*`; if (r.s.b) t = `**${t}**`; if (r.s.bg) t = `==${t}==`;
      return lead + t + trail;
    }).join("").replace(/\*\*\*\*/g, "").trim();
    const out = [];
    for (const el of docEl.children) {
      const tag = el.tagName;
      if (/^H[1-4]$/.test(tag)) out.push("#".repeat(+tag[1]) + " " + el.textContent.trim());
      else if (tag === "UL" || tag === "OL") out.push([...el.children].map((li, i) => (tag === "OL" ? `${i + 1}. ` : "- ") + inline(li)).join("\n"));
      else if (tag === "TABLE") {
        const rows = [...el.rows].map((r) => [...r.cells].map((c) => inline(c).replace(/\|/g, "\\|")));
        if (el.classList.contains("kv")) out.push(rows.map(([k, v]) => `- **${k}**: ${v ?? ""}`).join("\n"));
        else if (rows.length) out.push([`| ${rows[0].join(" | ")} |`, "|" + "---|".repeat(rows[0].length), ...rows.slice(1).map((r) => `| ${r.join(" | ")} |`)].join("\n"));
      } else if (tag === "FIGURE") out.push("*(그림)*");
      else if (el.classList.contains("pgmark")) out.push(`<!-- ${el.textContent} -->`);
      else if (tag === "BLOCKQUOTE") out.push("> " + inline(el));
      else { const t = inline(el); if (t) out.push(t); }
    }
    if (memos.length) out.push("## 메모\n\n" + memos.map((m, i) => `${i + 1}. “${m.textContent}” — ${m.dataset.note || ""}`).join("\n"));
    return out.join("\n\n") + "\n";
  }

  // ---------- HTML ----------
  function html(docEl, title, css) {
    const clone = docEl.cloneNode(true), notes = [];
    clone.querySelectorAll("mark.memo").forEach((m, i) => {
      const sup = document.createElement("sup"); sup.textContent = `[메모${i + 1}]`; sup.style.color = "#8a6d1f";
      notes.push(`<li><b>메모${i + 1}</b> “${x(m.textContent)}” — ${x(m.dataset.note || "")}</li>`);
      m.removeAttribute("data-id"); m.after(sup);
    });
    clone.querySelectorAll("[contenteditable]").forEach((e) => e.removeAttribute("contenteditable"));
    return `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${x(title)}</title><style>${css}</style></head><body><main>${clone.innerHTML}${notes.length ? `<section class="memos"><h2>메모</h2><ol>${notes.join("")}</ol></section>` : ""}</main></body></html>`;
  }

  // ---------- PDF (문서를 A4 쪽 그림으로 찍어서 PDF로 묶음, 외부 라이브러리 없음) ----------
  const A4W = 794, A4H = 1123, MARGIN = 68, CW = A4W - MARGIN * 2, CH = A4H - MARGIN * 2;
  const XHTML = "http://www.w3.org/1999/xhtml";
  const ser = (n) => new XMLSerializer().serializeToString(n);
  async function shot(nodes, height, css, scale) {
    const wrap = document.createElementNS(XHTML, "div");
    wrap.setAttribute("class", "pf");
    nodes.forEach((n) => wrap.appendChild(n.cloneNode(true)));
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${CW}" height="${Math.ceil(height)}"><foreignObject width="100%" height="100%"><div xmlns="${XHTML}"><style>${css}</style>${ser(wrap)}</div></foreignObject></svg>`;
    const img = new Image();
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    await img.decode();
    return img;
  }
  function measure(nodes, css) {
    const box = document.createElement("div");
    box.style.cssText = `position:fixed;left:-20000px;top:0;width:${CW}px;visibility:hidden`;
    box.innerHTML = `<style>${css}</style>`;
    const wrap = document.createElement("div"); wrap.className = "pf"; box.appendChild(wrap);
    nodes.forEach((n) => wrap.appendChild(n.cloneNode(true)));
    document.body.appendChild(box);
    const tops = [...wrap.children].map((c) => c.getBoundingClientRect().top), end = wrap.getBoundingClientRect().bottom, start = wrap.getBoundingClientRect().top;
    const hs = tops.map((t, i) => (i + 1 < tops.length ? tops[i + 1] : end) - t);
    box.remove();
    return { first: tops[0] - start, hs };
  }
  function pdfFile(pages) {
    const enc = new TextEncoder(), parts = [], offs = []; let len = 0;
    const put = (x) => { const b = typeof x === "string" ? enc.encode(x) : x; parts.push(b); len += b.length; };
    const obj = (id, body) => { offs[id] = len; put(`${id} 0 obj\n`); body(); put("\nendobj\n"); };
    put("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n");
    const n = pages.length, kids = pages.map((_, i) => `${3 + i * 3} 0 R`).join(" ");
    obj(1, () => put("<< /Type /Catalog /Pages 2 0 R >>"));
    obj(2, () => put(`<< /Type /Pages /Kids [${kids}] /Count ${n} >>`));
    pages.forEach((pg, i) => {
      const pid = 3 + i * 3, cid = pid + 1, iid = pid + 2, stream = "q 595.28 0 0 841.89 0 0 cm /Im0 Do Q";
      obj(pid, () => put(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Resources << /XObject << /Im0 ${iid} 0 R >> >> /Contents ${cid} 0 R >>`));
      obj(cid, () => { put(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`); });
      obj(iid, () => { put(`<< /Type /XObject /Subtype /Image /Width ${pg.w} /Height ${pg.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${pg.data.length} >>\nstream\n`); put(pg.data); put("\nendstream"); });
    });
    const xref = len, total = 3 + n * 3;
    put(`xref\n0 ${total}\n0000000000 65535 f \n`);
    for (let i = 1; i < total; i++) put(String(offs[i]).padStart(10, "0") + " 00000 n \n");
    put(`trailer\n<< /Size ${total} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
    const out = new Uint8Array(len); let p = 0; for (const b of parts) { out.set(b, p); p += b.length; } return out;
  }
  async function pdf(docEl, title, css, onProgress) {
    const clone = docEl.cloneNode(true), memos = [...clone.querySelectorAll("mark.memo")];
    memos.forEach((m, i) => { const s = document.createElement("sup"); s.textContent = `[메모${i + 1}]`; s.style.color = "#8a6d1f"; m.after(s); });
    clone.querySelectorAll("[contenteditable]").forEach((e) => e.removeAttribute("contenteditable"));
    const nodes = [...clone.children];
    if (memos.length) {
      const sec = document.createElement("section"); sec.className = "memos";
      sec.innerHTML = "<h3>메모</h3><ol></ol>";
      memos.forEach((m) => { const li = document.createElement("li"); li.textContent = `“${m.textContent}” — ${m.dataset.note || ""}`; sec.querySelector("ol").appendChild(li); });
      nodes.push(sec);
    }
    const { hs } = measure(nodes, css);
    // 블록이 쪽 경계에서 잘리지 않게 쪽마다 들어갈 블록을 나눈다 (한 쪽보다 큰 블록은 여러 쪽으로 자름)
    const groups = []; let cur = [], h = 0;
    nodes.forEach((n, i) => {
      if (cur.length && h + hs[i] > CH) { groups.push([cur, h]); cur = []; h = 0; }
      cur.push(n); h += hs[i];
    });
    if (cur.length) groups.push([cur, h]);
    const scale = 1.7, pages = [];
    for (let gi = 0; gi < groups.length; gi++) {
      const [ns, gh] = groups[gi];
      const img = await shot(ns, gh, css, scale);
      for (let off = 0; off < gh - 1; off += CH) {
        const c = document.createElement("canvas"); c.width = Math.round(A4W * scale); c.height = Math.round(A4H * scale);
        const ctx = c.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
        ctx.save(); ctx.scale(scale, scale); ctx.beginPath(); ctx.rect(MARGIN, MARGIN, CW, CH); ctx.clip();
        ctx.drawImage(img, MARGIN, MARGIN - off); ctx.restore();
        ctx.fillStyle = "#8a948c"; ctx.font = `${11 * scale}px sans-serif`; ctx.textAlign = "center";
        ctx.fillText(String(pages.length + 1), c.width / 2, c.height - 30 * scale);
        const b64 = c.toDataURL("image/jpeg", 0.86).split(",")[1], bin = atob(b64), data = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) data[i] = bin.charCodeAt(i);
        pages.push({ w: c.width, h: c.height, data });
        if (onProgress) onProgress(pages.length);
        if (gh <= CH) break;
      }
    }
    return pdfFile(pages);
  }

  root.PDFlowExport = { docx, markdown, html, zip, pdf };
})(window);
