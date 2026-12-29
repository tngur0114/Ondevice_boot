"""법령 Modular RAG 그래프 (5-4~5-6차시). 설정(ModularConfig)에 맞는 모듈만 끼워 그래프를 조립한다.

그래프 (모든 모듈을 켠 경우):
    START → route_question ─┬(조문 조회)─→ lookup ─┬(찾음)──────→ expand
                            │                      └(조문 없음)─→ refuse
                            ├(제재)──────→ sanction ────────────→ expand
                            ├(의무·절차)─→ rewrite → retrieve → rerank → expand
                            └(범위 밖)───→ refuse → END

    expand → grade ─┬(근거 있음)────────→ generate → END
                    ├(근거 없음, 2회까지)→ retry_query ─┬(제재 질문)→ sanction
                    │                                   └(그 밖)────→ retrieve
                    └(2회를 다 씀)──────→ refuse → END

사용 예:
    from rag_modules.law_modular import RECIPES, law_rag
    from rag_modules.law_retrievers import prepare_law_search

    prepare_law_search()
    result = law_rag("국내대리인을 지정해야 하는 매출액 기준은?", RECIPES["full"])
    print(result["answer"], result["sources"])
"""

import operator
import re
import time
from dataclasses import asdict, dataclass
from typing import Annotated, Literal, TypedDict

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from common.tools import format_docs, get_chunk_ids, get_llm
from rag_modules.evaluation import is_refusal
from rag_modules.law_retrievers import expand_decree, fetch_law_docs, lookup_search, parse_article_refs, search_law
from rag_modules.pipeline import NO_ANSWER, get_resources
from rag_modules.retrievers import make_reranker


# ------------------------------------------------------------
# 5-4차시 1절: 설정 (어떤 모듈을 끼울지)
# ------------------------------------------------------------
@dataclass
class ModularConfig:
    """모듈 조합 설정. 값 하나가 모듈 하나를 켜고 끈다.
    사용: 파트5(5-5, 5-6, 5-7, 5-8), tests/test_law_modules.py
    """
    name: str = "dense"
    query: str = "none"       # 질의 변환: "none" | "rewrite" | "multi"
    route: bool = False       # 질의 분류 → 검색 전략 분기 (5-5차시)
    retrieve: str = "dense"   # 검색: "dense" | "hybrid"
    expand: bool = False      # 위임 시행령 확장
    rerank: bool = False      # 재순위화
    grade: bool = False       # 근거 검증 → 재검색 (5-5차시)
    k: int = 5                # 검색·재순위화 뒤에 남길 문서 수


# ------------------------------------------------------------
# 5-4차시 2절: State
# ------------------------------------------------------------
class LawRAGState(TypedDict):
    """법령 RAG 그래프의 모듈이 함께 쓰는 값.
    사용: 파트5(5-5)
    """
    question: str                              # 입력: 사용자 질문
    config: ModularConfig                      # 입력: 모듈 조합 설정
    query: str                                 # 검색에 쓸 질의 (처음에는 질문과 같다)
    route: str                                 # 질문 유형: "lookup" | "duty" | "sanction" | "out_of_scope"
    docs: list[Document]                       # 검색된 조문
    grade: str                                 # 근거 검증 결과: "relevant" | "irrelevant"
    grade_reason: str                          # 검증 이유
    retries: int                               # 재검색 횟수
    answer: str                                # 출력: 최종 답변
    sources: list[str]                         # 출력: 답변이 인용한 조문
    input_tokens: int                          # 답변 생성 단계 입력 토큰
    output_tokens: int                         # 답변 생성 단계 출력 토큰
    llm_calls: Annotated[int, operator.add]    # LLM 호출 횟수 (노드가 돌려준 값을 더한다)


# ------------------------------------------------------------
# 5-4차시 3절: 순차 모듈 (노드)
# ------------------------------------------------------------
# 사용: 모듈 안에서만(retrieve_node)
CANDIDATE_K = 10   # 재순위화의 기본 후보 수


