"""끝난 상담을 1~2쪽짜리 한글 PDF로 정리한다. AI를 다시 부르지 않고, 저장된 상황과 답변에서 옮겨 적기만 한다."""

import html
import io
import json
import re
from pathlib import Path

import pymupdf

import rag
import terms
from followup import clean

# ===== 1. 정해 둔 문구 =====
TITLE = "전세보증금 반환 상담 요약"
DISCLAIMER = ("이 문서는 법률 자문이 아니라 참고용 안내입니다. AI가 공개된 법령과 공식 안내를 찾아 정리한 것이라 틀린 내용이 있을 수 있습니다. "
              "신청하거나 이사하기 전에 원문을 확인하고, 법원이나 법률 전문가와 상담하세요.")
NO_FORECAST = "계약서의 보증금입니다. 실제로 돌려받을 금액을 예상한 것이 아닙니다."
FIRST_GUIDE = "먼저 안내받은 내용"
MARK = re.compile(r"\[(\d+)\]")
STAY = re.compile(r"이사(하|를 가|가)지 (마세요|않)")  # 이미 이사한 사람에게는 맞지 않는 말
MAX_PAGES = 2
TITLE_COLOR = 0x14385C
LINK_TEXT = "▶원문 열기"

MAX_QUESTION = 100  # 긴 질문은 앞부분만 넣는다
CUT = "지면이 모자라 일부 내용을 뺐습니다. 전체 내용은 상담 기록에서 볼 수 있습니다."
SEE_BELOW = re.compile(r"아래에 정리했습니다")  # 서류만 답한 것. 서류는 4번 칸에 있으므로 질문과 답에는 넣지 않는다

# 두 쪽을 넘으면 뒤의 설정으로 바꿔 다시 만든다. 글자를 먼저 줄이고, 그래도 넘치면 항목 수를 줄인다.
ALL = {"todo": 6, "asked": 12, "caution": 8, "papers": 40}
LAYOUTS = [{"size": size, **ALL} for size in (9.5, 9, 8.5, 8)] + [
    {"size": 8, "todo": 5, "asked": 8, "caution": 7, "papers": 30},
    {"size": 8, "todo": 4, "asked": 6, "caution": 6, "papers": 20},
    {"size": 8, "todo": 3, "asked": 4, "caution": 5, "papers": 12},
    {"size": 7.5, "todo": 2, "asked": 3, "caution": 4, "papers": 8},
    {"size": 7.5, "todo": 0, "asked": 1, "caution": 3, "papers": 1},
]


# ===== 2. 상담에서 옮겨 적을 것 고르기 =====
# 답변마다 출처 번호가 1번부터 다시 시작한다. 한 문서에 모으려면 번호를 새로 매겨야 한다.
class Sources:
    """PDF에 실제로 쓴 출처만 차례로 모아 새 번호를 준다."""

    def __init__(self):
        self.found = {}

    def renumber(self, line, reply):
        """문장 끝의 [1]을 이 문서의 번호로 바꾼다. 용어 풀이는 떼어 두었다가 나중에 처음 나오는 곳에만 붙인다."""
        by_number = {source["number"]: source for source in reply["sources"]}
        numbers = []
        for number in MARK.findall(line):
            source = by_number.get(int(number))
            if source:
                key = (source["document"], source["section"], source["url"])
                self.found.setdefault(key, source)
                numbers.append(list(self.found).index(key) + 1)
        marks = "".join(f"[{n}]" for n in dict.fromkeys(numbers))
        return f"{clean(line).strip()} {marks}".strip()


def describe_situation(situation):
    """사용자가 확인한 상황을 (이름, 값) 목록으로 바꾼다. 확인하지 않은 값은 넣지 않는다."""
    lines = []
    if situation.get("end_date"):
        lines.append(("계약 만기일", situation["end_date"]))
    if situation.get("deposit") is not None:
        lines.append(("보증금", f"{situation['deposit']:,}원 ({NO_FORECAST})"))
    if situation.get("rights"):
        lines.append(("등기부의 권리", shorten(situation["rights"], 300)))
    for name, (yes, no) in rag.YES_NO_TEXT.items():
        if situation.get(name) is not None:
            lines.append(("", yes if situation[name] else no))
    return lines


def find_answers(session):
    """근거를 찾아 답한 대화만 (질문, 답변 묶음)으로 돌려준다. 되물었거나 근거가 없던 것은 뺀다."""
    return [(describe_question(m), m["reply"]) for m in session["messages"] if m["reply"]["answer"]]


