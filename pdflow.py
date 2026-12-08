"""
PDFlow (Paragraphs Done Faithfully) — 양식이 살아있는 PDF 텍스트 추출기

PDF에서 글자를 뽑을 때 생기는 문제를 규칙 기반으로 바로잡고, 서식을 최대한 살려서 내보낸다.
  1) 머리글·바닥글·쪽번호가 본문에 섞이는 문제   -> 여러 쪽에 반복되거나 쪽 순서대로 번호가 늘어나는 줄 제거
  2) 문장이 줄마다 끊기는 문제                   -> 줄 간격·줄 길이·문장 끝을 보고 문단으로 이어 붙임
  3) 단어 중간 줄바꿈 / 양쪽 정렬 띄어쓰기 문제  -> 조사·어미, 문서 속 단어 목록으로 붙일지 띄울지 판단
  4) 제목 구조가 사라지는 문제                   -> 글자 크기·굵기로 제목을 찾아 제목(#)으로
  5) 표·'항목: 내용' 배치가 무너지는 문제        -> 표로 복원 (마크다운 / HTML / 워드 / 엑셀)
  6) 2단 편집의 읽는 순서가 섞이는 문제           -> 왼쪽 단 -> 오른쪽 단 순서로 정렬
  7) 굵게·가운데/오른쪽 정렬이 사라지는 문제      -> 굵은 글씨와 정렬을 기억해 HTML·워드·마크다운에 반영
  8) 가짜 굵게로 겹친 글자, 아이콘 기호 깨짐       -> 정리

사용법 (명령줄):
    python pdflow.py 입력.pdf            # 입력.md / .txt / .html / _편집기.html / .docx / _표.xlsx 생성
    python pdflow.py 입력.pdf -o 결과폴더
"""

from __future__ import annotations

import argparse
import html as html_lib
import io
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

# 굵은 글씨 구간 표시용 기호 (결과물로 내보낼 때 **, <b>, 워드 굵게로 바뀜)
B_ON, B_OFF = "\x01", "\x02"


def plain(text: str) -> str:
    """굵게 표시 기호를 뺀 순수 텍스트."""
    return text.replace(B_ON, "").replace(B_OFF, "")


# ---------------------------------------------------------------------------
# 데이터 구조
# ---------------------------------------------------------------------------


@dataclass
class Options:
    """기능별 켜고 끄기 (발표 시연에서 '이 기능을 끄면 이렇게 깨진다'를 보여줄 수 있게)."""

    remove_header_footer: bool = True
    merge_lines: bool = True
    detect_headings: bool = True
    extract_tables: bool = True
    detect_columns: bool = True
    fix_spacing: bool = True
    keep_style: bool = True  # 굵게·정렬 살리기
    keep_images: bool = True  # 글자 없이 그림만 있는 쪽(표지·목차 그림 등)을 그림으로 넣기 (HTML·워드)
    page_markers: bool = False  # 결과에 쪽 구분 넣기


@dataclass
class Item:
    """페이지 위의 한 조각: 텍스트 한 줄(segment) 또는 표 하나."""

    kind: str  # 'line' | 'table' | 'kv'
    page: int
    x0: float
    x1: float
    top: float
    bottom: float
    text: str = ""  # 굵게 표시 기호(B_ON/B_OFF)가 들어 있을 수 있음
    size: float = 0.0
    bold: bool = False
    rows: list | None = None  # 표일 때 셀 내용
    row: float = 0.0  # 같은 줄에 있는 조각끼리 같은 값 (읽는 순서 정렬용)
    column: int = 0  # 0 = 한 단(또는 양쪽에 걸침), 1 = 왼쪽 단, 2 = 오른쪽 단
    trail_space: bool = False  # PDF 안에서 줄 끝에 공백 문자가 있었는가 (단어 경계에서 줄이 바뀐 증거)


@dataclass
class Block:
    """최종 결과의 한 덩어리."""

    kind: str  # 'heading' | 'paragraph' | 'list' | 'table' | 'kv' | 'image' | 'page'
    text: str = ""
    level: int = 0
    rows: list | None = None
    page: int = 0
    align: str = "left"  # 'left' | 'justify' | 'center' | 'right'
    image: bytes | None = None  # 글자 없이 그림만 있는 쪽을 JPEG로


@dataclass
class Result:
    markdown: str
    plain_text: str
    html: str
    blocks: list[Block]
    tables: list[tuple[int, list[list[str]]]]
    stats: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def docx(self, title: str = "PDFlow") -> bytes:
        return render_docx(self.blocks, title)

    def editor(self, title: str = "PDFlow") -> str:
        """바로 고칠 수 있는 편집기 페이지 (HTML 한 파일)."""
        from editor import build_editor

        return build_editor(render_html_body(self.blocks), title)


# ---------------------------------------------------------------------------
# 1. 글자 -> 줄 조각(segment)
# ---------------------------------------------------------------------------

# 글꼴 이름으로 굵기 판단: 'Bold', 'Black' 외에 한글 글꼴의 'Bd', 'eBd', 'Sb' 같은 약자도 인정
BOLD_RE = re.compile(r"(bold|black|heavy|semibold|demibold|extrabold|ultrabold|bd$|ebd|cbd|sb$|-b$|,b$|_b$)", re.I)


def _is_bold(c: dict) -> bool:
    return bool(BOLD_RE.search(c.get("fontname", "").split("+")[-1]))


def _inside(obj: dict, bbox: tuple) -> bool:
    x0, top, x1, bottom = bbox
    cx = (obj["x0"] + obj["x1"]) / 2
    cy = (obj["top"] + obj["bottom"]) / 2
    return x0 - 1 <= cx <= x1 + 1 and top - 1 <= cy <= bottom + 1


# 그림 글꼴의 아이콘처럼 글자로 옮길 수 없는 문자(사용자 정의 영역, 깨진 글자, '(cid:12)')는 버린다
UNMAPPED_RE = re.compile("[-�\U000f0000-\U0010ffff]|\\(cid:\\d+\\)")


def _usable_chars(page, stats: Counter) -> list[dict]:
    """페이지의 글자 목록을 정리한다.

    - 가짜 굵게(같은 글자를 살짝 비껴 두 번 찍기) 때문에 생기는 '지지구구' 같은 겹친 글자 제거
    - 아이콘·깨진 글자 제거
    """
    before = len(page.chars)
    try:
        page = page.dedupe_chars(tolerance=1.5, extra_attrs=("size",))
    except Exception:  # 오래된 pdfplumber
        pass
    chars = page.chars
    stats["겹친 글자 제거"] += before - len(chars)

    out = []
    for c in chars:
        text = UNMAPPED_RE.sub("", c["text"])
        if not text:
            stats["깨진 기호 제거"] += 1
            continue
        if not c.get("upright", True):  # 세로로 돌아간 글자(표 옆 세로 제목 등)는 제외
            continue
        out.append({**c, "text": text})
    return out + _tagged_image_chars(page, stats)


def _ink_box(im: dict) -> tuple[float, float] | None:
    """그림의 투명도 마스크에서 실제로 잉크가 칠해진 가로 범위를 구한다 (그림 테두리 여백 제외)."""
    try:
        import numpy as np
        from pdfminer.pdftypes import resolve1

        stream = im["stream"]
        mask = resolve1(stream.attrs.get("SMask")) if stream.attrs.get("SMask") else (stream if im.get("imagemask") else None)
        if mask is None:
            return None
        w, h = int(mask.attrs["Width"]), int(mask.attrs["Height"])
        bpc = int(mask.attrs.get("BitsPerComponent", 1))
        raw = np.frombuffer(mask.get_data(), dtype=np.uint8)
        if bpc == 1:
            rowbytes = (w + 7) // 8
            bits = np.unpackbits(raw[: rowbytes * h]).reshape(h, rowbytes * 8)[:, :w]
            ink = bits.astype(bool)
            if im.get("imagemask") and mask is stream:
                ink = ~ink  # 스텐실 마스크는 0이 칠해진 곳
        elif bpc == 8:
            ink = raw[: w * h].reshape(h, w) > 127
        else:
            return None
        cols = np.flatnonzero(ink.any(axis=0))
        if not len(cols):
            return None
        sx = (im["x1"] - im["x0"]) / w
        return im["x0"] + cols[0] * sx, im["x0"] + (cols[-1] + 1) * sx
    except Exception:
        return None