def rewrite_node(state):
    """질의 변환 모듈: 질문을 법령 용어가 들어간 검색 질의로 바꾼다.
    사용: 모듈 안에서만(MODULES)
    """
    query = get_resources()["rewrite_chain"].invoke({"question": state["question"]})
    return {"query": query, "llm_calls": 1}


def retrieve_node(state):
    """검색 모듈: 설정에 따라 의미 검색이나 하이브리드 검색을 한다.
    사용: 모듈 안에서만(MODULES)
    """
    config = state["config"]
    limit = max(CANDIDATE_K, config.k) if config.rerank else config.k   # 재순위화 후보 수가 k보다 작지 않게 한다
    if config.query == "multi":
        docs = search_law(state["query"], limit, config.retrieve, query_mode="multi")
        return {"docs": docs, "llm_calls": 1}   # 다중 질의를 만드느라 LLM을 한 번 부른다
    return {"docs": search_law(state["query"], limit, config.retrieve)}


def rerank_node(state):
    """재순위화 모듈: 후보를 '원래 질문' 기준으로 다시 줄 세우고 k개만 남긴다.
    사용: 모듈 안에서만(MODULES)
    """
    reranker = make_reranker(top_n=state["config"].k)
    docs = reranker.compress_documents(state["docs"], state["question"])
    return {"docs": list(docs)}


def expand_node(state):
    """확장 모듈: 법 조문이 위임한 시행령 조문을 덧붙인다. 재순위화 뒤에 두어야 잘려 나가지 않는다.
    사용: 모듈 안에서만(MODULES)
    """
    return {"docs": expand_decree(state["docs"])}


def generate_node(state):
    """생성 모듈(기본형): 공용 답변 체인으로 답한다. 근거는 [1]처럼 문서 번호로 표시한다.
    사용: 파트5(5-5)
    """
    context = format_docs(state["docs"], numbered=True)
    message = get_resources()["answer_chain"].invoke({"question": state["question"], "context": context})
    return {"answer": message.content, "sources": [], "llm_calls": 1}


# ------------------------------------------------------------
# 5-4차시 4절: 모듈 등록표와 모듈 고르기
# ------------------------------------------------------------
# 사용: 파트5(5-5, 5-6, 5-7)
MODULES = {
    "rewrite": rewrite_node,
    "retrieve": retrieve_node,
    "rerank": rerank_node,
    "expand": expand_node,
    "generate": generate_node,
}


def pick_modules(config):
    """설정을 읽어 순서대로 실행할 검색 모듈 이름을 고른다. 생성 모듈은 빌더가 마지막에 붙인다.
    사용: 파트5(5-5)
    """
    steps = []
    if config.query == "rewrite":
        steps.append("rewrite")
    steps.append("retrieve")   # 검색은 항상 있다. multi는 검색기 안에서 처리하므로 노드가 없다
    if config.rerank:
        steps.append("rerank")
    if config.expand:
        steps.append("expand")
    return steps


# ------------------------------------------------------------
# 5-4차시 5절: 순차형 빌더
# ------------------------------------------------------------
def add_chain(builder, steps):
    """등록표에서 모듈을 꺼내 노드로 넣고, 앞뒤 노드를 차례로 잇는다.
    사용: 파트5(5-5)
    """
    for name in steps:
        builder.add_node(name, MODULES[name])
    for i in range(len(steps) - 1):
        builder.add_edge(steps[i], steps[i + 1])


def build_linear_graph(config):
    """순차형(linear) 그래프: 고른 모듈을 한 줄로 잇는다. 분류와 근거 검증은 아직 없다.
    사용: 지금은 호출하는 곳이 없다(노트북 정의와 맞춰 둔 함수)
    """
    steps = pick_modules(config) + ["generate"]
    builder = StateGraph(LawRAGState)
    add_chain(builder, steps)
    builder.add_edge(START, steps[0])
    builder.add_edge("generate", END)
    return builder.compile()


def make_inputs(question, config):
    """그래프에 넣을 첫 State를 만든다.
    사용: 파트5(5-5, 5-6), api/main.py
    """
    return {
        "question": question, "config": config, "query": question, "route": "",
        "docs": [], "grade": "", "grade_reason": "", "retries": 0,
        "answer": "", "sources": [], "input_tokens": 0, "output_tokens": 0, "llm_calls": 0,
    }


