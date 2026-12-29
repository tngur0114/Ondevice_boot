"""법령 검색 모듈 (5-3차시). 검색 방법마다 함수 하나이고, 입출력이 모두 같다: 질문 → Document 리스트.

    lookup_search    조문 번호 직접 조회 (payload 필터, 임베딩을 쓰지 않는다)
    dense_search     의미 검색
    hybrid_search    의미 검색 + 키워드 검색(BM25)
    expanded_search  하이브리드로 찾은 법 조문에, 그 조문이 위임한 시행령 조문을 덧붙인다

사용 예:
    from rag_modules.law_retrievers import hybrid_search, lookup_search, prepare_law_search

    prepare_law_search()                       # 컬렉션, 질의 변환 도메인, 법률 용어 사전 준비
    docs = lookup_search("법 제31조는 무엇을 규정하나요?")
"""

import re

from qdrant_client import models

from common.config import COLLECTION_LAW5, LAW_DOMAIN_NAME, LAW_DOMAIN_TERMS, LAW_PERSPECTIVES
from common.tools import ensure_collection, get_chunk_id, get_chunk_ids, get_client, point_to_document
from rag_modules.law_parsing import add_law_user_words
from rag_modules.pipeline import RAGConfig, build_retriever, get_resources, set_domain


# ------------------------------------------------------------
# 5-3차시 1절: 검색 준비
# ------------------------------------------------------------
def prepare_law_search():
    """법령 검색에 필요한 것을 한 번에 준비한다: 컬렉션 확인, 질의 변환 도메인, 법률 용어 사전.
    사용: 파트5(5-4, 5-5, 5-6, 5-7), tests/test_law_modules.py, api/main.py
    """
    ensure_collection(get_client(), COLLECTION_LAW5, made_in="5-2차시")
    set_domain(LAW_DOMAIN_NAME, LAW_DOMAIN_TERMS, LAW_PERSPECTIVES)
    add_law_user_words()   # BM25 색인을 만들기 전에 등록해야 한다


# ------------------------------------------------------------
# 5-3차시 2절: 조문 번호 직접 조회
# ------------------------------------------------------------
# '법 제31조', '제22조의2 제2항 제1호'처럼 조·항·호를 함께 찾는다.
# 숫자 뒤의 단위를 보고 조문 번호가 아닌 것을 거른다.
NOT_MONEY = r"(?!\d+\s*조\s*(?:원|이상|이하|미만|초과|[\d,]+\s*[십백천만억]))"           # '1조원', '1조 5천억'
NOT_QUANTITY = r"(?![\d,]*(?:[백천억원명년항호]|개월|가지|조\s*원|만\s*[원명]|일\s*이내))"   # '제42조의 3년'은 제42조의3이 아니다
ARTICLE_REF = re.compile(
    rf"(시행령|법)?\s*(?:제\s*|{NOT_MONEY})(\d+)\s*조(?:\s*의\s*(\d+){NOT_QUANTITY})?"
    r"(?:\s*제?\s*(\d+)\s*항)?"
    r"(?:\s*제?\s*(\d+)\s*호(?:\s*의\s*(\d+))?)?"
)
# '제1항과 제3항'처럼 항·호가 더 이어지는지 본다.
MORE_SUBREF = re.compile(r"\s*(?:,|및|또는|부터|과|와|ㆍ|·|~)\s*제?\s*\d+\s*(?:항|호)")
PARAGRAPH_MARKERS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳㉑㉒㉓㉔㉕㉖㉗㉘㉙㉚㉛㉜㉝㉞㉟㊱㊲㊳㊴㊵㊶㊷㊸㊹㊺㊻㊼㊽㊾㊿"
ITEM_HEAD = re.compile(r"^(\d+)(?:\s*의\s*(\d+))?\.")


def parse_article_refs(question):
    """질문의 법·조 번호와 선택적인 항·호 번호를 추출한다."""
    refs = []
    law = "법"
    for match in ARTICLE_REF.finditer(question):
        prefix, number, branch, hang, ho, ho_branch = match.groups()
        if prefix:
            law = prefix   # 같은 문장에 연이어 나오는 조문에는 직전 법령 구분을 적용한다
        if MORE_SUBREF.match(question, match.end()):
            hang = ho = None   # 항·호를 둘 이상 물으면 조 전체를 조회한다
        article_no = f"제{number}조" + (f"의{branch}" if branch else "")
        ref = {"law": law, "article_no": article_no}
        if hang:
            ref["paragraph_no"] = int(hang)
        if ho:
            ref["item_no"] = ho + (f"의{ho_branch}" if ho_branch else "")
        if ref not in refs:
            refs.append(ref)
    return refs