def _tagged_image_chars(page, stats: Counter) -> list[dict]:
    """워드의 '글꼴을 포함할 수 없으면 텍스트를 비트맵으로 저장' 설정 때문에 단어마다 그림으로 바뀐 PDF 살리기.

    이런 PDF는 글자 정보가 없어서 보통은 OCR을 써야 하지만, 접근성 태그(구조 트리)에
    각 그림의 원래 글자(ActualText)가 남아 있는 경우가 많다. 그 글자를 그림 위치에 '가짜 글자'로
    펼쳐 놓으면 나머지 처리(줄 묶기·띄어쓰기·문단·제목)를 그대로 쓸 수 있다.
    """
    by_mcid = {im["mcid"]: im for im in page.images if im.get("mcid") is not None}
    if not by_mcid:
        return []
    try:
        tree = page.structure_tree
    except Exception:
        return []

    def all_mcids(node) -> list[int]:
        out = list(node.get("mcids") or [])
        for ch in node.get("children", []):
            out += all_mcids(ch)
        return out

    groups: list[tuple[list[dict], str]] = []

    def walk(nodes):
        for n in nodes:
            text = n.get("actual_text")
            if text is not None:
                ims = [by_mcid[m] for m in all_mcids(n) if m in by_mcid]
                if ims and text.strip():
                    groups.append((ims, text.strip()))
            else:
                walk(n.get("children", []))

    walk(tree)

    chars = []
    for ims, text in groups:
        boxes = [b for b in (_ink_box(im) for im in ims) if b]
        x0 = min(b[0] for b in boxes) if boxes else min(im["x0"] for im in ims)
        x1 = max(b[1] for b in boxes) if boxes else max(im["x1"] for im in ims)
        top, bottom = min(im["top"] for im in ims), max(im["bottom"] for im in ims)
        slot = (x1 - x0) / len(text)
        for k, ch in enumerate(text):
            if ch.isspace():
                continue  # 공백은 자리만 비워 둠 -> 간격으로 띄어쓰기 판단
            chars.append({
                "text": ch, "x0": x0 + k * slot, "x1": x0 + (k + 1) * slot, "top": top, "bottom": bottom,
                "size": round((bottom - top) * 2) / 2, "fontname": "", "upright": True,
            })
        stats["그림 글자 복원"] += 1
    return chars


def _segment_text(chars: list[dict], mark_bold: bool) -> str:
    """한 줄 조각의 글자들을 이어 붙이면서 띄어쓰기와 굵게 구간을 정한다.

    양쪽 정렬된 한글 문서는 줄 너비를 맞추려고 '글자 사이' 간격을 벌리기 때문에,
    고정된 간격 기준(pdfplumber 기본값 3pt)으로 띄어 쓰면 '도서 관', '학 생' 처럼 단어가 쪼개진다.
      - PDF 안에 실제 공백 문자가 있으면 그것만 띄어쓰기로 인정한다.
      - 공백 문자가 없으면 그 줄의 글자 간격을 '좁은 무리 / 넓은 무리'로 나눠 넓은 쪽만 띄어쓰기로 본다.
    """
    solid = [c for c in chars if c["text"].strip()]
    if not solid:
        return ""
    explicit = len(solid) < len(chars)  # 공백 문자가 하나라도 있음

    gaps = [b["x0"] - a["x1"] for a, b in zip(solid, solid[1:])]
    size = statistics.median(c["size"] for c in solid) or 10
    if explicit:
        threshold = 0.6 * size  # 공백 문자가 빠진 곳을 대비한 안전장치
    else:
        threshold = 0.25 * size
        g = sorted(x for x in gaps if x >= 0)
        if len(g) >= 3:
            jumps = [g[i + 1] - g[i] for i in range(len(g) - 1)]
            big = max(jumps)
            if big >= 0.08 * size:
                # 가장 큰 틈이 아니라 '아래에서부터 처음 나오는 뚜렷한 틈'을 기준으로 삼는다.
                # (문장부호 뒤처럼 유난히 넓은 간격 하나가 기준을 끌어올리지 않게)
                i = next(k for k, j in enumerate(jumps) if j >= max(0.08 * size, 0.4 * big))
                threshold = max((g[i] + g[i + 1]) / 2, 0.15 * size)

    out, prev, space_between, bold = [], None, False, False
    for c in chars:
        if not c["text"].strip():
            space_between = True
            continue
        if prev is not None and (space_between or c["x0"] - prev["x1"] > threshold):
            out.append(" ")
        if mark_bold and _is_bold(c) != bold:
            bold = not bold
            out.append(B_ON if bold else B_OFF)
        out.append(c["text"])
        prev, space_between = c, False
    if bold:
        out.append(B_OFF)
    return "".join(out)


def _make_segment(chars: list[dict], page_no: int, row: float, mark_bold: bool) -> Item | None:
    text = _segment_text(chars, mark_bold)
    if not plain(text).strip():
        return None
    solid = [c for c in chars if c["text"].strip()]
    bold_ratio = sum(1 for c in solid if _is_bold(c)) / len(solid)
    return Item(
        kind="line",
        page=page_no,
        x0=min(c["x0"] for c in solid),
        x1=max(c["x1"] for c in solid),
        top=min(c["top"] for c in solid),
        bottom=max(c["bottom"] for c in solid),
        text=text,
        size=round(statistics.median(c["size"] for c in solid), 1),
        bold=bold_ratio >= 0.6,
        row=row,
        trail_space=not chars[-1]["text"].strip(),
    )


def _page_items(page, page_no: int, opts: Options, stats: Counter | None = None, mark_bold: bool = True) -> list[Item]:
    stats = stats if stats is not None else Counter()
    items: list[Item] = []

    # (1) 선이 있는 표 찾기 — 표 영역의 글자는 본문 줄에서 빼고 표로 따로 처리
    table_boxes = []
    if opts.extract_tables:
        for t in page.find_tables():
            rows = t.extract()
            rows = [[_clean_cell(c) for c in r] for r in rows if r]
            rows = _drop_empty(rows)
            if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                x0, top, x1, bottom = t.bbox
                items.append(Item("table", page_no, x0, x1, top, bottom, rows=rows, row=top))
                table_boxes.append(t.bbox)

    chars = [c for c in _usable_chars(page, stats) if not any(_inside(c, b) for b in table_boxes)]

    # (2) 글자 -> 같은 줄로 묶기. 글꼴이 다르면 높이가 조금씩 어긋나므로 글자 가운데 높이로 판단
    chars.sort(key=lambda c: ((c["top"] + c["bottom"]) / 2, c["x0"]))
    rows: list[list[dict]] = []
    for c in chars:
        mid = (c["top"] + c["bottom"]) / 2
        if rows:
            ref = rows[-1]
            ref_mid = statistics.median((x["top"] + x["bottom"]) / 2 for x in ref[-8:])
            if abs(mid - ref_mid) <= max(1.5, 0.4 * c["size"]):
                ref.append(c)
                continue
        rows.append([c])

    # (3) 한 줄 안에서 간격이 크게 벌어지면 조각을 나눔 (2단 편집, 왼쪽 항목 + 오른쪽 내용 등)
    for row in rows:
        row.sort(key=lambda c: c["x0"])
        key = round(statistics.median(c["bottom"] for c in row), 2)
        seg, last_solid = [], None
        for c in row:
            if c["text"].strip():
                if last_solid is not None:
                    size = max(c["size"], last_solid["size"], 1)
                    gap = c["x0"] - last_solid["x1"]
                    # 크게 벌어졌거나, 글자 하나 이상 벌어지면서 굵기가 바뀌면 다른 칸
                    style_break = _is_bold(c) != _is_bold(last_solid) and gap > 1.0 * size
                    if gap > max(1.8 * size, 12) or style_break:
                        item = _make_segment(seg, page_no, key, mark_bold)
                        if item:
                            items.append(item)
                        seg = []
                last_solid = c
            seg.append(c)
        item = _make_segment(seg, page_no, key, mark_bold)
        if item:
            items.append(item)

    return items


