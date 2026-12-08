"""
줄바꿈 띄어쓰기 정확도 평가 — python tests/eval_linebreak.py

같은 글을 두 가지 방식으로 줄을 바꿔 PDF로 만든 뒤, PDFlow가 줄을 이을 때
띄어쓰기를 맞게 넣었는지(줄바꿈 지점 기준) 세어 본다.
  - 글자 단위 줄바꿈 : 한글 문서 편집기 기본값. 단어 중간에서도 줄이 바뀜 ('도서' / '관에')
  - 단어 단위 줄바꿈 : 워드·웹 문서. 항상 띄어쓰기 자리에서 줄이 바뀜
비교 대상: 줄을 무조건 띄어 붙이는 방식(일반적인 추출기)과 무조건 붙이는 방식
"""

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import pdflow as gg  # noqa: E402
from make_samples import _draw, pdfmetrics  # noqa: E402

# 규칙을 다듬을 때 본 글 (TUNE) 과 한 번도 보지 않은 글 (HELDOUT) 을 나눠서 평가한다
TUNE = [
    "목포는 바다와 섬이 많은 항구 도시로, 해마다 많은 관광객이 찾아와 유달산과 근대 역사 거리를 둘러본다. "
    "최근에는 해상 케이블카가 생기면서 고하도까지 바다 위를 건너가는 경험을 할 수 있게 되었고, 밤에는 춤추는 바다 분수를 "
    "보려는 사람들로 평화광장이 붐빈다. 지역 상인들은 관광객이 늘어난 덕분에 매출이 올랐다고 말하지만, 주차 공간이 부족하고 "
    "교통이 혼잡해졌다는 불만도 함께 늘어나고 있다.",
    "인공지능을 활용한 실습 수업에서 학생들은 직접 문제를 찾고, 그 문제를 해결하는 프로그램을 설계한 뒤 단계별로 구현하였다. "
    "처음에는 원하는 결과가 나오지 않아 여러 번 요청을 고쳐야 했지만, 오류 메시지를 읽고 원인을 좁혀 가는 과정에서 "
    "프로그램이 어떻게 동작하는지 더 깊이 이해할 수 있었다. 특히 결과를 검증하기 위해 시험용 자료를 따로 만들어 비교한 경험은 "
    "다른 과목의 과제를 할 때에도 도움이 되었다고 답한 학생이 많았다.",
    "도서관은 시험 기간마다 좌석이 부족해 학생들이 이른 아침부터 줄을 서는 일이 반복되고 있다. 학교는 좌석 예약 시스템을 "
    "도입했지만 예약만 해 두고 실제로 오지 않는 경우가 많아 오히려 빈자리가 늘어났다는 지적이 나왔다. 이에 따라 다음 학기부터는 "
    "예약 후 삼십 분 안에 입실하지 않으면 자동으로 예약이 취소되는 방식으로 바꿀 계획이며, 학생회는 이 변경이 공정한 이용에 "
    "도움이 될 것으로 기대하고 있다.",
]

HELDOUT = [
    "겨울철 난방비가 크게 오르면서 자취하는 대학생들의 부담도 함께 커지고 있다. 일부 학생들은 전기장판 하나로 겨울을 버티거나 "
    "낮 시간에는 학교 열람실이나 카페에 머물며 집에 있는 시간을 줄이는 방법을 택하고 있다. 지방자치단체는 청년 가구를 위한 "
    "에너지 바우처 지원을 확대하겠다고 밝혔지만, 신청 절차가 복잡하고 홍보가 부족해 실제로 혜택을 받은 학생은 많지 않은 것으로 "
    "조사되었다.",
    "동아리 박람회가 열린 첫날, 신입생들은 운동장에 늘어선 부스를 돌며 관심 있는 활동을 찾아다녔다. 밴드 동아리는 즉석 공연으로 "
    "발길을 끌었고, 코딩 동아리는 직접 만든 게임을 체험해 보게 하며 가입 신청서를 받았다. 행사를 준비한 총동아리연합회는 "
    "올해 참가 동아리가 작년보다 늘었다며, 내년에는 온라인으로도 동아리를 소개할 수 있는 공간을 마련하겠다고 말했다.",
]
TEXTS = list(TUNE)


def wrap(text, width, by_word):
    font, size = "KR", 9.5
    lines, cur = [], ""
    for word in text.split(" ") if by_word else text:
        piece = (cur + " " + word if cur else word) if by_word else cur + word
        if pdfmetrics.stringWidth(piece, font, size) > width:
            lines.append(cur)
            cur = word.lstrip() if not by_word else word
        else:
            cur = piece
    return [l.strip() for l in lines + [cur]]


def make_pdf(path, by_word):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    W, H = A4
    x, width = 25 * mm, 75 * mm  # 좁은 단으로 만들어 줄바꿈 지점을 많이 만든다
    c = canvas.Canvas(str(path), pagesize=A4)
    y = H - 20 * mm
    truth = []  # 줄바꿈 지점마다 정답: True = 띄어쓰기 있음
    for text in TEXTS:
        lines = wrap(text, width, by_word)
        for j, line in enumerate(lines):
            _draw(c, line, x, y, "KR", 9.5, None if j == len(lines) - 1 else width)
            y -= 15
        # 원문에서 줄바꿈 지점에 공백이 있었는지 계산
        pos = 0
        for line in lines[:-1]:
            pos = text.index(line, pos) + len(line)
            truth.append(text[pos] == " ")
        y -= 10
    c.save()
    return truth


def score(result_paras, texts):
    """복원 문단과 원문을 비교해 줄바꿈 지점 띄어쓰기가 틀린 개수를 센다."""
    wrong = 0
    for got, want in zip(result_paras, texts):
        g, w = got.replace(" ", ""), want.replace(" ", "")
        assert g == w, "글자 자체가 다름"
        # 공백 위치 집합 비교 (공백을 뺀 글자 기준 위치)
        def spaces(t):
            out, k = set(), 0
            for ch in t:
                if ch == " ":
                    out.add(k)
                else:
                    k += 1
            return out
        wrong += len(spaces(got) ^ spaces(want))
    return wrong


if __name__ == "__main__":
    for label, texts in (("규칙을 다듬을 때 본 글", TUNE), ("처음 보는 글", HELDOUT)):
        TEXTS[:] = texts
        print(f"===== {label} =====")
        for by_word, name in ((False, "글자 단위 줄바꿈(한글 편집기)"), (True, "단어 단위 줄바꿈(워드·웹)")):
            with tempfile.TemporaryDirectory() as d:
                pdf = Path(d) / "eval.pdf"
                truth = make_pdf(pdf, by_word)
                res = gg.extract(pdf.read_bytes())
            paras = [b.text for b in res.blocks if b.kind == "paragraph"]
            wrong = score(paras, TEXTS)
            n = len(truth)
            always_space = sum(not t for t in truth)
            always_join = sum(t for t in truth)
            print(f"[{name}] 줄바꿈 {n}곳")
            print(f"  무조건 띄우기 : {n - always_space}/{n} 정답 ({(n - always_space) / n:.0%})")
            print(f"  무조건 붙이기 : {n - always_join}/{n} 정답 ({(n - always_join) / n:.0%})")
            print(f"  PDFlow        : {n - wrong}/{n} 정답 ({(n - wrong) / n:.0%})")