# ------------------------------------------------------------
# 5-5차시 1절: 질의 분류
# ------------------------------------------------------------
# 사용: 모듈 안에서만(route_question_node)
class RouteDecision(BaseModel):
    """질문 분류 결과."""
    route: Literal["lookup", "duty", "sanction", "out_of_scope"] = Field(description="질문 유형")
    reason: str = Field(description="그렇게 분류한 이유 한 문장")


# 사용: 모듈 안에서만(route_question_node)
ROUTE_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "인공지능 기본법과 시행령에 대한 질문을 네 가지 중 하나로 분류한다.\n"
     "- lookup: 조문 번호를 대고 그 조문의 내용을 묻는다. 예: 법 제5조는 무슨 내용인가?\n"
     "- sanction: 벌칙, 과태료, 사실조사, 시정명령처럼 어겼을 때의 결과를 묻는다. 조문 번호가 있어도 여기에 넣는다.\n"
     "- duty: 정의, 의무, 기준, 절차, 시행일 등 그 밖에 이 법과 시행령에 있을 만한 내용을 묻는다.\n"
     "- out_of_scope: 다른 법(개인정보 보호법, 저작권법 등)이나 실제 사건·통계, 일반 상식을 묻는다. 다른 법을 물으면 조문 번호가 있어도 여기에 넣는다."),
    ("human", "{question}"),
])

_law_chains = {}   # 체인은 처음 부를 때 한 번만 만든다


def get_law_chain(name, prompt, schema=None):
    """프롬프트와 LLM을 이은 체인을 이름으로 저장해 두고 다시 쓴다. schema를 주면 구조화 출력이 된다.
    사용: 파트5(5-6)
    """
    if name not in _law_chains:
        llm = get_llm()
        if schema is not None:
            llm = llm.with_structured_output(schema)
        _law_chains[name] = prompt | llm
    return _law_chains[name]


def route_question_node(state):
    """분류 모듈: 질문 유형을 정해 State의 route에 적는다.
    사용: 모듈 안에서만(MODULES)
    """
    chain = get_law_chain("route", ROUTE_PROMPT, RouteDecision)
    decision = chain.invoke({"question": state["question"]})
    return {"route": decision.route, "llm_calls": 1}


def route_after_question(state):
    """갈림길 함수: 분류 결과를 그대로 다음 길의 이름으로 쓴다.
    사용: 모듈 안에서만(add_route_branch)
    """
    return state["route"]


# ------------------------------------------------------------
# 5-5차시 2절: 유형별 검색 전략과 응답 제한
# ------------------------------------------------------------
# 사용: 모듈 안에서만(sanction_node)
PENALTY_CHAPTER = "제6장 벌칙"
# 사용: 파트5(5-6)
LAW_REFUSAL = f"인공지능 기본법과 시행령 {NO_ANSWER}."


def lookup_node(state):
    """조문 조회 전략: 지정한 조·항·호를 조회하고, 번호가 없는 질문만 검색으로 보완한다.
    사용: 모듈 안에서만(MODULES)
    """
    k = state["config"].k
    docs = lookup_search(state["question"], k)
    if not docs and not parse_article_refs(state["question"]):
        docs = search_law(state["question"], k, "hybrid")
    return {"docs": docs}


def sanction_node(state):
    """제재 전략: 벌칙 장 전체를 보존하고, 남은 자리를 현재 질의로 검색해 채운다.
    사용: 모듈 안에서만(MODULES)
    """
    k = state["config"].k
    docs = fetch_law_docs({"law": "법", "chapter": PENALTY_CHAPTER})
    if len(docs) >= k:
        return {"docs": docs}

    seen = set(get_chunk_ids(docs))
    query = state.get("query") or state["question"]
    for doc in search_law(query, k, "hybrid"):
        chunk_id = doc.metadata["chunk_id"]
        if chunk_id not in seen:
            docs.append(doc)
            seen.add(chunk_id)
        if len(docs) >= k:
            break
    return {"docs": docs}


