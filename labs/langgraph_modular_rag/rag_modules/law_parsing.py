"""법령 XML 파싱과 조문 단위 청킹. 5-2차시 노트북에서 만든 코드다.

법제처 국가법령정보 OpenAPI(lawService.do, target=eflaw, type=XML)가 돌려주는 법령 본문의 구조
    <법령> → <기본정보>(법령명, 법종구분, 공포일자, 시행일자 …)
           → <조문> → <조문단위>(조문번호, 조문가지번호, 조문여부, 조문제목, 조문시행일자, 조문내용)
                         → <항>(항번호, 항내용) → <호>(호번호, 호내용) → <목>(목번호, 목내용)
           → <부칙> → <부칙단위>(부칙공포일자, 부칙공포번호, 부칙내용)
    조문여부가 '전문'인 조문단위는 조문이 아니라 장·절 제목이다.

청킹 원칙
    1. 조(條)를 기본 단위로 자른다. 계층은 XML 태그가 알려 주므로 추측하지 않는다.
    2. 긴 조는 항(①②…) 단위로 묶어 나눈다. 항이 없는 조는 호 단위로 나눈다. 목은 자기 호 안에 둔다.
       정의 조문(제2조)은 용어 하나가 하나의 뜻이므로 호마다 나눈다.
    3. 조각마다 '[법 제31조(제목)]' 머리표를 붙이고, 조문 번호·법령 구분·조문 시행일·항 번호·
       시행령이 가리키는 법 조문(refs)·개정 표기를 metadata에 남긴다.
"""

import re
import xml.etree.ElementTree as ET

from langchain_core.documents import Document

from rag_modules.sparse import kiwi

# 사용: 모듈 안에서만(make_article_chunks, split_law_articles)
ARTICLE_CHUNK_SIZE = 800      # 이보다 긴 조는 항(또는 호) 단위로 나눈다
# 사용: 모듈 안에서만(make_article_chunks)
DEFINITION_TITLE = "정의"     # 이 제목의 조는 호마다 나눈다


# ------------------------------------------------------------
# 5-2차시 2절: 기본정보와 조문단위 읽기
# ------------------------------------------------------------
def to_iso_date(yyyymmdd):
    """'20260721' → '2026-07-21'
    사용: 모듈 안에서만(read_law_xml, make_article_chunks, make_addenda_chunks)
    """
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