def shorten(text, limit=MAX_QUESTION):
    """긴 글은 앞부분만 남긴다."""
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def describe_question(message):
    """질문을 적는다. "그건 어디에 내요?"처럼 짧은 질문에는 어떻게 이해했는지도 붙인다."""
    question, understood = message["question"], message["understood_question"]
    if question is None:
        return FIRST_GUIDE
    return shorten(question) + (f" (이해한 질문: {shorten(understood)})" if understood and understood != question else "")


def collect(session, layout):
    """상담에서 PDF에 넣을 내용을 고른다. 앞에서 한 말을 옮기기만 하고 새 문장을 만들지 않는다."""
    answers, sources = find_answers(session), Sources()
    moved_out = session["situation"].get("still_living") is False
    guides = [(question, reply) for question, reply in answers if reply["answer"].get("steps")]
    last_guide = guides[-1][1] if guides else None  # 상황이 바뀌면 순서도 바뀌므로 마지막 안내만 쓴다
    content = {"situation": describe_situation(session["situation"]), "reasons": [], "steps": [], "todo": [], "caution": [], "papers": [], "asked": [], "cut": False}

    if last_guide:
        answer = last_guide["answer"]
        content["reasons"] = [sources.renumber(line, last_guide) for line in answer.get("order_reasons", [])]
        for step in answer["steps"]:
            todo = [sources.renumber(line, last_guide) for line in step.get("todo", [])]
            when = sources.renumber(step["when"], last_guide) if step.get("when") else ""
            content["steps"].append((step["title"], when, todo))
    others = [(question, reply) for question, reply in answers if not reply["answer"].get("steps")]
    told = [line for title, _, todo in content["steps"] for line in [title, *todo]]
    for _, reply in others:
        for line in reply["answer"].get("todo", []):
            if is_similar(line, told + content["todo"]):
                continue
            if len(content["todo"]) < layout["todo"]:
                content["todo"].append(sources.renumber(line, reply))
            else:
                content["cut"] = True

    # 주의: 등기 완료 전에 이사하지 말라는 말을 맨 앞에 둔다
    cautions = []
    for reply in ([last_guide] if last_guide else []) + [reply for _, reply in others]:
        parts = [reply["answer"]] + (reply["answer"].get("steps") or [])
        lines = [line for part in parts for line in part.get("caution") or []]
        cautions += [(line, reply) for line in lines if not (moved_out and STAY.search(line))]
    cautions.sort(key=lambda item: not ("이사" in item[0] and rag.SAFE.search(item[0])))
    for line, reply in cautions:
        if is_similar(line, content["caution"]):
            continue
        if len(content["caution"]) < layout["caution"]:
            content["caution"].append(sources.renumber(line, reply))
        else:
            content["cut"] = True

    left = layout["papers"]
    for title, part, reply in find_papers(last_guide, others):
        if left <= 0:
            content["cut"] = True
            break
        left -= len(part.get("documents") or []) + len(part.get("documents_if") or [])
        must = [sources.renumber(line, reply) for line in part.get("documents") or []]
        some = [sources.renumber(line, reply) for line in part.get("documents_if") or []]
        content["papers"].append((title, must, some))
    asked = [(question, reply) for question, reply in others if not SEE_BELOW.search(reply["answer"]["summary"])]
    content["cut"] = content["cut"] or len(asked) > layout["asked"]
    for question, reply in asked[-layout["asked"]:]:
        content["asked"].append((question, sources.renumber(reply["answer"]["summary"], reply)))
    content["sources"] = list(sources.found.values())
    return content


def is_similar(line, box):
    """이미 넣은 주의와 거의 같은 말이면 True. 답변마다 조금씩 다르게 쓴 같은 주의를 여러 번 넣지 않는다."""
    return any(rag.overlap(clean(line), clean(other)) >= 0.75 for other in box)


def find_papers(last_guide, others):
    """서류가 나온 곳을 (제목, 서류가 있는 칸, 답변)으로 모은다. 같은 절차의 서류는 한 번만 넣는다."""
    found, seen = [], set()
    if last_guide:
        for step in last_guide["answer"]["steps"]:
            found.append((step["title"], step, last_guide))
    found += [(question, reply["answer"], reply) for question, reply in others]
    papers = []
    for title, part, reply in found:
        names = {clean(line) for line in (part.get("documents") or []) + (part.get("documents_if") or [])}
        if names and not names <= seen:
            seen |= names
            papers.append((title, part, reply))
    return papers


