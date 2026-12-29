"""LangGraph RAG 그래프 (옛 4-8차시). 로컬 참고 실습 전용 모듈이다(파트1~5에서는 쓰지 않는다). graph_rag, retrieve_node, refuse_node를 제공한다.

2026-12-16 파트4를 'LangGraph 개념 + 웹 검색 도구'로 바꾸면서 이 모듈을 만든 노트북(08_langgraph_rag)은
_backup/2026-12-16_before_part4_web/4.langgraph_workflow/에 보관했다. 파트4·파트5 노트북은 이 모듈을 쓰지 않는다.
(파이프라인을 노드로 쪼개고 순차형 그래프를 조립하는 장면은 5-4차시, 조건·반복까지 넣는 모듈형 빌더는 5-5차시 rag_modules/law_modular.py가 맡는다)

1-8차시 advanced_rag()의 단계를 노드(모듈)로 나누고, 설정(RAGConfig)에 맞는 노드만 끼워 그래프를 조립한다.
근거 판단 노드와 조건 분기로 '근거가 없으면 답하지 않는' 응답 제한을 더한다.

그래프 (rewrite·rerank·근거 판단을 모두 켠 경우):
    START → transform_query → retrieve → rerank → grade_docs ─(근거 있음)→ generate → END
                                                            └─(근거 없음)→ refuse   → END

사용 예 (기본 컬렉션은 파트1 p1_aitrend_dense):
    from rag_modules.graph_rag import graph_rag
    from rag_modules.pipeline import RAGConfig

    config = RAGConfig(name="hybrid_rerank", retrieval="hybrid", rerank=True)
    result = graph_rag("2027년 AI 반도체 이슈는 무엇인가?", config)
    print(result["route"], result["answer"])
"""

import operator
import time
from dataclasses import asdict
from typing import Annotated, TypedDict

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from common.tools import format_docs, get_llm
from rag_modules.pipeline import NO_ANSWER, RAGConfig, build_retriever, get_resources
from rag_modules.retrievers import make_reranker


# ------------------------------------------------------------
# (옛 4-8차시) 1절: State
# ------------------------------------------------------------
class GraphRAGState(TypedDict):
    """RAG 그래프가 함께 쓰는 값. 검색 전략 설정(config)도 State에 넣어 노드가 읽게 한다.
    사용: 내부(build_rag_graph)
    """
    question: str                              # 입력: 사용자 질문
    config: RAGConfig                          # 입력: 검색 전략 설정 (1-8차시 RAGConfig)
    query: str                                 # 검색에 쓸 질의 (rewrite면 다시 쓴 질의)
    docs: list[Document]                       # 검색·재순위화된 문서
    is_relevant: bool                          # 문서로 답할 수 있는가
    grade_reason: str                          # 판단 이유
    answer: str                                # 출력: 최종 답변
    route: str                                 # 어느 길로 끝났나: "answer" | "refuse"
    input_tokens: int                          # 답변 생성 단계 입력 토큰
    llm_calls: Annotated[int, operator.add]    # 핵심: 노드가 돌려준 값을 더해 LLM 호출 횟수를 센다


# ------------------------------------------------------------
# (옛 4-8차시) 2절: 노드 (1-8차시 부품을 감싼다)
# ------------------------------------------------------------
def transform_query_node(state):
    """① 질의 변환: 질문을 문서 용어로 다시 쓴다. (query_mode="rewrite"일 때만 그래프에 넣는다)
    사용: 내부(build_rag_graph)
    """
    query = get_resources()["rewrite_chain"].invoke({"question": state["question"]})
    return {"query": query, "llm_calls": 1}