def read_law_xml(path):
    """법령 XML을 읽어 (기본정보 dict, 루트 요소)로 돌려준다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    root = ET.parse(path).getroot()
    info = root.find("기본정보")
    meta = {
        "title": info.findtext("법령명_한글").strip(),
        "kind": info.findtext("법종구분").strip(),            # 법률 / 대통령령
        "version_effective_date": to_iso_date(info.findtext("시행일자").strip()),
        "promulgation_date": to_iso_date(info.findtext("공포일자").strip()),
        "promulgation_no": info.findtext("공포번호").strip(),
    }
    return meta, root


def law_short_name(meta):
    """법령 구분을 짧은 이름으로 바꾼다. 법률 → '법', 대통령령 → '시행령'
    사용: 모듈 안에서만(make_article_chunks, make_addenda_chunks)
    """
    if meta["kind"] == "법률":
        return "법"
    return "시행령"


def article_number(unit):
    """조문번호와 조문가지번호를 '제22조의2' 모양으로 합친다.
    사용: 모듈 안에서만(make_article_chunks)
    """
    number = f"제{unit.findtext('조문번호').strip()}조"
    branch = unit.findtext("조문가지번호")
    if branch and branch.strip():
        number += f"의{branch.strip()}"
    return number


# ------------------------------------------------------------
# 5-2차시 3절: 개정 표기와 참조 조문
# ------------------------------------------------------------
# 사용: 모듈 안에서만(split_amend_notes)
AMEND_NOTE = re.compile(r"\s*<(개정|신설|전문개정|타법개정)[^>]*>")
# 사용: 모듈 안에서만(make_article_chunks)
ARTICLE_HEAD = re.compile(r"^제\d+조(의\d+)?\([^)]*\)\s*")
# 사용: 모듈 안에서만(find_law_refs)
LAW_REF = re.compile(r"(?<!같은 )법 (제\d+조(?:의\d+)?)")   # '같은 법 제11조'는 앞에 나온 다른 법의 조문이라 뺀다


def split_amend_notes(text):
    """본문에 섞인 '<개정 2026.1.20>' 같은 개정 표기를 떼어 (본문, 표기 목록)으로 돌려준다.
    사용: 모듈 안에서만(make_article_chunks)
    """
    notes = []
    for match in AMEND_NOTE.finditer(text):
        notes.append(match.group(0).strip())
    return AMEND_NOTE.sub("", text).strip(), notes


def find_law_refs(text):
    """시행령 문장에서 '법 제31조제1항'처럼 가리키는 법률 조문 번호를 중복 없이 뽑는다.
    사용: 모듈 안에서만(make_article_chunks, make_addenda_chunks)
    """
    refs = []
    for article_no in LAW_REF.findall(text):
        if article_no not in refs:
            refs.append(article_no)
    return refs


# ------------------------------------------------------------
# 5-2차시 4절: 조 → 항 → 호 → 목 블록 만들기
# ------------------------------------------------------------
def item_lines(item):
    """호 하나와 그 아래 목들을 줄 목록으로 만든다. 목은 두 칸 들여 쓴다.
    사용: 모듈 안에서만(article_blocks)
    """
    lines = [item.findtext("호내용").strip()]
    for sub in item.findall("목"):
        lines.append("  " + sub.findtext("목내용").strip())
    return lines


def article_blocks(unit, by_item=False):
    """조문단위를 (번호, 글) 블록 목록으로 만든다. 블록은 항 하나 또는 (항이 없으면) 호 하나다.
    사용: 모듈 안에서만(make_article_chunks)
    """
    blocks = []
    for paragraph in unit.findall("항"):
        number = paragraph.findtext("항번호")
        if number and not by_item:                     # 번호가 있는 항: 항 하나 = 블록 하나
            lines = [paragraph.findtext("항내용").strip()]
            for item in paragraph.findall("호"):
                lines.extend(item_lines(item))
            blocks.append((number.strip(), "\n".join(lines)))
            continue
        if number:                                     # 호 단위로 나눌 때도 항 본문은 블록으로 남긴다
            blocks.append((number.strip(), paragraph.findtext("항내용").strip()))
        for item in paragraph.findall("호"):           # 번호 없는 항(껍데기) 아래 호: 호 하나 = 블록 하나
            blocks.append((item.findtext("호번호").strip(), "\n".join(item_lines(item))))
    return blocks


def pack_blocks(blocks, chunk_size):
    """블록을 순서대로 chunk_size 안에서 묶는다. 블록 하나가 더 길면 그대로 한 조각이 된다.
    사용: 모듈 안에서만(make_article_chunks)
    """
    groups = []
    current = []
    length = 0
    for number, text in blocks:
        if current and length + len(text) > chunk_size:
            groups.append(current)
            current, length = [], 0
        current.append((number, text))
        length += len(text)
    if current:
        groups.append(current)
    return groups


# ------------------------------------------------------------
# 5-2차시 5절: 조문 단위 청킹
# ------------------------------------------------------------
def make_article_chunks(unit, meta, context, chunk_size=ARTICLE_CHUNK_SIZE):
    """조문단위 하나를 머리표가 붙은 청크 목록으로 만든다. 긴 조는 항(정의 조문은 호) 단위로 나눈다.
    사용: 모듈 안에서만(split_law_articles)
    """
    law = law_short_name(meta)
    article_no = article_number(unit)
    title = (unit.findtext("조문제목") or "").strip()
    label = f"[{law} {article_no}({title})]"
    lead, notes = split_amend_notes(unit.findtext("조문내용").strip())
    lead = ARTICLE_HEAD.sub("", lead)                  # '제2조(정의) 이 법에서 …' → '이 법에서 …' (머리표와 겹침)
    by_item = title == DEFINITION_TITLE
    blocks = []
    for number, text in article_blocks(unit, by_item=by_item):
        clean, block_notes = split_amend_notes(text)
        blocks.append((number, clean))
        notes.extend(block_notes)

    whole = "\n".join([lead] + [text for _, text in blocks])
    if by_item:
        groups = [[block] for block in blocks]        # 정의 조문: 호 하나 = 청크 하나
    elif len(whole) <= chunk_size:
        groups = [blocks]                             # 짧은 조: 조 전체가 청크 하나
    else:
        groups = pack_blocks(blocks, chunk_size)      # 긴 조: 항(호) 단위로 묶어 나눈다

    chunks = []
    for part, group in enumerate(groups or [[]]):
        numbers = []
        lines = [lead] if lead else []                 # 핵심: 조의 첫 문장(lead)을 조각마다 남긴다
        for number, text in group:
            numbers.append(number)
            lines.append(text)
        body = "\n".join(lines)
        metadata = {
            "law": law, "law_title": meta["title"], "article_no": article_no, "article_title": title,
            "chapter": context["chapter"], "section": context["section"], "part": part, "paragraphs": numbers,
            "refs": find_law_refs(body) if law == "시행령" else [],
            "delegates": "대통령령" in body,                       # 시행령 위임 후보인가(키워드 기준)
            "version_effective_date": meta["version_effective_date"],
            "effective_date": to_iso_date(unit.findtext("조문시행일자").strip()),
            "promulgation_date": meta["promulgation_date"], "amended": notes,
        }
        chunks.append(Document(page_content=f"{label}\n{body}", metadata=metadata))
    return chunks


def update_context(unit, context):
    """'전문' 조문단위(장·절 제목)를 만나면 현재 장·절을 바꾼다.
    사용: 모듈 안에서만(split_law_articles)
    """
    heading = unit.findtext("조문내용").strip()
    if re.match(r"제\d+장", heading):
        context["chapter"] = heading
        context["section"] = ""
    elif re.match(r"제\d+절", heading):
        context["section"] = heading


def make_addenda_chunks(root, meta):
    """부칙단위마다 청크 하나를 만든다. 시행일 질문(예: 언제부터 시행되나)의 근거가 된다.
    사용: 모듈 안에서만(split_law_articles)
    """
    law = law_short_name(meta)
    chunks = []
    for unit in root.find("부칙").findall("부칙단위"):
        number = unit.findtext("부칙공포번호").strip()
        date = to_iso_date(unit.findtext("부칙공포일자").strip())
        text = re.sub(r"\n\s*\n", "\n", unit.findtext("부칙내용").strip())
        metadata = {
            "law": law, "law_title": meta["title"], "article_no": "부칙", "article_title": f"제{number}호",
            "chapter": "부칙", "section": "", "part": 0, "paragraphs": [],
            "refs": find_law_refs(text) if law == "시행령" else [], "delegates": False,
            "version_effective_date": meta["version_effective_date"],
            "effective_date": None, "promulgation_date": date, "amended": [],
        }
        chunks.append(Document(page_content=f"[{law} 부칙(제{number}호, {date})]\n{text}", metadata=metadata))
    return chunks


def split_law_articles(paths, chunk_size=ARTICLE_CHUNK_SIZE):
    """법령 XML 여러 개를 조문 단위 청크로 나누고 chunk_id를 0부터 차례로 붙인다.
    사용: tests/test_law_modules.py
    """
    chunks = []
    for path in paths:
        meta, root = read_law_xml(path)
        context = {"chapter": "", "section": ""}
        file_chunks = []
        for unit in root.find("조문").findall("조문단위"):
            if unit.findtext("조문여부") == "전문":       # 장·절 제목은 metadata로만 쓴다
                update_context(unit, context)
                continue
            file_chunks.extend(make_article_chunks(unit, meta, context, chunk_size))
        file_chunks.extend(make_addenda_chunks(root, meta))
        for chunk in file_chunks:
            chunk.metadata["source"] = path.name
            chunk.metadata["chunk_id"] = len(chunks)     # 검색 결과 추적용 번호
            chunks.append(chunk)
    return chunks


# ------------------------------------------------------------
# 5-2차시 6절: BM25 사용자 사전
# ------------------------------------------------------------
# 사용: 모듈 안에서만(add_law_user_words)
LAW_USER_WORDS = ["고영향", "생성형", "인공지능사업자", "국내대리인", "영향평가", "학습용데이터", "시행령"]


def add_law_user_words():
    """형태소 분석기에 법률 용어를 더한다. BM25 검색기를 만들기 전에(검색 전에) 한 번 부른다.
    사용: 파트5(5-3)
    """
    for word in LAW_USER_WORDS:
        kiwi.add_user_word(word, "NNP")