# ===== 3. 글을 PDF 모양으로 바꾸기 =====
# 사용자가 쓴 글에 < 같은 기호가 있어도 모양이 깨지지 않게 모두 안전한 글자로 바꾼다.
class Page:
    """HTML 조각을 차례로 모은다. 어려운 용어는 이 문서에서 처음 나올 때만 풀이를 붙인다."""

    def __init__(self):
        self.parts, self.explained = [], set()

    def text(self, line):
        """풀이를 붙이고, 안전한 글자로 바꾸고, 근거 번호를 작게 보여준다."""
        line = html.escape(terms.explain(line, self.explained))
        return re.sub(r"((?:\[\d+\])+)$", r'<span class="mark">\1</span>', line)

    def heading(self, line):
        self.parts.append(f"<h2>{html.escape(line)}</h2>")

    def items(self, lines, kind=""):
        """점이 붙은 목록을 넣는다."""
        self.parts += [f'<p class="item {kind}">· {self.text(line)}</p>' for line in lines]

    def add(self, line, kind):
        self.parts.append(f'<p class="{kind}">{self.text(line)}</p>')


def make_html(session, content, user_id):
    """고른 내용을 정해진 순서로 늘어놓는다. 내용이 없는 칸은 제목도 넣지 않는다."""
    page = Page()
    started, ended = session["started_at"][:10], (session.get("ended_at") or session["updated_at"])[:10]
    page.parts.append(f"<h1>{TITLE}</h1>")
    period = started if ended == started else f"{started} ~ {ended}"
    page.parts.append(f'<p class="small">이용자: {html.escape(user_id)} · 상담한 날: {period}</p>')
    page.add(DISCLAIMER, "notice")

    page.heading("1. 내 상황 (직접 확인한 값)")
    if content["situation"]:
        page.parts += [f'<p class="item">· {html.escape(f"{name}: {value}" if name else value)}</p>' for name, value in content["situation"]]
    else:
        page.add("상담에서 확인한 상황이 없습니다.", "item")

    if content["steps"] or content["todo"]:
        page.heading("2. 할 일 순서" if content["steps"] else "2. 할 일")
    page.items(content["reasons"], "small")
    for number, (title, when, todo) in enumerate(content["steps"], start=1):
        page.parts.append(f'<p class="step"><span class="name">{number}. {html.escape(title)}</span></p>')
        if when:
            page.add(f"언제: {when}", "sub")
        page.items(todo, "sub")
    if content["steps"] and content["todo"]:
        page.parts.append('<p class="step"><span class="name">더 물어보고 안내받은 할 일</span></p>')
    page.items(content["todo"], "sub" if content["steps"] else "")

    if content["caution"]:
        page.heading("3. 주의")
        page.items(content["caution"])

    if content["papers"]:
        page.heading("4. 필요한 서류")
        for title, must, some in content["papers"]:
            page.parts.append(f'<p class="step"><span class="name">{html.escape(title)}</span></p>')
            page.items([f"모두 내는 서류: {line}" for line in must], "sub")
            page.items([f"해당하면 내는 서류 - {line}" for line in some], "sub")

    if content["asked"]:
        page.heading("5. 물어본 것과 답")
        for question, summary in content["asked"]:
            page.parts.append(f'<p class="step"><span class="name">질문: {html.escape(question)}</span></p>')
            page.add(summary, "sub")

    if content["cut"]:
        page.add(CUT, "small")
    if content["sources"]:
        page.heading("6. 출처")
        for number, source in enumerate(content["sources"], start=1):
            name = html.escape(f"{source['document']} | {source['section']}")
            page.parts.append(f'<p class="source">[{number}] {name} ({html.escape(source["date_type"])} {html.escape(source["date"])}) '
                              f'<span class="link">{LINK_TEXT}</span></p>')
    return "\n".join(page.parts)


# ===== 4. PDF 만들기 =====
# pymupdf에 들어 있는 한글 글꼴을 쓴다. 어느 컴퓨터에서나 똑같이 나온다. 굵은 글자가 없어서 제목은 색과 크기로 구별한다.
PAPER = pymupdf.paper_rect("a4")
BODY = PAPER + (45, 42, -45, -48)  # 글이 들어갈 자리. 아래에는 쪽 번호를 남긴다


def make_css(size):
    """글자 크기에 맞춰 모양을 정한다."""
    return f"""
* {{font-family: sans-serif; font-size: {size}pt; line-height: 1.35; color: #222;}}
h1 {{font-size: {size + 7}pt; margin: 0 0 2pt 0; color: #14385c;}}
h2 {{font-size: {size + 2.5}pt; margin: {size}pt 0 3pt 0; color: #14385c;}}
p {{margin: 0 0 2pt 0;}}
.link {{color: #1a56a0; font-size: {size - 1}pt;}}
.item {{margin-left: 6pt;}}
.sub {{margin-left: 14pt;}}
.step {{margin: 4pt 0 1pt 6pt;}}
.name {{color: #14385c; font-size: {size + 0.5}pt;}}
.small {{font-size: {size - 0.5}pt; color: #555;}}
.source {{font-size: {size - 1}pt; margin: 0 0 1pt 6pt;}}
.mark {{font-size: {size - 2}pt; color: #777;}}
.notice {{background-color: #fdf1d8; padding: 5pt; margin: 4pt 0 2pt 0;}}
"""