def refuse_node(state):
    """응답 제한 모듈: 근거가 없으면 지어내지 않고 정해 둔 문장으로 답한다.
    사용: 모듈 안에서만(MODULES)
    """
    return {"answer": LAW_REFUSAL, "sources": []}


# ------------------------------------------------------------
# 5-5차시 3절: 근거 검증
# ------------------------------------------------------------
# 사용: 모듈 안에서만(grade_node)
class EvidenceGrade(BaseModel):
    """근거 검증 결과."""
    is_relevant: bool = Field(description="조문만 보고 질문에 답할 수 있으면 true")
    reason: str = Field(description="그렇게 판단한 이유 한 문장. 없으면 무엇이 빠졌는지 적는다.")


# 사용: 모듈 안에서만(grade_node)
GRADE_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "아래 조문만 보고 질문에 답할 수 있는지 판단한다.\n"
     "- 질문이 묻는 내용이 조문에 있으면 true다. 질문과 관계없는 조문이 섞여 있어도 된다.\n"
     "- 주제만 비슷하고 묻는 값이나 내용이 없으면 false다.\n"
     "- 법 조문이 세부 기준을 '대통령령으로 정한다'고만 하고 그 기준이 조문에 없으면 false다.\n\n"
     "[조문]\n{context}"),
    ("human", "{question}"),
])


def grade_node(state):
    """검증 모듈: 검색된 조문이 답의 근거가 되는지 판단하고 이유를 남긴다.
    사용: 모듈 안에서만(MODULES)
    """
    chain = get_law_chain("grade", GRADE_PROMPT, EvidenceGrade)
    result = chain.invoke({"question": state["question"], "context": format_docs(state["docs"])})
    grade = "relevant" if result.is_relevant else "irrelevant"
    return {"grade": grade, "grade_reason": result.reason, "llm_calls": 1}


# ------------------------------------------------------------
# 5-5차시 4절: 재검색
# ------------------------------------------------------------
# 사용: 모듈 안에서만(route_after_grade)
MAX_RETRIES = 2   # 재검색은 최대 2회

# 사용: 모듈 안에서만(retry_query_node)
RETRY_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "인공지능 기본법과 시행령에서 근거 조문을 찾지 못했다. 검색 질의를 다시 쓴다.\n"
     "빠진 내용이 조문에 어떤 말로 적혀 있을지 생각해, 앞 질의와 다른 법령 용어를 쓴다.\n"
     "질의 한 줄만 출력한다."),
    ("human", "질문: {question}\n앞 질의: {query}\n찾지 못한 이유: {reason}"),
])


def retry_query_node(state):
    """재검색 모듈: 검증에서 떨어진 이유를 보고 질의를 다시 쓴다.
    사용: 모듈 안에서만(MODULES)
    """
    chain = get_law_chain("retry", RETRY_PROMPT)
    message = chain.invoke({
        "question": state["question"], "query": state["query"], "reason": state["grade_reason"],
    })
    return {"query": message.content.strip(), "retries": state["retries"] + 1, "llm_calls": 1}


def route_after_grade(state):
    """갈림길 함수: 근거가 있으면 생성, 없으면 재검색, 두 번 재검색해도 없으면 응답 제한.
    사용: 모듈 안에서만(add_grade_loop)
    """
    if state["grade"] == "relevant":
        return "generate"
    if state["retries"] < MAX_RETRIES:
        return "retry"
    return "refuse"


# ------------------------------------------------------------
# 5-5차시 5절: 모듈형 빌더 (순차 + 조건 + 반복)
# ------------------------------------------------------------
MODULES.update({
    "route_question": route_question_node,
    "lookup": lookup_node,
    "sanction": sanction_node,
    "grade": grade_node,
    "retry_query": retry_query_node,
    "refuse": refuse_node,
})


def route_after_lookup(state):
    """조회 결과가 없으면 생성 대신 응답 제한으로 보낸다."""
    return "found" if state["docs"] else "missing"