# ---------------------------------------------------------------------------
# 2. 머리글·바닥글·쪽번호 제거
# ---------------------------------------------------------------------------

PAGE_NUM_RE = re.compile(
    r"^\s*(?:[-–—·•|]\s*)?(?:p\.?\s*|page\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?(?:\s*쪽)?(?:\s*[-–—·•|])?\s*$", re.I
)
EDGE_NUM_RE = re.compile(r"^\s*(\d{1,4})(?!\d)|(?<!\d)(\d{1,4})\s*$")


def _normalize_key(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", "", text))


def _remove_header_footer(pages: list[list[Item]], heights: list[float], widths: list[float]) -> int:
    """머리글·바닥글·쪽번호를 지운다. 판단 기준은 세 가지:

    1) 위·아래 여백(12%)에 있고, 숫자만 바꿔 보면 여러 쪽에 똑같이 나오는 줄 (예: '논문지 | 제12권')
    2) 여백에 있고 맨 앞/뒤 숫자가 쪽 순서와 같이 1씩 늘어나는 줄
       -> 짝수 쪽 '10 도서관 소식', 홀수 쪽 '겨울 독서 캠프 11' 처럼 글이 번갈아 바뀌어도 잡힘
    3) 여백에 있는 '- 3 -', '3 / 10', 'p. 3' 같은 쪽번호 모양의 줄
    """
    n = len(pages)
    need = max(2, round(n * 0.3))
    margin_lines = []  # (page_idx, item, text)
    for i, items in enumerate(pages):
        h = heights[i]
        for it in items:
            t = plain(it.text)
            if (
                it.kind == "line"
                and len(t) <= 80
                and it.x1 - it.x0 < widths[i] * 0.6  # 본문처럼 꽉 찬 줄은 머리글로 보지 않음
                and (it.bottom < h * 0.12 or it.top > h * 0.88)
            ):
                margin_lines.append((i, it, t))

    key_pages: dict[str, set] = {}
    offset_pages: dict[tuple, set] = {}
    for i, it, t in margin_lines:
        key_pages.setdefault(_normalize_key(t), set()).add(i)
        m = EDGE_NUM_RE.search(t)
        if m:
            num = int(m.group(1) or m.group(2))
            offset_pages.setdefault((num - i, it.top > heights[i] / 2), set()).add(i)

    removed = 0
    for i, it, t in margin_lines:
        repeated = len(key_pages[_normalize_key(t)]) >= need
        numbered = False
        m = EDGE_NUM_RE.search(t)
        if m:
            num = int(m.group(1) or m.group(2))
            numbered = len(offset_pages[(num - i, it.top > heights[i] / 2)]) >= need
        if repeated or numbered or PAGE_NUM_RE.match(t):
            pages[i].remove(it)
            removed += 1
    return removed


# ---------------------------------------------------------------------------
# 3. 2단 편집 감지 + 읽는 순서 정렬
# ---------------------------------------------------------------------------


def _by_pos(it: Item):
    return (it.row, it.x0)


def _order_page(items: list[Item], width: float, detect_columns: bool) -> tuple[list[Item], bool]:
    if not detect_columns or not items:
        return sorted(items, key=_by_pos), False

    mid, tol = width / 2, width * 0.03
    left = [it for it in items if it.x1 <= mid + tol and it.x0 < mid]
    right = [it for it in items if it.x0 >= mid - tol and it.x1 > mid]
    span = [it for it in items if it not in left and it not in right]

    two_col = (
        len(left) >= 6
        and len(right) >= 6
        and statistics.median(it.x1 - it.x0 for it in left) >= width * 0.25
        and statistics.median(it.x1 - it.x0 for it in right) >= width * 0.25
        and len(span) <= 0.3 * len(items)
    )
    if not two_col:
        return sorted(items, key=_by_pos), False

    for it in left:
        it.column = 1
    for it in right:
        it.column = 2

    # 양쪽 단에 걸친 줄(제목·초록 등)을 경계로 구간을 나누고,
    # 각 구간 안에서는 왼쪽 단을 다 읽은 뒤 오른쪽 단을 읽는다.
    ordered: list[Item] = []
    rest_left, rest_right = sorted(left, key=_by_pos), sorted(right, key=_by_pos)
    for s in sorted(span, key=_by_pos):
        ordered += [it for it in rest_left if it.top < s.top] + [it for it in rest_right if it.top < s.top]
        rest_left = [it for it in rest_left if it.top >= s.top]
        rest_right = [it for it in rest_right if it.top >= s.top]
        ordered.append(s)
    return ordered + rest_left + rest_right, True


# ---------------------------------------------------------------------------
# 4. '항목  내용' 배치 -> 표 (선 없는 정보표, 판권 정보 등)
# ---------------------------------------------------------------------------


def _text_columns(groups: list[list[Item]], j: int, width: float):
    """나란히 놓인 글상자 두 개(왼쪽 상자 / 오른쪽 상자)는 표가 아니라 두 단의 글이다.
    한 줄에 조각이 둘이고 양쪽 모두 폭이 넓은 줄이 3줄 이상 이어지면, 왼쪽 상자를 다 읽고 오른쪽 상자를 읽는다."""
    g = groups[j]
    if len(g) != 2 or g[1].x0 <= g[0].x1:
        return None
    gutter = (g[0].x1 + g[1].x0) / 2
    on_left = lambda x: x.x1 <= gutter + 2
    on_right = lambda x: x.x0 >= gutter - 2
    run, k = [g], j + 1
    while k < len(groups):
        h, last = groups[k], run[-1]
        if h[0].kind != "line" or len(h) > 2:
            break
        size = max(x.size for x in last)
        if min(x.top for x in h) - max(x.bottom for x in last) > 3 * size:
            break
        if not all(on_left(x) or on_right(x) for x in h):
            break
        if len(h) == 2 and not (on_left(h[0]) and on_right(h[1])):
            break
        run.append(h)
        k += 1
    lefts = [x for r in run for x in r if on_left(x)]
    rights = [x for r in run for x in r if not on_left(x)]

    def wide(a):  # 상자 안에는 짧은 줄도 섞이므로 '긴 쪽 4분의 1' 줄의 폭으로 판단
        if not a:
            return False
        w = sorted(x.x1 - x.x0 for x in a)
        return w[int(len(w) * 0.75)] >= 0.26 * width

    if sum(len(r) == 2 for r in run) < 3 or not wide(lefts) or not wide(rights):
        return None
    for x in lefts:
        x.column = 1
    for x in rights:
        x.column = 2
    return lefts + rights, k


def _group_kv(items: list[Item], width: float, stats: Counter) -> list[Item]:
    """한 줄이 왼쪽 항목 / 오른쪽 내용처럼 여러 조각으로 나뉜 줄이 2줄 이상 이어지면 표로 묶는다.

    예)  제출 기한 ........... 12월 8일
         제출 방법 ........... LMS 업로드. 파일 이름은
                               학번_이름 형식.       <- 내용만 있는 줄은 위 칸에 이어 붙임
    """
    groups: list[list[Item]] = []
    for it in items:
        if groups and it.kind == "line" and groups[-1][0].kind == "line" and groups[-1][0].row == it.row:
            groups[-1].append(it)
        else:
            groups.append([it])

    out: list[Item] = []
    j = 0
    while j < len(groups):
        g = groups[j]
        n = len(g)
        if n == 2 and g[0].kind == "line" and g[0].column == 0:
            tc = _text_columns(groups, j, width)
            if tc:
                out.extend(tc[0])
                stats["나란한 글상자"] += 1
                j = tc[1]
                continue
        if n >= 2 and g[0].kind == "line" and g[0].column == 0:
            run, k = [g], j + 1
            while k < len(groups):
                h, last = groups[k], run[-1]
                size = max(x.size for x in last)
                if h[0].kind != "line" or h[0].top - max(x.bottom for x in last) > 3 * size:
                    break
                if len(h) == n and abs(h[0].x0 - g[0].x0) < 8:
                    run.append(h)
                elif len(h) == 1 and h[0].x0 > last[0].x1 + 5 and len(run[-1]) == n:
                    run.append(h)  # 내용 칸의 둘째 줄
                else:
                    break
                k += 1
            if sum(len(r) == n for r in run) >= 2:
                rows: list[list[str]] = []
                for r in run:
                    if len(r) == n:
                        rows.append([plain(x.text).strip() for x in r])
                    else:
                        rows[-1][-1] += " " + plain(r[0].text).strip()
                cells = [x for r in run for x in r]
                kind = "kv" if n == 2 else "table"
                out.append(
                    Item(kind, g[0].page, min(x.x0 for x in cells), max(x.x1 for x in cells),
                         g[0].top, max(x.bottom for x in cells), rows=rows, row=g[0].row)
                )
                stats["항목·내용 표"] += 1
                j = k
                continue
        out.extend(g)
        j += 1
    return out


# ---------------------------------------------------------------------------
# 5. 띄어쓰기·기호 보정
# ---------------------------------------------------------------------------

UNITS = (
    "학년도|학년|학기|교시|시간|개월|퍼센트|페이지|년|월|일|시|분|초|인|명|개|점|회|차|번|주|장|절|쪽|원|만|억|층|호|세|살|권|건|곳|배|위|등"
)
# 단위 뒤에 올 수 있는 말(조사·접미사)만 허용 -> '2 명확한' 같은 오보정 방지
AFTER_UNIT = r"(?=$|[^가-힣]|당|간|도|째|까지|부터|의|에|은|는|이|가|을|를|로|과|와|씩|짜리|이내|이상|이하|정도|동안|부|중|전|후|말|초)"
NUM_UNIT_RE = re.compile(rf"(\d)\s+(?=(?:{UNITS}){AFTER_UNIT})")
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.:;!?%)\]}」』])")
SPACE_AFTER_OPEN_RE = re.compile(r"([(\[{「『])\s+")
MULTI_SPACE_RE = re.compile(r"[ \t 　]{2,}")
LETTER_SPACED_RE = re.compile(r"(?<![가-힣])((?:[가-힣] ){3,}[가-힣])(?![가-힣])")