def draw(body, size):
    """HTML을 A4 쪽에 차례로 채워 PDF 문서로 돌려준다."""
    story = pymupdf.Story(html=body, user_css=make_css(size))
    file = io.BytesIO()
    writer = pymupdf.DocumentWriter(file)
    story.write(writer, lambda number, filled: (PAPER, BODY, None))
    writer.close()
    return pymupdf.open(stream=file.getvalue(), filetype="pdf")


def has_lonely_title(document):
    """첫 쪽의 마지막 줄이 제목이면 그 제목의 글자를 돌려준다. 제목만 남고 내용은 다음 쪽에 있는 모양이다."""
    if len(document) < 2:
        return None
    spans = [span for block in document[0].get_text("dict")["blocks"] for line in block.get("lines", []) for span in line["spans"] if span["text"].strip()]
    last_line = [span for span in spans if abs(span["origin"][1] - spans[-1]["origin"][1]) < 2]
    title = "".join(span["text"] for span in last_line).strip()
    return title if all(span["color"] == TITLE_COLOR for span in last_line) else None


def draw_neatly(body, size):
    """제목만 쪽 끝에 남으면 그 제목부터 다음 쪽으로 넘겨 다시 그린다."""
    document = draw(body, size)
    title = has_lonely_title(document)
    if title:
        lines = body.split("\n")
        for number, line in enumerate(lines):
            if "".join(html.unescape(re.sub(r"<[^>]+>", "", line)).split()).endswith("".join(title.split())) and re.match(r'<h2>|<p class="step">', line):
                lines[number] = re.sub(r"^<(\w+)", r'<\1 style="page-break-before: always"', line)
                if number and lines[number - 1].startswith("<h2>"):  # 큰 제목도 함께 넘긴다
                    lines[number], lines[number - 1] = line, lines[number - 1].replace("<h2>", '<h2 style="page-break-before: always">')
                break
        document = draw("\n".join(lines), size)
    return document


def add_links(document, sources):
    """출처마다 "원문 열기" 글자 위에 원문 주소를 붙인다. 글자는 출처와 같은 순서로 나온다."""
    places = [(page, place) for page in document for place in page.search_for(LINK_TEXT)]
    for (page, place), source in zip(places, sources):
        page.insert_link({"kind": pymupdf.LINK_URI, "from": place, "uri": source["url"]})


def add_footer(document):
    """쪽마다 아래에 참고용이라는 말과 쪽 번호를 넣는다. 한 쪽만 따로 떼어 봐도 알 수 있게 하기 위해서다."""
    font = pymupdf.Font("korea")
    for number, page in enumerate(document, start=1):
        page.wrap_contents()  # 앞의 글이 바꿔 놓은 좌표를 되돌린다. 이것이 없으면 글자가 위쪽에 뒤집혀 나온다
        text = f"법률 자문이 아닌 참고용 안내입니다.   {number} / {len(document)}"
        writer = pymupdf.TextWriter(page.rect, color=(0.4, 0.4, 0.4))
        writer.append(((page.rect.width - font.text_length(text, 8)) / 2, page.rect.height - 26), text, font=font, fontsize=8)
        writer.write_text(page)


def make_pdf(session, user_id):
    """상담 하나를 PDF로 만들어 바이트로 돌려준다. 디스크에 쓰지 않는다."""
    for layout in LAYOUTS:
        content = collect(session, layout)
        document = draw_neatly(make_html(session, content, user_id), layout["size"])
        if len(document) <= MAX_PAGES:
            break
    add_links(document, content["sources"])
    add_footer(document)
    document.set_metadata({"title": TITLE})
    document.subset_fonts()  # 쓰지 않은 글자를 빼서 파일을 작게 한다
    return document.tobytes(garbage=4, deflate=True)


# ===== 5. 예시 PDF 만들기 =====
# 가짜 이름으로 실제로 나눈 상담(results/예시상담.json)을 PDF로 만든다. 모양을 고친 뒤 눈으로 확인할 때 쓴다.
if __name__ == "__main__":
    example = json.loads(Path("results/예시상담.json").read_text(encoding="utf-8"))
    pdf = make_pdf(example["session"], example["user_id"])
    Path("results/예시_상담요약.pdf").write_bytes(pdf)
    print(f"results/예시_상담요약.pdf: {len(pymupdf.open(stream=pdf))}쪽, {len(pdf) // 1024}KB")