def add_route_branch(builder, first_step, after_search):
    """조건 분기를 붙인다. 조회 실패는 응답 제한으로, 제재 전략은 after_search로 보낸다.
    사용: 모듈 안에서만(build_modular_graph)
    """
    for name in ["route_question", "lookup", "sanction"]:
        builder.add_node(name, MODULES[name])
    builder.add_edge(START, "route_question")
    builder.add_conditional_edges("route_question", route_after_question, {
        "lookup": "lookup", "sanction": "sanction", "duty": first_step, "out_of_scope": "refuse",
    })
    builder.add_conditional_edges("lookup", route_after_lookup, {
        "found": after_search, "missing": "refuse",
    })
    builder.add_edge("sanction", after_search)


def route_after_retry(state):
    """제재 질문이면 제재 전략을 유지하고, 나머지는 일반 검색으로 보낸다."""
    return "sanction" if state["route"] == "sanction" else "retrieve"


def add_grade_loop(builder, route_enabled=False):
    """검증 결과에 따라 생성·재검색·응답 제한으로 연결하고, 재검색 경로를 붙인다.
    사용: 모듈 안에서만(build_modular_graph)
    """
    builder.add_node("retry_query", MODULES["retry_query"])
    builder.add_conditional_edges("grade", route_after_grade, {
        "generate": "generate", "retry": "retry_query", "refuse": "refuse",
    })
    if route_enabled:
        builder.add_conditional_edges("retry_query", route_after_retry, {
            "sanction": "sanction", "retrieve": "retrieve",
        })
    else:
        builder.add_edge("retry_query", "retrieve")


def build_modular_graph(config):
    """설정에 맞는 모듈만 끼워 그래프를 조립한다. route와 grade를 끄면 순차형 그래프와 같다.
    사용: 파트5(5-6, 5-7, 5-8), tests/test_law_modules.py, api/main.py
    """
    steps = pick_modules(config)
    tail = ["grade"] if config.grade else ["generate"]   # 검색이 끝나면 검증하거나 바로 생성한다
    builder = StateGraph(LawRAGState)
    add_chain(builder, steps + tail)

    if config.grade:
        builder.add_node("generate", MODULES["generate"])
        add_grade_loop(builder, route_enabled=config.route)
    if config.route:
        after_search = "expand" if config.expand else tail[0]
        add_route_branch(builder, steps[0], after_search)
    else:
        builder.add_edge(START, steps[0])
    if config.route or config.grade:
        builder.add_node("refuse", MODULES["refuse"])
        builder.add_edge("refuse", END)

    builder.add_edge("generate", END)
    return builder.compile()


# ------------------------------------------------------------
# 5-6차시 1절: 근거 조문을 인용하는 답변
# ------------------------------------------------------------
# 사용: 모듈 안에서만(cited_generate_node)
CITED_ANSWER_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "아래 조문에 근거해서만 질문에 답한다.\n"
     "문장 끝마다 근거 조문을 [법 제31조 제1항] 또는 [시행령 제23조 제4항] 형식으로 적는다. "
     "항이 없으면 [법 제42조]처럼 조까지만 적는다.\n"
     "조문에 없는 번호나 내용을 만들지 않는다.\n"
     f"조문에서 확인할 수 없는 내용이면 '{NO_ANSWER}'라고만 답한다.\n\n"
     "[조문]\n{context}"),
    ("human", "{question}"),
])


# ------------------------------------------------------------
# 5-6차시 2절: 인용 검사
# ------------------------------------------------------------
# 사용: 모듈 안에서만(find_citations)
CITATION = re.compile(
    r"(?:^|[,;·/]\s*|(?:및|또는|[과와])\s+)\s*(시행령|법)\s*(제\d+조(?:의\d+)?|부칙)"
)


def find_citations(answer):
    """답변의 대괄호 안에서 인용한 조문을 찾는다. 예: ["법 제31조", "시행령 제23조"]
    사용: 모듈 안에서만(check_citations)
    """
    labels = []
    for bracket in re.findall(r"\[([^\]]+)\]", answer):
        for law, article_no in CITATION.findall(bracket):
            label = f"{law} {article_no}"
            if label not in labels:
                labels.append(label)
    return labels


def article_label(doc):
    """조문 청크를 인용 표시와 같은 모양으로 적는다. 예: "법 제31조"
    사용: 모듈 안에서만(check_citations)
    """
    return f"{doc.metadata['law']} {doc.metadata['article_no']}"