def fix_spacing(text: str, counter: Counter | None = None) -> str:
    counter = counter if counter is not None else Counter()

    text, n = MULTI_SPACE_RE.subn(" ", text)
    counter["겹친 공백"] += n

    # '발 표 안 내' 처럼 글자마다 띄운 제목 -> '발표안내'
    def _join(m):
        counter["글자 사이 공백"] += 1
        return m.group(1).replace(" ", "")

    text = LETTER_SPACED_RE.sub(_join, text)

    text, n = NUM_UNIT_RE.subn(r"\1", text)
    counter["숫자+단위 공백"] += n
    text, n = SPACE_BEFORE_PUNCT_RE.subn(r"\1", text)
    counter["문장부호 앞 공백"] += n
    text, n = SPACE_AFTER_OPEN_RE.subn(r"\1", text)
    counter["여는 괄호 뒤 공백"] += n
    return text.strip()


def _clean_cell(cell) -> str:
    """칸 안의 줄바꿈은 \n 으로 남겨 두었다가, 본문과 같은 규칙(LineJoiner)으로 붙일지 띄울지 정한다."""
    if cell is None:
        return ""
    return re.sub(r"[ \t]*\n[ \t]*", "\n", str(cell)).strip()


def _drop_empty(rows: list[list[str]]) -> list[list[str]]:
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return rows
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    keep = [j for j in range(width) if any(r[j] for r in rows)]
    return [[r[j] for j in keep] for r in rows]


# ---------------------------------------------------------------------------
# 6. 줄 이을 때 띄어쓰기 판단
# ---------------------------------------------------------------------------

# 줄 맨 앞에 오면 '앞 단어에 붙는 말'(조사·어미)일 가능성이 큰 것들
JOSA = set(
    "은 는 이 가 을 를 의 에 와 과 로 도 만 요 다 며 고 서 게 지 죠 나 랑 께 엔 야 여 라 란 든 "
    "에서 에게 으로 까지 부터 처럼 보다 께서 이다 이며 이고 이나 이라 이란 라고 마다 조차 밖에 한테 이랑 "
    "입니다 습니다 니다 합니다 됩니다 했습니다 했다 한다 하다 하는 하고 하며 해서 하여 되어 되는 되었다 된다 시오 "
    "들 들은 들이 들을 들의 들에 들에게 들과 들도 들로 들만 다면 다는 다고 다가 다니 "
    "에는 에도 에만 으로는 으로도 에서는 에서도 에게는 와는 과는 해 해서 해야 해도 했고 했으며 했던".split()
)
ENDING_PREFIX = ("습니다", "니다", "입니다", "합니다", "됩니다", "했습니다", "하였", "되었", "였다", "었다", "겠다")
# 한 글자짜리지만 혼자 단어로 자주 쓰이는 말 (이게 줄 끝에 있으면 단어가 끝난 것)
SINGLE_WORDS = set(
    "할 될 갈 볼 올 해 그 이 저 수 것 더 잘 못 안 또 꼭 좀 한 두 세 네 각 전 총 약 및 등 데 때 줄 듯 뿐 채 건 걸 게 곳 분 개 번 왜 늘 곧 "
    "참 막 큰 새 첫 온 단 내 제 너 날 땅 집 차 책 길 일 말 눈 손 물 불 산 강".split()
)
# 줄 맨 앞에 혼자 오면 독립된 단어일 가능성이 큰 한 글자
R_SINGLE_WORDS = set("수 것 더 잘 못 안 또 꼭 좀 등 및 때 줄 듯 뿐 채 곳 번 중".split())
# 단어 끝에 흔히 오는 조사·어미 글자
WORD_FINAL = set("은는이가을를의에로며고서게한할될된던와과도만")
CORE_RE = re.compile(r"^[^가-힣A-Za-z0-9]*(.*?)[^가-힣A-Za-z0-9]*$")


def _core(token: str) -> str:
    return CORE_RE.match(token).group(1)