def retrieve_node(state):
    """② 검색: 1-8차시 build_retriever()로 설정에 맞는 검색기를 조립해 검색한다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    config = state["config"]
    retriever = build_retriever(config, get_resources())   # 핵심: advanced_rag()와 같은 검색기
    docs = retriever.invoke(state.get("query", state["question"]))

    if not config.rerank:
        docs = docs[: config.k]           # 재순위화가 없으면 여기서 최종 개수를 맞춘다
    llm_calls = 0
    if config.query_mode == "multi":
        llm_calls = 1                     # 다중 질의를 만들 때 LLM을 한 번 부른다
    return {"docs": docs, "llm_calls": llm_calls}


def rerank_node(state):
    """③ 재순위화: '원래 질문' 기준으로 상위 top_n개만 남긴다. (rerank=True일 때만 그래프에 넣는다)
    사용: 내부(build_rag_graph)
    """
    reranker = make_reranker(top_n=state["config"].top_n)
    docs = list(reranker.compress_documents(state["docs"], state["question"]))
    return {"docs": docs}


def generate_node(state):
    """⑤ 답변 생성: 1-8차시 답변 체인으로 근거 번호 [1]을 붙여 답한다.
    사용: 내부(build_rag_graph)
    """
    context = format_docs(state["docs"], numbered=True)
    message = get_resources()["answer_chain"].invoke({"question": state["question"], "context": context})

    usage = message.usage_metadata
    if usage is None:
        usage = {}
    return {
        "answer": message.content,
        "route": "answer",
        "input_tokens": usage.get("input_tokens", 0),
        "llm_calls": 1,
    }


# ------------------------------------------------------------
# (옛 4-8차시) 4절: 근거 판단과 응답 제한
# ------------------------------------------------------------
# 사용: 내부(get_grade_chain)
class DocGrade(BaseModel):
    """근거 판단 결과 (구조화 출력)."""
    is_relevant: bool = Field(description="문서만으로 질문에 답할 수 있으면 true, 없으면 false")
    reason: str = Field(description="판단 이유 한 문장")


# 사용: 내부(get_grade_chain)
GRADE_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "너는 검색 결과를 검사하는 평가자다.\n"
     "아래 [문서]에 질문에 대한 답이 들어 있는지만 판단한다. 답을 직접 만들지 않는다.\n"
     "질문의 핵심 대상과 같은 내용을 다루고, 답에 필요한 값이나 절차가 있으면 true다.\n\n"
     "[문서]\n{context}"),
    ("human", "{question}"),
])

_grade_chain = None


def get_grade_chain():
    """근거 판단 체인을 처음 한 번만 만들어 재사용한다.
    사용: 내부(grade_docs_node)
    """
    global _grade_chain
    if _grade_chain is None:
        _grade_chain = GRADE_PROMPT | get_llm().with_structured_output(DocGrade)
    return _grade_chain


def grade_docs_node(state):
    """④ 근거 판단: 검색된 문서로 질문에 답할 수 있는지 LLM이 판단한다.
    사용: 내부(build_rag_graph)
    """
    if len(state["docs"]) == 0:
        return {"is_relevant": False, "grade_reason": "검색된 문서가 없다."}

    grade = get_grade_chain().invoke({
        "question": state["question"],
        "context": format_docs(state["docs"], numbered=True),
    })
    return {"is_relevant": grade.is_relevant, "grade_reason": grade.reason, "llm_calls": 1}


def refuse_node(state):
    """⑤' 응답 제한: 근거가 없으면 답을 지어내지 않는다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    return {"answer": NO_ANSWER, "route": "refuse", "input_tokens": 0}


def route_after_grade(state):
    """근거가 있으면 generate, 없으면 refuse로 간다.
    사용: 내부(build_rag_graph)
    """
    if state["is_relevant"]:
        return "generate"
    return "refuse"


# ------------------------------------------------------------
# (옛 4-8차시) 5~6절: 모듈형 빌더와 실행 함수
# ------------------------------------------------------------
def build_rag_graph(config, use_grade=True):
    """설정에 맞는 모듈(노드)만 골라 RAG 그래프를 조립한다.
    사용: 내부(graph_rag)
    """
    builder = StateGraph(GraphRAGState)
    steps = []                                    # 차례로 이을 노드 이름
    if config.query_mode == "rewrite":
        builder.add_node("transform_query", transform_query_node)
        steps.append("transform_query")
    builder.add_node("retrieve", retrieve_node)
    steps.append("retrieve")
    if config.rerank:
        builder.add_node("rerank", rerank_node)
        steps.append("rerank")
    builder.add_node("generate", generate_node)

    builder.add_edge(START, steps[0])
    for i in range(len(steps) - 1):
        builder.add_edge(steps[i], steps[i + 1])  # 핵심: 고른 모듈을 차례로 잇는다
    if use_grade:
        builder.add_node("grade_docs", grade_docs_node)
        builder.add_node("refuse", refuse_node)
        builder.add_edge(steps[-1], "grade_docs")
        builder.add_conditional_edges("grade_docs", route_after_grade, {"generate": "generate", "refuse": "refuse"})
        builder.add_edge("refuse", END)
    else:
        builder.add_edge(steps[-1], "generate")
    builder.add_edge("generate", END)
    return builder.compile()


def graph_rag(question, config=None, use_grade=True):
    """그래프를 조립·실행하고 advanced_rag()와 같은 키를 가진 결과를 돌려준다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    if config is None:
        config = RAGConfig()
    app = build_rag_graph(config, use_grade)
    start = time.perf_counter()
    state = app.invoke({"question": question, "config": config, "llm_calls": 0})
    total = round(time.perf_counter() - start, 3)

    chunk_ids = []
    contexts = []
    for doc in state["docs"]:
        chunk_ids.append(doc.metadata["chunk_id"])
        contexts.append(doc.page_content)
    return {
        "question": question, "answer": state["answer"], "query": state.get("query", question),
        "chunk_ids": chunk_ids, "contexts": contexts, "timings": {"total": total},
        "input_tokens": state.get("input_tokens", 0), "output_tokens": 0,
        "llm_calls": state["llm_calls"], "config": asdict(config),
        "route": state["route"], "grade_reason": state.get("grade_reason", ""),   # 그래프에만 있는 값
    }
