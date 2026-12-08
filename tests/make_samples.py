"""
검증용 샘플 PDF 만들기 — 일부러 '추출하면 깨지는' 요소를 넣은 문서 3종.

  sample_2단논문.pdf : 2단 편집, 반복 머리글, 쪽번호, 여러 줄 문단, 글자마다 띄운 제목
  sample_보고서.pdf  : 쪽을 넘어가는 긴 문단, 번호 목록, 선이 있는 표, 숫자와 단위 사이 공백
  sample_안내문.pdf  : 양쪽 정렬, 가짜 굵게, 번갈아 나오는 쪽번호, 문단 속 강조 줄

실행: python tests/make_samples.py   (tests/ 폴더에 PDF 생성)
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, FrameBreak, NextPageTemplate, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

OUT = Path(__file__).parent
# reportlab은 TrueType 글꼴만 넣을 수 있어서, 한글이 들어 있는 TrueType 글꼴을 사용
FONT_CANDIDATES = [
    "C:/Windows/Fonts/malgun.ttf",  # 윈도우 맑은 고딕
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",  # 맥
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]
KR_FONT = next((f for f in FONT_CANDIDATES if Path(f).exists()), None)
if KR_FONT is None:
    raise SystemExit("한글 TrueType 글꼴을 찾지 못했어요. FONT_CANDIDATES에 글꼴 경로를 추가해 주세요.")
pdfmetrics.registerFont(TTFont("KR", KR_FONT))
pdfmetrics.registerFont(TTFont("KR-Bold", KR_FONT))

body = ParagraphStyle("body", fontName="KR", fontSize=9.5, leading=15, alignment=4)
h1 = ParagraphStyle("h1", fontName="KR-Bold", fontSize=18, leading=24, spaceAfter=6)
h2 = ParagraphStyle("h2", fontName="KR-Bold", fontSize=12, leading=18, spaceBefore=8, spaceAfter=4)
small = ParagraphStyle("small", fontName="KR", fontSize=9, leading=13)

LOREM = (
    "PDF 문서는 화면에 보이는 모양을 그대로 유지하도록 만들어진 형식이기 때문에, 글자 하나하나가 "
    "어느 위치에 놓이는지만 기록하고 문장이나 문단이 어디서 시작하고 끝나는지는 따로 저장하지 않는다. "
    "그래서 텍스트를 추출하면 줄마다 문장이 끊기고, 머리글과 쪽번호가 본문 사이에 끼어들며, "
    "2단으로 편집된 문서에서는 왼쪽 단과 오른쪽 단의 문장이 한 줄씩 번갈아 섞이는 일이 자주 생긴다. "
)


def header_footer(title):
    def draw(c, doc):
        c.saveState()
        c.setFont("KR", 8)
        c.drawString(20 * mm, A4[1] - 12 * mm, title)
        c.drawCentredString(A4[0] / 2, 10 * mm, f"- {doc.page} -")
        c.restoreState()

    return draw


def two_column_paper():
    doc = BaseDocTemplate(str(OUT / "sample_2단논문.pdf"), pagesize=A4)
    W, H = A4
    m, gap = 20 * mm, 8 * mm
    colw = (W - 2 * m - gap) / 2
    top_h = 50 * mm
    first = [
        Frame(m, H - m - top_h, W - 2 * m, top_h, id="title"),
        Frame(m, m, colw, H - 2 * m - top_h, id="L"),
        Frame(m + colw + gap, m, colw, H - 2 * m - top_h, id="R"),
    ]
    later = [Frame(m, m, colw, H - 2 * m, id="L2"), Frame(m + colw + gap, m, colw, H - 2 * m, id="R2")]
    hf = header_footer("한국인공지능교육학회 논문지 | 제12권 제4호")
    doc.addPageTemplates([PageTemplate("first", first, onPage=hf), PageTemplate("later", later, onPage=hf)])

    s = [
        Paragraph("PDF 텍스트 추출 시 발생하는 양식 손실 분석", h1),
        Paragraph("홍길동 · 국립목포대학교", small),
        Paragraph("요 약 : 본 연구는 2026 년 2 학기에 수집한 강의자료 30 개를 대상으로 하였다.", small),
        NextPageTemplate("later"),
        FrameBreak(),
        Paragraph("1. 서론", h2),
        Paragraph(LOREM * 2, body),
        Paragraph("2. 관련 연구", h2),
        Paragraph(LOREM * 3, body),
        Paragraph("3. 실험 방법", h2),
        Paragraph(LOREM * 4, body),
        Paragraph("4. 결론", h2),
        Paragraph(LOREM * 2 + "향후에는 스캔 문서를 위한 OCR 기능을 추가할 예정이다.", body),
    ]
    doc.build(s)


def report():
    doc = BaseDocTemplate(str(OUT / "sample_보고서.pdf"), pagesize=A4)
    W, H = A4
    frame = Frame(25 * mm, 25 * mm, W - 50 * mm, H - 50 * mm)
    doc.addPageTemplates([PageTemplate("p", [frame], onPage=header_footer("2026 학과 행사 결과 보고서"))])
    s = [
        Paragraph("학과 행사 결과 보고서", h1),
        Paragraph("1. 개요", h2),
        Paragraph("행사는 2026 년 11 월 20 일에 진행되었으며 총 45 명이 참여하였다. " + LOREM * 4, body),
        Paragraph("2. 진행 순서", h2),
        Paragraph("1) 개회 및 인사 (10 분)", body),
        Paragraph("2) 프로젝트 발표 — 팀별 발표와 질의응답 ( 팀당 15 분 )", body),
        Paragraph("3) 시상 및 폐회", body),
        Paragraph("3. 예산 집행 내역", h2),
    ]
    t = Table(
        [["항목", "예산", "집행액", "비고"],
         ["다과", "300,000원", "285,000원", "45인분"],
         ["상품", "500,000원", "500,000원", "3개 팀"],
         ["인쇄", "100,000원", "62,000원", "포스터\n현수막"]],
        colWidths=[35 * mm, 35 * mm, 35 * mm, 45 * mm],
    )
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "KR", 9), ("FONT", (0, 0), (-1, 0), "KR-Bold", 9),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke)]))
    s += [t, Paragraph("4. 평가", h2), Paragraph(LOREM * 8, body)]
    doc.build(s)




# ---------------------------------------------------------------------------
# 추출하면 깨지기 쉬운 현상을 재현하는 샘플 (내용은 테스트용으로 새로 지은 안내문)
#   - 양쪽 정렬: 글자 사이 간격을 늘려 줄 너비를 맞춤 -> '도서 관', '캠 프' 처럼 단어 안에 공백이 생김
#   - 가짜 굵게: 같은 글자를 살짝 비껴 두 번 찍음 -> '겨겨울울 독독서서'
#   - 책 스타일 바닥글: 짝수 쪽 '10 도서관 소식', 홀수 쪽 '겨울 독서 캠프 11' 처럼 번갈아 나옴
#   - 문단 중간의 강조 줄(크고 굵은 글씨) -> 제목으로 잘못 잡힘
# ---------------------------------------------------------------------------

NOTICE_TITLE = "겨울 독서 캠프 안내"
# 선 없는 '항목 ...... 내용' 정보표
NOTICE_INFO = [("모집 인원", "선착순 서른 명"), ("장소", "중앙도서관 세미나실"), ("운영 시간", "오후 2시부터 5시")]
NOTICE = [
    ("body", "올해 겨울 방학에도 중앙도서관에서 독서 캠프를 엽니다. 독서 캠프는 한 권의 책을 함께 읽고 이야기를 나누는 프로그램으로, "
             "지난해 참가한 학생들은 독서 캠프 덕분에 책 읽는 습관이 생겼다고 답했습니다. 관심 있는 학생은 누구나 신청할 수 있습니다."),
    ("h", "신청 전 확인할 내용"),
    # 둘째 줄 전체를 크고 굵은 글씨로 강조 (제목으로 잘못 잡히기 쉬운 경우)
    ("em", "캠프는 모두 네 번 진행되며 한 번이라도 빠지면 수료증을 받을 수 없으니 일정을 미리 확인해 주세요. 매회 읽을 분량이 "
           "정해져 있고 모임 전에 짧은 감상문을 써 와야 하며, 토론 시간에는 다른 사람의 의견을 끝까지 듣고 말하는 규칙을 지켜야 "
           "합니다. 읽을 책은 도서관에서 빌려 드리지만 수량이 한정되어 있습니다."),
    ("body", "신청은 이번 달 말일까지 도서관 누리집에서 받습니다. 신청한 순서대로 자리가 채워지므로 서둘러 주시고, 자리가 남으면 "
             "다음 주에 추가로 모집하겠습니다."),
]

def _draw(c, text, x, y, font, size, width=None):
    """width를 주면 한글 문서 편집기처럼 글자 사이 간격을 늘려서 줄 너비를 정확히 맞춘다."""
    t = c.beginText(x, y)
    t.setFont(font, size)
    natural = pdfmetrics.stringWidth(text, font, size)
    t.setCharSpace((width - natural) / (len(text) - 1) if width and len(text) > 1 else 0)
    t.textOut(text)
    c.drawText(t)


def _wrap(text, font, size, width):
    lines, cur = [], ""
    for ch in text:
        if pdfmetrics.stringWidth(cur + ch, font, size) > width * 0.86:
            lines.append(cur)
            cur = ch.lstrip()
        else:
            cur += ch
    return lines + [cur]


def notice():
    from reportlab.pdfgen import canvas

    W, H = A4
    x, width = 25 * mm, W - 50 * mm
    c = canvas.Canvas(str(OUT / "sample_안내문.pdf"), pagesize=A4)
    for i, page_no in enumerate((10, 11, 12)):
        y = H - 40 * mm
        if i == 0:
            for dx in (0, 0.4):  # 가짜 굵게: 0.4pt 비껴서 두 번 찍기
                _draw(c, NOTICE_TITLE, x + dx, y, "KR", 20)
            y -= 14 * mm
            for k, v in NOTICE_INFO:
                _draw(c, k, x, y, "KR", 10)
                _draw(c, v, x + width - pdfmetrics.stringWidth(v, "KR", 10), y, "KR", 10)
                y -= 7 * mm
            y -= 6 * mm
        for kind, text in NOTICE:
            if kind == "h":
                _draw(c, f"{i + 1}-{text}" if i else text, x, y, "KR-Bold", 14)
                y -= 9 * mm
                continue
            lines = _wrap(text, "KR", 9.5, width)
            for j, line in enumerate(lines):
                font, size = ("KR-Bold", 11.5) if (kind == "em" and j == 1) else ("KR", 9.5)
                _draw(c, line, x, y, font, size, None if j == len(lines) - 1 else width)
                y -= 15
            y -= 8
        if page_no % 2 == 0:
            _draw(c, f"{page_no} 도서관 소식", x, 12 * mm, "KR", 8)
        else:
            label = f"겨울 독서 캠프 {page_no}"
            _draw(c, label, W - x - pdfmetrics.stringWidth(label, "KR", 8), 12 * mm, "KR", 8)
        c.showPage()
    c.save()


if __name__ == "__main__":
    two_column_paper()
    report()
    notice()
    print("샘플 PDF 3개 생성:", OUT)