class LineJoiner:
    """줄과 줄을 이을 때 사이에 띄어쓰기를 넣을지 결정한다.

    한글 문서 편집기는 단어 중간에서도 줄을 바꾸기 때문에('도서' / '관에'),
    무조건 띄어 붙이면 '도서 관에'가 되고, 무조건 붙이면 '우리는도서관에'가 된다.
    그래서 다음 근거를 차례로 본다.
      1) PDF에서 줄 끝에 공백 문자가 있었으면 -> 띄움
      2) 다음 줄이 조사·어미로 시작하면 (예: '학생' / '들은') -> 붙임
      3) 같은 문서 안에 붙인 단어가 실제로 나온 적이 있으면 (예: 본문 다른 곳의 '도서관') -> 붙임
      4) 앞/뒤 조각이 문서 안에서 독립된 단어로 쓰인 적이 있으면 -> 띄움
      5) 그래도 모르겠으면 -> 문서 전체를 미리 훑어서 '단어 중간 줄바꿈 문서'면 붙이고, 아니면 띄움
    """

    def __init__(self, lines: list[Item]):
        self.vocab: Counter = Counter()
        for it in lines:
            tokens = plain(it.text).split()
            for t in tokens[1:-1]:  # 줄 맨 앞/뒤 단어는 잘린 조각일 수 있으므로 제외
                core = _core(t)
                if core:
                    self.vocab[core] += 1
        self.prefixes = {w[:k] for w in self.vocab for k in range(2, len(w) + 1)}
        self.prior = Counter()  # 문서 전체를 미리 훑어 본 결과 'join' / 'space'

    def _decide(self, prev: Item, left: str, right: str) -> str | None:
        if prev.trail_space:
            return "space"
        l_tok, r_tok = left.split()[-1], right.split()[0]
        L, R = _core(l_tok), _core(r_tok)
        if not L or not R or not re.search(r"[가-힣]$", l_tok) or not re.match(r"[가-힣]", r_tok):
            return "space"  # 한글끼리 만나는 곳이 아니면(문장부호, 영어, 숫자) 띄움
        if len(L) >= 2 and L[-1] in "게고어아지도" and R[0] in "되하있없주보싶않못":
            return "space"  # '있게' / '되었고' 처럼 보조 용언이 이어지는 경우
        if R[0] in "해했" and L[-1] in "을를은는이가의도":
            return "space"  # '이야기를' / '해도' 처럼 목적어·주어 뒤에 오는 '하다'는 따로 쓴 말
        if R in JOSA or R.startswith(ENDING_PREFIX):
            return "join"
        joined = L + R
        for k in range(len(joined), len(L), -1):
            piece = joined[:k]
            if self.vocab.get(piece) or (k >= len(L) + 1 + (len(L) > 1) and piece in self.prefixes):
                return "join"  # 문서 다른 곳에 붙인 형태가 나옴 ('프로' / '그램이' <- '프로그램을')
        # 한 글자 조각은 문서 어딘가에 혼자 쓰였더라도 단어 조각일 수 있어서 목록으로만 판단
        if (len(L) > 1 and self.vocab.get(L)) or (len(L) == 1 and L in SINGLE_WORDS):
            return "space"
        if self.vocab.get(R) or (len(R) == 1 and R in R_SINGLE_WORDS):
            return "space"  # 뒤 조각이 문서 다른 곳에서 독립된 단어로 쓰임 ('직접' / '문제를')
        if len(L) >= 2 and L[-1] in WORD_FINAL:  # '학생이' / '참여했다' 처럼 조사·어미로 끝난 조각
            return "space"
        return None  # 근거 부족 -> 이 문서에서 더 많이 나온 쪽을 따름

    def _fallback(self, l_tok: str) -> str:
        """근거가 없을 때. 문서 전체를 훑어 본 결과로 이 문서가 단어 중간에서도 줄을 바꾸는 문서인지 판단한다.

        - 띄어쓰기 자리에서만 줄을 바꾸는 문서(워드·웹)는 '붙임' 판단이 거의 안 나온다 -> 띄움
        - 단어 중간에서도 줄을 바꾸는 문서는 근거 없는 조각 대부분이 잘린 단어다 -> 붙임.
          단, 앞 조각이 'ㄴ/ㄹ' 받침으로 끝나면('새로운', '할') 꾸미는 말이 끝난 것으로 보고 띄움
        """
        total = self.prior["join"] + self.prior["space"]
        if not total or self.prior["join"] / total < 0.25:
            return "space"
        last = _core(l_tok)[-1:] or " "
        if len(_core(l_tok)) >= 2 and "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 in (4, 8):
            return "space"
        return "join"

    def join(self, left: str, right: str, prev: Item) -> str:
        pl, pr = plain(left), plain(right)
        if not pl.strip() or not pr.strip():
            return left + right
        # 영어 하이픈 줄바꿈: "infor-" + "mation" -> "information"
        if re.search(r"[A-Za-z]-$", pl) and re.match(r"[a-z]", pr):
            return left.rstrip()[:-1] + right if left.rstrip().endswith("-") else left + right
        decision = self._decide(prev, pl, pr)
        if not decision:
            decision = self._fallback(pl.split()[-1])
        return left + ("" if decision == "join" else " ") + right


# ---------------------------------------------------------------------------
# 7. 줄 -> 제목 / 문단 / 목록 / 표
# ---------------------------------------------------------------------------

BULLET_RE = re.compile(r"^\s*([•●○◦▪■□◆◇▶▷►‣∙·\-–*※]|\(?\d{1,2}[.)]|[①-⑳]|[가-하][.)]|[a-zA-Z][.)])\s*")
SYMBOL_BULLET_RE = re.compile(r"^\s*([•●○◦▪■□◆◇▶▷►‣∙·\-–*※]|[①-⑳])")
SENTENCE_END_RE = re.compile(r"([.!?。…]|다|요|음|함|됨|임)[\"'”’)\]]*$")


def _join_cell(cell: str, joiner) -> str:
    out = ""
    for part in str(cell).split("\n"):
        part = part.strip()
        if part:
            out = joiner.join(out, part, Item("line", 0, 0, 0, 0, 0)) if out else part
    return out


def _body_size(items: list[Item]) -> float:
    c = Counter()
    for it in items:
        if it.kind == "line":
            c[it.size] += len(plain(it.text))
    return c.most_common(1)[0][0] if c else 10.0


