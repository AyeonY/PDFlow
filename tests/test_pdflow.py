"""
검증 테스트 — python tests/test_pdflow.py  (pytest 로도 실행 가능)

1) 띄어쓰기 보정 규칙이 고쳐야 할 것은 고치고, 고치면 안 되는 것은 그대로 두는지
2) 샘플 PDF에서 복원한 문단이 원문 문장과 '한 글자도 다르지 않게' 일치하는지
3) 머리글·쪽번호가 결과에 섞이지 않았는지, 표가 복원됐는지
"""

import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import pdflow as gg  # noqa: E402

sys.path.insert(0, str(HERE))

L = (
    "PDF 문서는 화면에 보이는 모양을 그대로 유지하도록 만들어진 형식이기 때문에, 글자 하나하나가 "
    "어느 위치에 놓이는지만 기록하고 문장이나 문단이 어디서 시작하고 끝나는지는 따로 저장하지 않는다. "
    "그래서 텍스트를 추출하면 줄마다 문장이 끊기고, 머리글과 쪽번호가 본문 사이에 끼어들며, "
    "2단으로 편집된 문서에서는 왼쪽 단과 오른쪽 단의 문장이 한 줄씩 번갈아 섞이는 일이 자주 생긴다. "
)

SPACING_CASES = [
    ("2026 년 12 월 8 일", "2026년 12월 8일"),
    ("학생 1 인당 5 분 이내", "학생 1인당 5분 이내"),
    ("총 3 개월 동안", "총 3개월 동안"),
    ("( 팀당 15 분 )", "(팀당 15분)"),
    ("발 표 안 내", "발표안내"),
    ("진행 과정 : 계획", "진행 과정: 계획"),
    # 고치면 안 되는 경우
    ("그림 2 명확한 차이", "그림 2 명확한 차이"),
    ("버전 3 일반 사용자", "버전 3 일반 사용자"),
]


def test_spacing():
    for src, want in SPACING_CASES:
        got = gg.fix_spacing(src)
        assert got == want, f"{src!r} -> {got!r} (기대: {want!r})"


def _paragraphs(name):
    res = gg.extract((HERE / name).read_bytes())
    return res, [b.text for b in res.blocks if b.kind == "paragraph"]


def test_two_column_paper():
    res, paras = _paragraphs("sample_2단논문.pdf")
    want = [(L * 2).strip(), (L * 3).strip(), (L * 4).strip(),
            (L * 2 + "향후에는 스캔 문서를 위한 OCR 기능을 추가할 예정이다.").strip()]
    assert [gg.plain(p) for p in paras[-4:]] == want, "2단 편집 문단 순서/내용 불일치"
    assert "학회 논문지" not in res.markdown, "머리글이 남아 있음"
    assert "- 1 -" not in res.markdown, "쪽번호가 남아 있음"


def test_report():
    res, paras = _paragraphs("sample_보고서.pdf")
    assert gg.plain(paras[-1]) == (L * 8).strip(), "쪽을 넘어가는 문단이 이어지지 않음"
    assert "2026년 11월 20일" in res.markdown
    assert len(res.tables) == 1 and res.tables[0][1][3] == ["인쇄", "100,000원", "62,000원", "포스터 현수막"]


def test_notice():
    """깨지기 쉬운 현상 재현 샘플: 가짜 굵게, 양쪽 정렬, 번갈아 나오는 쪽번호, 문단 속 강조 줄."""
    from make_samples import NOTICE, NOTICE_INFO, NOTICE_TITLE

    res, paras = _paragraphs("sample_안내문.pdf")
    md = res.markdown
    assert md.startswith(f"# {NOTICE_TITLE}\n"), "겹친 글자(가짜 굵게)가 남아 있음"
    assert "도서관 소식" not in md and "캠프 11" not in md, "쪽번호 바닥글이 남아 있음"
    want = [t for k, t in NOTICE if k != "h"]
    assert [gg.plain(p) for p in paras[:3]] == want, "문단 복원(줄 잇기·띄어쓰기·강조 줄) 불일치"
    assert sum(b.kind == "heading" for b in res.blocks) == 4, "강조 줄이 제목으로 잡힘"
    kv = [b for b in res.blocks if b.kind == "kv"]
    assert kv and [tuple(r) for r in kv[0].rows] == NOTICE_INFO, "항목·내용 정보표 복원 실패"


def test_bold_rendering():
    s = f"보통 {gg.B_ON}굵은 글씨 {gg.B_OFF}{gg.B_ON}이어짐{gg.B_OFF} 끝"
    assert gg._md_inline(s) == "보통 **굵은 글씨 이어짐** 끝"
    assert gg._html_inline(s.replace("보통", "<a&b>")) == "&lt;a&amp;b&gt; <b>굵은 글씨 이어짐</b> 끝"
    mark, rest = gg._split_bullet(f"{gg.B_ON}• 항목{gg.B_OFF} 설명")
    assert mark == "•" and gg._md_inline(rest) == "**항목** 설명"


def test_unmapped_symbols():
    assert gg.UNMAPPED_RE.sub("", "\ue001 행사 개요(cid:12)") == " 행사 개요"


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    for t in (test_spacing, test_two_column_paper, test_report, test_notice, test_unmapped_symbols, test_bold_rendering):
        t()
        print("통과:", t.__name__)