def check_citations(answer, docs):
    """인용한 조문을 검색된 조문에 있는 것(valid)과 없는 것(invalid)으로 나눈다.
    사용: 모듈 안에서만(cited_generate_node)
    """
    given = [article_label(doc) for doc in docs]
    valid, invalid = [], []
    for label in find_citations(answer):
        if label in given:
            valid.append(label)
        else:
            invalid.append(label)   # 핵심: LLM에게 주지 않은 조문을 인용했다면 지어낸 근거일 수 있다
    return {"valid": valid, "invalid": invalid}


# ------------------------------------------------------------
# 5-6차시 3절: 생성 모듈 갈아 끼우기
# ------------------------------------------------------------
def cited_generate_node(state):
    """생성 모듈(인용형): 근거 조문을 적어 답하고, 검색된 조문에 있는 인용만 sources에 남긴다.
    사용: 모듈 안에서만(MODULES)
    """
    chain = get_law_chain("cited_answer", CITED_ANSWER_PROMPT)
    message = chain.invoke({"question": state["question"], "context": format_docs(state["docs"])})
    usage = message.usage_metadata or {}
    answer = message.content
    sources = check_citations(answer, state["docs"])["valid"]
    if is_refusal(answer):
        answer, sources = LAW_REFUSAL, []   # 거부 문장은 항상 같은 모양으로 맞춘다
    return {
        "answer": answer, "sources": sources, "llm_calls": 1,
        "input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0),
    }


MODULES["generate"] = cited_generate_node   # 핵심: 등록표의 한 칸만 바꾸면 모든 레시피에 반영된다


# ------------------------------------------------------------
# 5-6차시 4절: law_rag()로 감싸기
# ------------------------------------------------------------
def law_rag(question, config=None):
    """법령 Modular RAG를 한 번 실행하고 답변·근거·지나간 노드를 사전으로 돌려준다.
    사용: 파트5(5-7), tests/test_law_modules.py
    """
    if config is None:
        config = ModularConfig()
    start = time.perf_counter()
    app = build_modular_graph(config)
    path, state = [], make_inputs(question, config)
    # updates로 지나간 노드 이름을, values로 그때까지의 State를 받는다
    for mode, data in app.stream(state, stream_mode=["updates", "values"]):
        if mode == "updates":
            path.extend(data)    # data는 {노드 이름: 바뀐 값}
        else:
            state = data         # 마지막 값이 최종 State다

    docs = state["docs"]
    return {
        # 답변과 평가에 쓰는 값
        "question": question,
        "answer": state["answer"],
        "query": state["query"],
        "chunk_ids": get_chunk_ids(docs),
        "contexts": [doc.page_content for doc in docs],
        "timings": {"total": round(time.perf_counter() - start, 3)},
        "input_tokens": state["input_tokens"],
        "output_tokens": state["output_tokens"],
        "llm_calls": state["llm_calls"],
        "config": asdict(config),
        # 법령 Modular RAG의 값: 근거 조문과 지나간 길
        "docs": docs,
        "sources": state["sources"],
        "route": state["route"],
        "path": path,
        "grade": state["grade"],
        "grade_reason": state["grade_reason"],
        "retries": state["retries"],
        "refused": is_refusal(state["answer"]),
    }


# ------------------------------------------------------------
# 5-6차시 5절: 레시피 (모듈 조합에 이름 붙이기)
# ------------------------------------------------------------
# 사용: 파트5(5-7, 5-8), tests/test_law_modules.py, api/main.py
RECIPES = {
    "dense": ModularConfig(name="dense"),
    "hybrid_rerank": ModularConfig(name="hybrid_rerank", retrieve="hybrid", rerank=True),
    "route": ModularConfig(name="route", retrieve="hybrid", rerank=True, route=True),
    "route_expand": ModularConfig(name="route_expand", retrieve="hybrid", rerank=True, route=True, expand=True),
    "full": ModularConfig(name="full", retrieve="hybrid", rerank=True, route=True, expand=True, grade=True),
}