def _build_blocks(ordered_pages: list[list[Item]], widths: list[float], opts: Options, stats: Counter) -> list[Block]:
    all_lines = [it for page in ordered_pages for it in page if it.kind == "line"]
    body = _body_size(all_lines)

    # 제목 크기 순위 -> 제목 수준(# / ## / ###)
    heading_sizes = sorted({it.size for it in all_lines if it.size >= body * 1.15}, reverse=True)
    size_level = {s: min(i + 1, 3) for i, s in enumerate(heading_sizes)}
    bold_level = min(len(heading_sizes) + 1, 4)

    def heading_level(it: Item) -> int:
        if not opts.detect_headings:
            return 0
        t = plain(it.text)
        if it.size in size_level and len(t) <= 80 and not (len(t) > 25 and SENTENCE_END_RE.search(t)):
            return size_level[it.size]
        if (
            it.bold
            and len(t) <= 40
            and not is_full(it)  # 굵은 글씨로 줄을 꽉 채웠다면 제목이 아니라 강조된 본문
            and it.size >= body * 0.95
            and not BULLET_RE.match(t)
            and not SENTENCE_END_RE.search(t)
            and not re.search(r"[\"“”'‘’?!,]", t)  # 인용문·대사는 제목이 아님
        ):
            return bold_level
        return 0

    # 같은 문단 안의 '보통 줄 간격' 추정
    gaps = []
    for page in ordered_pages:
        lines = [it for it in page if it.kind == "line"]
        for a, b in zip(lines, lines[1:]):
            g = b.top - a.bottom
            if a.column == b.column and abs(a.size - b.size) < 0.6 and 0 <= g < 2 * a.size:
                gaps.append(g)
    normal_gap = statistics.median(gaps) if gaps else body * 0.4
    para_gap = normal_gap * 1.6 + 1.0

    # 단(column)마다 본문의 왼쪽 끝 / 오른쪽 끝.
    # 그냥 최솟값·최댓값을 쓰면 튀어나온 줄 하나 때문에 판단이 틀어지므로 두 번째 값을 쓴다.
    xs0: dict[tuple[int, int], list[int]] = {}
    xs1: dict[tuple[int, int], list[int]] = {}
    for it in all_lines:
        xs0.setdefault((it.page, it.column), []).append(round(it.x0))
        xs1.setdefault((it.page, it.column), []).append(round(it.x1))

    def second(xs: list[int], from_right: bool) -> float:
        """두 번째로 바깥쪽 값 = 적어도 두 줄이 닿는 경계 (한 줄만 튀어나온 경우 무시)."""
        xs = sorted(xs, reverse=from_right)
        return xs[1] if len(xs) >= 2 else xs[0]

    left_edge = {k: second(v, False) for k, v in xs0.items()}
    right_edge = {k: second(v, True) for k, v in xs1.items()}

    def is_full(line: Item) -> bool:
        # 한 단이면 쪽 폭의 12%, 좁은 단(2단·글상자)이면 그 단 폭의 12%까지 봐준다
        R = right_edge.get((line.page, line.column), line.x1)
        L = left_edge.get((line.page, line.column), line.x0)
        return line.x1 >= R - 0.12 * ((R - L) if line.column else widths[line.page - 1])

    def align_of(line: Item) -> str:
        if not opts.keep_style:
            return "left"
        w = widths[line.page - 1]
        L = left_edge.get((line.page, line.column), line.x0)
        R = right_edge.get((line.page, line.column), line.x1)
        if is_full(line) and line.x0 <= L + 0.04 * w:
            return "justify"
        if abs((line.x0 + line.x1) / 2 - (L + R) / 2) <= 0.04 * w and line.x0 > L + 0.04 * w:
            return "center"
        if abs(line.x1 - R) <= 0.03 * w and line.x0 > L + 0.25 * w:
            return "right"
        return "left"

    def indented(line: Item) -> bool:
        L = left_edge.get((line.page, line.column), line.x0)
        return line.x0 > L + 0.6 * line.size

    joiner = LineJoiner(all_lines)
    # 실제로 잇기 전에 문서 전체의 줄바꿈 지점을 한 번 훑어서,
    # 이 문서가 '단어 중간에서 줄을 바꾸는 문서'인지 '띄어쓰기 자리에서 바꾸는 문서'인지 미리 파악
    for a, b in zip(all_lines, all_lines[1:]):
        if a.page == b.page and a.column == b.column and is_full(a):
            d = joiner._decide(a, plain(a.text), plain(b.text))
            if d:
                joiner.prior[d] += 1
    blocks: list[Block] = []
    prev: Item | None = None  # 마지막으로 블록에 들어간 줄

    for page_items in ordered_pages:
        if opts.page_markers and page_items:
            blocks.append(Block("page", page=page_items[0].page))
            prev = None
        for it in page_items:
            if it.kind == "image":
                blocks.append(Block("image", page=it.page, image=it.rows))
                prev = None
                continue
            if it.kind in ("table", "kv"):
                rows = [[_join_cell(c, joiner) for c in r] for r in it.rows]
                last = blocks[-1] if blocks else None
                # 쪽이 바뀌며 잘린 표(바로 앞 쪽 끝의 표와 칸 수가 같음)는 하나로 이어 붙임
                if (it.kind == "table" and last is not None and last.kind == "table"
                        and last.page == it.page - 1 and len(last.rows[0]) == len(rows[0])):
                    last.rows.extend(rows)
                    last.page = it.page
                    stats["이어 붙인 표"] += 1
                    prev = None
                    continue
                blocks.append(Block(it.kind, rows=rows, page=it.page))
                stats["표"] += it.kind == "table"
                prev = None
                continue

            text = it.text
            t = plain(text)
            bullet = BULLET_RE.match(t)
            # '가.', '1.', 'a.' 같은 번호는 약한 근거: 한글 문서에서는 '…하였' / '다. 특히…' 처럼
            # 문장 끝 '다.'가 다음 줄 맨 앞에 오는 일이 흔해서 번호로 착각하기 쉽다.
            weak_bullet = bool(bullet) and not SYMBOL_BULLET_RE.match(t)

            # (가) 앞 줄에 이어지는 줄인가? — 제목 판단보다 먼저 본다.
            #     앞 줄이 끝까지 찼고 문장이 안 끝났다면, 이 줄이 크고 굵어도(강조) 같은 문단이다.
            if (
                opts.merge_lines
                and prev is not None
                and blocks
                and blocks[-1].kind in ("paragraph", "list")
                and (not bullet or (weak_bullet and not SENTENCE_END_RE.search(plain(prev.text))))
                and is_full(prev)
            ):
                prev_t = plain(prev.text)
                same_flow = prev.page == it.page and prev.column == it.column
                unfinished = not SENTENCE_END_RE.search(prev_t)
                same_size = abs(prev.size - it.size) < 0.6
                if same_flow:
                    gap = it.top - prev.bottom
                    close = 0 <= gap <= para_gap * (1.0 if same_size else 1.8)
                    # 문장이 끝난 뒤 들여쓴 줄은 새 문단
                    if not unfinished and indented(it) and not indented(prev):
                        close = False
                else:
                    close = unfinished  # 쪽/단이 바뀌어도 문장 중간에서 끝났으면 이어 붙임
                if blocks[-1].kind == "list":
                    close = close and it.x0 > prev.x0 - 2  # 목록의 둘째 줄은 들여쓰기 되어 있어야 함
                if close and (same_size or unfinished):
                    blocks[-1].text = joiner.join(blocks[-1].text, text, prev)
                    stats["이어 붙인 줄"] += 1
                    prev = it
                    continue

            # (나) 제목인가?
            lvl = heading_level(it)
            if lvl:
                # 여러 줄로 나뉜 긴 제목은 하나로
                if (
                    prev is not None
                    and blocks
                    and blocks[-1].kind == "heading"
                    and blocks[-1].level == lvl
                    and prev.page == it.page
                    and 0 <= it.top - prev.bottom <= para_gap
                ):
                    blocks[-1].text += " " + t.strip()
                else:
                    blocks.append(Block("heading", text=t.strip(), level=lvl, page=it.page, align=align_of(it)))
                    stats["제목"] += 1
                prev = it
                continue

            # (다) 목록 / 새 문단
            if bullet:
                blocks.append(Block("list", text=text, page=it.page))
                stats["목록"] += 1
            else:
                blocks.append(Block("paragraph", text=text, page=it.page, align=align_of(it)))
            prev = it

    return blocks


# ---------------------------------------------------------------------------
# 8. 출력: 마크다운 / 일반 텍스트 / HTML / 워드 / 엑셀
# ---------------------------------------------------------------------------

BOLD_SPAN_RE = re.compile(f"{B_ON}(.*?){B_OFF}", re.S)


def _tidy_bold(text: str) -> str:
    """붙어 있는 굵게 구간 합치기, 내용 없는 구간 지우기."""
    text = text.replace(B_OFF + B_ON, "").replace(B_OFF + " " + B_ON, " ")
    return BOLD_SPAN_RE.sub(lambda m: m.group(0) if m.group(1).strip() else m.group(1), text)


def _wrap_bold(text: str, start: str, end: str, escape=lambda s: s) -> str:
    out, pos = [], 0
    text = _tidy_bold(text)
    for m in BOLD_SPAN_RE.finditer(text):
        out.append(escape(plain(text[pos:m.start()])))
        inner = m.group(1)
        core = inner.strip()
        lead, trail = inner[: len(inner) - len(inner.lstrip())], inner[len(inner.rstrip()):]
        out.append(lead + start + escape(plain(core)) + end + trail)
        pos = m.end()
    out.append(escape(plain(text[pos:])))
    return "".join(out)


def _md_inline(text: str) -> str:
    return _wrap_bold(text, "**", "**")


def _html_inline(text: str) -> str:
    return _wrap_bold(text, "<b>", "</b>", html_lib.escape)


def _split_bullet(text: str) -> tuple[str, str]:
    """목록 항목을 (기호, 나머지) 로 나눈다. 나머지에는 굵게 표시가 살아 있다."""
    p = plain(text)
    m = BULLET_RE.match(p)
    if not m:
        return "", text
    # 순수 텍스트 위치 -> 굵게 기호가 섞인 원래 문자열 위치로 바꾸기
    count, idx, opened = 0, 0, False
    while idx < len(text) and count < m.end():
        ch = text[idx]
        if ch == B_ON:
            opened = True
        elif ch == B_OFF:
            opened = False
        else:
            count += 1
        idx += 1
    rest = text[idx:]
    return m.group(1), (B_ON + rest if opened else rest)


def _list_mark(mark: str) -> str:
    if re.match(r"\(?\d{1,2}[.)]|[①-⑳]|[가-하][.)]|[a-zA-Z][.)]|※", mark):
        return mark  # 번호와 ※는 그대로 살림
    return "-"


def _md_escape(cell: str) -> str:
    return cell.replace("|", "\\|")


def table_to_markdown(rows: list[list[str]]) -> str:
    head, *body = rows
    out = ["| " + " | ".join(_md_escape(c) for c in head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_md_escape(c) for c in r) + " |" for r in body]
    return "\n".join(out)