def fetch_law_docs(conditions, limit=20):
    """metadata 조건에 맞는 모든 청크를 페이지 단위로 읽어 chunk_id 순서로 돌려준다."""
    must = []
    for key, value in conditions.items():
        must.append(models.FieldCondition(key=f"metadata.{key}", match=models.MatchValue(value=value)))
    docs = []
    offset = None
    while True:
        points, offset = get_resources()["client"].scroll(
            collection_name=COLLECTION_LAW5,
            scroll_filter=models.Filter(must=must),
            limit=limit,    # 한 페이지의 크기이며 전체 조회 개수 제한이 아니다
            offset=offset,
        )
        docs.extend(point_to_document(point) for point in points)
        if offset is None:
            break
    docs.sort(key=get_chunk_id)
    return docs


def chunk_matches_subref(doc, paragraph_no=None, item_no=None):
    """청크 안에 요청한 항·호가 실제로 들어 있는지 확인한다."""
    marker = None
    if paragraph_no is not None:
        if not 1 <= paragraph_no <= len(PARAGRAPH_MARKERS):
            return False
        marker = PARAGRAPH_MARKERS[paragraph_no - 1]
        if marker not in doc.metadata.get("paragraphs", []):
            return False
    if item_no is None:
        return True

    current_marker = None
    for line in doc.page_content.splitlines():
        line = line.strip()
        if line and line[0] in PARAGRAPH_MARKERS:
            current_marker = line[0]
        match = ITEM_HEAD.match(line)     # 본문에 언급된 호 번호가 아니라 줄 시작의 실제 호 번호
        if match:
            number, branch = match.groups()
            number += f"의{branch}" if branch else ""
            if number == item_no and (marker is None or current_marker == marker):
                return True
    return False


def lookup_search(question, k=5):
    """명시적인 조·항·호에 맞는 청크를 생략하지 않고 조회한다."""
    docs = {}
    for ref in parse_article_refs(question):
        conditions = {key: ref[key] for key in ("law", "article_no")}
        for doc in fetch_law_docs(conditions):
            if chunk_matches_subref(doc, ref.get("paragraph_no"), ref.get("item_no")):
                docs[get_chunk_id(doc)] = doc
    # k는 다른 검색 모듈과의 호출 형식을 맞추기 위한 인자다. 정확 조회에는 Top-K를 적용하지 않는다.
    return list(docs.values())


# ------------------------------------------------------------
# 5-3차시 3절: 의미 검색과 하이브리드 검색
# ------------------------------------------------------------
def search_law(question, k=5, retrieval="hybrid", query_mode="none"):
    """build_retriever()로 법령 검색기를 조립해 실행한다.

    retrieval: "dense" | "hybrid", query_mode: "none" | "multi"
    사용: 파트5(5-4, 5-5)
    """
    config = RAGConfig(collection=COLLECTION_LAW5, retrieval=retrieval, query_mode=query_mode, k=k)
    retriever = build_retriever(config, get_resources())
    return retriever.invoke(question)[:k]


def dense_search(question, k=5):
    """의미 검색만 쓴다.
    사용: 지금은 호출하는 곳이 없다(노트북 정의와 맞춰 둔 함수)
    """
    return search_law(question, k, retrieval="dense")


def hybrid_search(question, k=5):
    """의미 검색과 BM25를 EnsembleRetriever로 합친다.
    사용: 모듈 안에서만(expanded_search)
    """
    return search_law(question, k, retrieval="hybrid")


# ------------------------------------------------------------
# 5-3차시 4절: 위임 시행령 확장
# ------------------------------------------------------------
def expand_decree(docs, max_added=4):
    """법 조문이 위임 후보이면 그 조문을 참조하는 시행령 청크를 최대 max_added개 덧붙인다.
    사용: 파트5(5-4), tests/test_law_modules.py
    """
    expanded = list(docs)
    seen = set(get_chunk_ids(docs))
    for doc in docs:
        meta = doc.metadata
        if meta["law"] != "법" or not meta["delegates"]:
            continue   # 법 조문 중 키워드 기반 위임 후보만 확장한다
        # 핵심: 5-2차시에 저장한 refs(시행령이 가리키는 법 조문)를 거꾸로 이용한다
        for linked in fetch_law_docs({"law": "시행령", "refs": meta["article_no"]}):
            if len(expanded) - len(docs) >= max_added:
                return expanded
            if get_chunk_id(linked) not in seen:
                expanded.append(linked)
                seen.add(get_chunk_id(linked))
    return expanded


def expanded_search(question, k=5):
    """하이브리드로 찾은 뒤 관련 시행령 청크를 덧붙인다. 결과는 k개보다 많을 수 있다.
    사용: 지금은 호출하는 곳이 없다(노트북 정의와 맞춰 둔 함수)
    """
    return expand_decree(hybrid_search(question, k))