def render_markdown(blocks: list[Block]) -> str:
    parts: list[tuple[str, str]] = []  # (종류, 내용)
    for b in blocks:
        if b.kind == "page":
            parts.append(("page", f"<!-- {b.page}쪽 -->"))
        elif b.kind == "heading":
            parts.append(("heading", "#" * b.level + " " + b.text))
        elif b.kind == "table":
            parts.append(("table", table_to_markdown(b.rows)))
        elif b.kind == "kv":
            parts.append(("kv", "\n".join(f"- **{_md_escape(k)}**: {v}" for k, v in b.rows)))
        elif b.kind == "image":
            parts.append(("image", f"*({b.page}쪽: 그림만 있는 쪽)*"))
        elif b.kind == "list":
            mark, rest = _split_bullet(b.text)
            parts.append(("list" if _list_mark(mark) != "※" else "note", f"{_list_mark(mark)} {_md_inline(rest)}"))
        else:
            parts.append(("paragraph", _md_inline(b.text)))
    out = []
    for i, (kind, p) in enumerate(parts):
        glued = kind == "list" and i and parts[i - 1][0] == "list"  # 연속된 목록은 빈 줄 없이
        if i and not glued:
            out.append("")
        out.append(p)
    return "\n".join(out).strip() + "\n"


def render_plain(blocks: list[Block]) -> str:
    out = []
    for b in blocks:
        if b.kind == "page":
            out.append(f"\n[{b.page}쪽]")
        elif b.kind == "table":
            out.append("\n".join("\t".join(r) for r in b.rows))
        elif b.kind == "kv":
            out.append("\n".join(f"{k}: {v}" for k, v in b.rows))
        elif b.kind == "image":
            out.append(f"[{b.page}쪽: 그림]")
        elif b.kind == "list":
            mark, rest = _split_bullet(b.text)
            mark = _list_mark(mark)
            out.append(f"{'•' if mark == '-' else mark} {plain(rest)}")
        else:
            out.append(plain(b.text))
    return "\n\n".join(out).strip() + "\n"


HTML_STYLE = """
body{font-family:"Noto Serif KR","KoPubWorld Batang","KoPubWorldBatang","바탕",Batang,serif;max-width:720px;
     margin:40px auto;padding:0 24px;line-height:1.85;color:#222;word-break:keep-all;font-size:16px}
h1,h2,h3,h4{font-family:"Noto Sans KR","맑은 고딕","Malgun Gothic",sans-serif;line-height:1.4;margin:1.6em 0 .6em}
h1{font-size:1.8em}h2{font-size:1.45em}h3{font-size:1.2em}h4{font-size:1.05em}
p{margin:0 0 1em}
.justify{text-align:justify}.center{text-align:center}.right{text-align:right}
ul{margin:0 0 1em;padding-left:1.4em}li{margin:.2em 0}
.note{margin:0 0 1em;padding-left:.2em}
table{border-collapse:collapse;margin:1em 0 1.4em;width:100%;font-size:.95em}
td,th{border:1px solid #ccc;padding:6px 10px;vertical-align:top;text-align:left}
thead th{background:#f3f3f3}
table.kv th{width:32%;background:#f7f7f7}.nw{white-space:nowrap;width:1%}
figure{margin:1.6em 0;text-align:center}figure img{max-width:100%;max-height:90vh;box-shadow:0 1px 6px rgba(0,0,0,.15)}
.page{color:#999;font-size:.8em;text-align:center;border-top:1px dashed #ccc;margin:2.4em 0 1.2em;padding-top:.4em}
"""


def _no_wrap(rows: list[list[str]]) -> list[bool]:
    """짧은 말만 있는 칸(번호, 《매장》 등)은 줄바꿈하지 않게 -> 긴 글 칸에 밀려 한 글자씩 세로로 끊기지 않음."""
    n = max(len(r) for r in rows)
    body = [r for r in rows if sum(1 for c in r if str(c).strip()) >= 2]
    return [n > 1 and bool(body) and all(len(str(r[j] if j < len(r) else "")) <= 12 for r in body) for j in range(n)]


def _span_row(r: list[str]) -> bool:
    """첫 칸에만 글이 있는 줄(표 제목, 설명 줄)은 칸을 합쳐 표 전체 폭으로."""
    return len(r) > 1 and bool(str(r[0]).strip()) and not any(str(c).strip() for c in r[1:])


def _table_html(rows: list[list[str]]) -> str:
    esc = html_lib.escape
    nw, n = _no_wrap(rows), max(len(r) for r in rows)

    def row(r, tag):
        if _span_row(r):
            return f'<tr><{tag} colspan="{n}">{esc(r[0])}</{tag}></tr>'
        cls = [' class="nw"' if x else "" for x in nw]
        return "<tr>" + "".join(f"<{tag}{cls[j]}>{esc(c)}</{tag}>" for j, c in enumerate(r)) + "</tr>"

    head, *rest = rows
    return f"<table><thead>{row(head, 'th')}</thead><tbody>{''.join(row(r, 'td') for r in rest)}</tbody></table>"


def render_html_body(blocks: list[Block]) -> str:
    """본문 부분만 HTML로 (편집기에서도 같이 씀)."""
    esc = html_lib.escape
    body: list[str] = []
    in_list = False
    for b in blocks:
        if b.kind == "list":
            mark, rest = _split_bullet(b.text)
            mark = _list_mark(mark)
            if mark == "-":
                if not in_list:
                    body.append("<ul>")
                    in_list = True
                body.append(f"<li>{_html_inline(rest)}</li>")
                continue
            if in_list:
                body.append("</ul>")
                in_list = False
            body.append(f'<p class="note">{esc(mark)} {_html_inline(rest)}</p>')
            continue
        if in_list:
            body.append("</ul>")
            in_list = False
        if b.kind == "page":
            body.append(f'<div class="page">{b.page}쪽</div>')
        elif b.kind == "heading":
            lvl = min(b.level, 4)
            cls = f' class="{b.align}"' if b.align in ("center", "right") else ""
            body.append(f"<h{lvl}{cls}>{esc(b.text)}</h{lvl}>")
        elif b.kind == "image":
            import base64

            data = base64.b64encode(b.image).decode()
            body.append(f'<figure><img src="data:image/jpeg;base64,{data}" alt="{b.page}쪽 그림"></figure>')
        elif b.kind == "kv":
            nw = ' class="nw"' if _no_wrap(b.rows)[0] else ""
            rows = "".join(f"<tr><th{nw}>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in b.rows)
            body.append(f'<table class="kv">{rows}</table>')
        elif b.kind == "table":
            body.append(_table_html(b.rows))
        else:
            body.append(f'<p class="{b.align}">{_html_inline(b.text)}</p>')
    if in_list:
        body.append("</ul>")
    return "\n".join(body)


def render_html(blocks: list[Block], title: str = "PDFlow") -> str:
    esc = html_lib.escape
    return (
        f'<!DOCTYPE html>\n<html lang="ko"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)}</title><style>{HTML_STYLE}</style></head>\n<body>\n"
        + render_html_body(blocks)
        + "\n</body></html>\n"
    )


def render_docx(blocks: list[Block], title: str = "PDFlow") -> bytes:
    """워드(.docx)로 내보내기 — 제목, 굵게, 정렬, 목록, 표를 살린다. (python-docx 필요)"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document()
    doc.core_properties.title = title

    def set_font(style, name, size=None):
        style.font.name = name
        if size:
            style.font.size = Pt(size)
        style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), name)

    set_font(doc.styles["Normal"], "바탕", 10.5)
    for i in range(1, 5):
        set_font(doc.styles[f"Heading {i}"], "맑은 고딕")

    aligns = {
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
        "left": WD_ALIGN_PARAGRAPH.LEFT,
    }

    def add_runs(par, text):
        text = _tidy_bold(text)
        pos = 0
        for m in BOLD_SPAN_RE.finditer(text):
            if m.start() > pos:
                par.add_run(plain(text[pos:m.start()]))
            par.add_run(plain(m.group(1))).bold = True
            pos = m.end()
        if pos < len(text):
            par.add_run(plain(text[pos:]))

    def add_table(rows, header: bool, kv: bool):
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        table.style = "Table Grid"
        for r, row in enumerate(rows):
            if not kv and _span_row(row):  # 표 제목·설명 줄은 칸을 합침
                cell = table.cell(r, 0).merge(table.cell(r, len(rows[0]) - 1))
                cell.text = ""
                cell.paragraphs[0].add_run(row[0]).bold = header and r == 0
                continue
            for c, val in enumerate(row):
                cell = table.cell(r, c)
                cell.text = ""
                run = cell.paragraphs[0].add_run(val)
                run.bold = (header and r == 0) or (kv and c == 0)
        doc.add_paragraph()

    first_page = True
    for b in blocks:
        if b.kind == "page":
            if not first_page:
                doc.add_page_break()
            first_page = False
        elif b.kind == "heading":
            h = doc.add_heading(b.text, level=min(b.level, 4))
            h.alignment = aligns.get(b.align)
        elif b.kind == "image":
            from docx.shared import Cm

            doc.add_picture(io.BytesIO(b.image), height=Cm(20))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif b.kind == "kv":
            add_table(b.rows, header=False, kv=True)
        elif b.kind == "table":
            add_table(b.rows, header=True, kv=False)
        elif b.kind == "list":
            mark, rest = _split_bullet(b.text)
            mark = _list_mark(mark)
            if mark == "-":
                add_runs(doc.add_paragraph(style="List Bullet"), rest)
            else:
                add_runs(doc.add_paragraph(), f"{mark} {rest}")
        else:
            p = doc.add_paragraph()
            p.alignment = aligns.get(b.align)
            add_runs(p, b.text)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def table_to_dataframe(rows: list[list[str]]):
    """표의 첫 줄을 머리글로 쓰는 DataFrame. 머리글이 비거나 겹치면 이름을 정리한다."""
    import pandas as pd

    head, *body = rows
    seen, cols = Counter(), []
    for j, c in enumerate(head, 1):
        c = c or f"열{j}"
        seen[c] += 1
        cols.append(c if seen[c] == 1 else f"{c}_{seen[c]}")
    return pd.DataFrame(body, columns=cols)


def tables_to_xlsx(tables: list[tuple[int, list[list[str]]]]) -> bytes:
    import pandas as pd

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for i, (page, rows) in enumerate(tables, 1):
            table_to_dataframe(rows).to_excel(xw, sheet_name=f"표{i}_{page}쪽"[:31], index=False)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 전체 흐름
# ---------------------------------------------------------------------------


def _page_picture(page, resolution: int = 110) -> bytes | None:
    """글자 없는 쪽을 JPEG 그림으로. 거의 한 가지 색뿐인 빈 쪽은 넣지 않는다."""
    try:
        from PIL import ImageStat

        img = page.to_image(resolution=resolution).original.convert("RGB")
        if max(ImageStat.Stat(img).stddev) < 4:
            return None
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80, optimize=True)
        return buf.getvalue()
    except Exception:
        return None


def baseline_text(pdf_bytes: bytes) -> str:
    """비교용: 흔히 쓰는 기본 추출(pypdf)을 그대로 돌린 결과."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n\n".join((p.extract_text() or "") for p in reader.pages)


def extract(pdf_bytes: bytes, opts: Options | None = None, title: str = "PDFlow") -> Result:
    opts = opts or Options()
    stats: Counter = Counter()
    warnings: list[str] = []

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        # 문서 전체가 굵은 글꼴이면 굵게 표시가 의미 없으므로 끈다
        fonts = Counter(_is_bold(c) for p in pdf.pages for c in p.chars if c["text"].strip())
        mark_bold = opts.keep_style and 0 < fonts[True] < 0.5 * max(sum(fonts.values()), 1)

        pages, heights, widths = [], [], []
        for no, page in enumerate(pdf.pages, 1):
            pages.append(_page_items(page, no, opts, stats, mark_bold))
            heights.append(page.height)
            widths.append(page.width)
            if not any(it.kind == "line" for it in pages[-1]):
                stats["글자 없는 쪽"] += 1
                png = _page_picture(page) if opts.keep_images else None
                if png:
                    pages[-1].append(Item("image", no, 0, page.width, 0, page.height, rows=png))
                    stats["그림으로 넣은 쪽"] += 1
        stats["쪽 수"] = len(pdf.pages)

    if stats["글자 없는 쪽"]:
        msg = f"{stats['글자 없는 쪽']}개 쪽은 글자 없이 그림으로만 되어 있어서 글자를 뽑을 수 없어요"
        if stats["그림으로 넣은 쪽"]:
            msg += f". 그중 {stats['그림으로 넣은 쪽']}개 쪽은 HTML·워드 결과에 그림으로 넣었어요"
        warnings.append(msg + ". (그림 속 글자까지 읽으려면 OCR이 필요해요)")

    if opts.remove_header_footer:
        stats["지운 머리글·쪽번호"] = _remove_header_footer(pages, heights, widths)

    ordered = []
    for items, w in zip(pages, widths):
        o, two = _order_page(items, w, opts.detect_columns)
        if opts.extract_tables and not two:
            o = _group_kv(o, w, stats)
        ordered.append(o)
        stats["2단 편집 쪽"] += int(two)

    spacing = Counter()
    if opts.fix_spacing:
        for page in ordered:
            for it in page:
                if it.kind == "line":
                    it.text = fix_spacing(it.text, spacing)
                elif it.kind in ("table", "kv"):
                    it.rows = [[fix_spacing(c, spacing) for c in r] for r in it.rows]
    stats["띄어쓰기 보정"] = sum(spacing.values())

    blocks = _build_blocks(ordered, widths, opts, stats)
    tables = [(b.page, b.rows) for b in blocks if b.kind == "table"]
    tables += [(b.page, [["항목", "내용"], *b.rows]) for b in blocks if b.kind == "kv"]

    return Result(
        markdown=render_markdown(blocks),
        plain_text=render_plain(blocks),
        html=render_html(blocks, title),
        blocks=blocks,
        tables=tables,
        stats=dict(stats) | {"띄어쓰기 보정 내역": dict(+spacing)},
        warnings=warnings,
    )


def main():
    ap = argparse.ArgumentParser(description="PDFlow — 양식이 살아있는 PDF 텍스트 추출기")
    ap.add_argument("pdf", help="입력 PDF 파일")
    ap.add_argument("-o", "--out", help="결과를 저장할 폴더 (기본: PDF와 같은 폴더)")
    ap.add_argument("--pages", action="store_true", help="결과에 쪽 구분 넣기")
    args = ap.parse_args()

    src = Path(args.pdf)
    out_dir = Path(args.out) if args.out else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    res = extract(src.read_bytes(), Options(page_markers=args.pages), title=src.stem)
    (out_dir / f"{src.stem}.md").write_text(res.markdown, encoding="utf-8")
    (out_dir / f"{src.stem}.txt").write_text(res.plain_text, encoding="utf-8")
    (out_dir / f"{src.stem}.html").write_text(res.html, encoding="utf-8")
    (out_dir / f"{src.stem}_편집기.html").write_text(res.editor(src.stem), encoding="utf-8")
    try:
        (out_dir / f"{src.stem}.docx").write_bytes(res.docx(src.stem))
    except ImportError:
        print("※ 워드 파일은 python-docx 가 있어야 만들 수 있어요: pip install python-docx")
    if res.tables:
        (out_dir / f"{src.stem}_표.xlsx").write_bytes(tables_to_xlsx(res.tables))

    for w in res.warnings:
        print("⚠", w)
    for k, v in res.stats.items():
        print(f"{k}: {v}")
    print(f"저장 위치: {out_dir.resolve()}")


if __name__ == "__main__":
    main()
