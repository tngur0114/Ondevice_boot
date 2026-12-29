"""Advanced RAG 파이프라인. 1-8차시 노트북에서 완성한 코드다.

사용 예:
    from rag_modules.pipeline import RAGConfig, advanced_rag

    config = RAGConfig(retrieval="hybrid", rerank=True)
    result = advanced_rag("AI 에이전트는 기업 운영을 어떻게 바꾸나요?", config)
    print(result["answer"])

흐름:
    질문 → ① 질의 변환 → ② 검색 → ③ 재순위화 → ④ 답변 생성 → 결과(답변, chunk_id, 시간, 토큰)

검색기는 LangChain 부품을 설정에 맞춰 겹겹이 감싸 조립한다.
    Dense 검색기 → (hybrid) EnsembleRetriever[Dense, BM25] → (multi) MultiQueryRetriever

retrieve_docs()는 ①~③만 실행한다. 답변 생성 비용 없이 검색 결과만 볼 때 쓴다.
다른 문서(컬렉션)를 검색할 때는 RAGConfig(collection=...)으로 바꾼다.
"""

import time
from dataclasses import asdict, dataclass

from langchain_classic.retrievers import MultiQueryRetriever
from langchain_core.prompts import ChatPromptTemplate
from langchain_qdrant import QdrantVectorStore

from common.config import COLLECTION_DENSE
from common.tools import format_docs, get_client, get_embeddings, get_llm
from rag_modules.query_transform import make_multi_query_chain, make_rewrite_chain, to_query_list
from rag_modules.retrievers import make_bm25_retriever, make_hybrid_retriever, make_reranker


# ------------------------------------------------------------
# 검색 전략 설정
# ------------------------------------------------------------
@dataclass
class RAGConfig:
    """검색 전략 설정. 이 값만 바꿔 가며 전략을 비교한다.
    사용: 파트2(2-1, 2-3, 2-4, 2-5, 2-6, 2-7, 2-8, 2-9), 파트3(3-1, 3-5, 3-6, part3_tools.py), 파트5(5-3)
    """
    name: str = "dense"
    collection: str = COLLECTION_DENSE  # 검색할 컬렉션 (2-7차시에서 청크 크기별로 바꾼다)
    query_mode: str = "none"   # "none" | "rewrite" | "multi"
    retrieval: str = "dense"   # "dense" | "hybrid"
    weights: tuple = (0.5, 0.5)  # 하이브리드 가중치 (Dense, BM25)
    k: int = 5                 # 재순위화를 쓰지 않을 때 최종 문서 수
    candidate_k: int = 10      # 재순위화 전에 검색기마다 모을 후보 문서 수 (하이브리드면 합쳐 최대 20개, CPU로 약 20초)
    rerank: bool = False       # 재순위화 사용 여부
    top_n: int = 3             # 재순위화 후 최종 문서 수


# 사용: 파트2(2-1), 파트5(5-5, 5-6)
NO_ANSWER = "문서에서 확인할 수 없습니다"

# 사용: 내부(get_resources)
ANSWER_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "아래 문서에 근거해서만 질문에 답한다.\n"
     f"문서에서 확인할 수 없는 내용이면 '{NO_ANSWER}'라고만 답한다.\n"
     "근거로 쓴 문서 번호를 문장 끝에 [1]처럼 표시한다.\n\n"
     "[문서]\n{context}"),
    ("human", "{question}"),
])


# ------------------------------------------------------------
# 모델·클라이언트는 처음 한 번만 만들어 재사용한다
# ------------------------------------------------------------
_resources = {}


def get_resources():
    """LLM·Qdrant 클라이언트·임베딩·체인을 처음 한 번만 만들어 두고 돌려준다.
    사용: 파트5(5-3, 5-4)
    """
    if not _resources:
        llm = get_llm()
        _resources["client"] = get_client()
        _resources["embeddings"] = get_embeddings()
        _resources["rewrite_chain"] = make_rewrite_chain(llm)
        _resources["multi_query_chain"] = make_multi_query_chain(llm) | to_query_list
        _resources["answer_chain"] = ANSWER_PROMPT | llm  # 토큰 사용량을 보려고 파서를 붙이지 않는다
        _resources["bm25"] = {}  # 컬렉션 이름 → BM25 검색기 (색인은 한 번만 한다)
    return _resources


def get_bm25(collection_name, res):
    """컬렉션별 BM25 검색기를 처음 한 번만 만들어 재사용한다.
    사용: 내부(build_retriever)
    """
    if collection_name not in res["bm25"]:
        res["bm25"][collection_name] = make_bm25_retriever(res["client"], collection_name)
    return res["bm25"][collection_name]


# ------------------------------------------------------------
# 문서(도메인) 바꾸기
# ------------------------------------------------------------
def set_domain(domain_name, domain_terms, perspectives):
    """질의 변환(rewrite, multi)에 쓰는 문서 이름, 용어, 다중 질의 관점을 바꾼다.

    파트1~2는 AI·ICT 보고서, 파트3은 세대점검 매뉴얼처럼 문서가 바뀔 때 한 번 부른다.
    사용: 파트3(3-6), 파트5(5-3)
    """
    res = get_resources()
    llm = get_llm()
    # 핵심: 체인만 새로 만들어 바꿔 끼운다. 파이프라인 코드는 그대로다.
    res["rewrite_chain"] = make_rewrite_chain(llm, domain_name=domain_name, domain_terms=domain_terms)
    multi_chain = make_multi_query_chain(llm, domain_name=domain_name, perspectives=perspectives)
    res["multi_query_chain"] = multi_chain | to_query_list
    print("질의 변환 도메인:", domain_name)


# ------------------------------------------------------------
# 단계별 함수
# ------------------------------------------------------------
def build_retriever(config, res):
    """② 검색기 조립: 설정에 맞춰 LangChain 검색기를 겹겹이 감싼다.
    사용: 파트5(5-3)
    """
    if config.rerank:
        limit = config.candidate_k  # 재순위화를 할 거면 후보를 넉넉히 모은다
    else:
        limit = config.k

    vector_store = QdrantVectorStore(
        client=res["client"], collection_name=config.collection, embedding=res["embeddings"],
    )
    retriever = vector_store.as_retriever(search_kwargs={"k": limit})

    if config.retrieval == "hybrid":
        bm25 = get_bm25(config.collection, res)
        bm25.k = limit
        retriever = make_hybrid_retriever(retriever, bm25, weights=config.weights)

    if config.query_mode == "multi":
        # 핵심: 어떤 검색기든 MultiQueryRetriever로 한 겹 감싸면 다중 질의 검색이 된다
        retriever = MultiQueryRetriever(
            retriever=retriever, llm_chain=res["multi_query_chain"], include_original=True,
        )
    return retriever


def seconds_since(start):
    """start(time.perf_counter() 값)부터 지난 시간을 초 단위(소수 셋째 자리)로 돌려준다.
    사용: 내부(retrieve_docs, advanced_rag)
    """
    return round(time.perf_counter() - start, 3)


def unique_by_chunk_id(docs):
    """같은 chunk_id의 문서는 처음 나온 하나만 남긴다. 순서는 그대로 둔다.
    사용: 내부(retrieve_docs)
    """
    seen = set()
    unique_docs = []
    for doc in docs:
        chunk_id = doc.metadata["chunk_id"]
        if chunk_id not in seen:
            seen.add(chunk_id)
            unique_docs.append(doc)
    return unique_docs


# ------------------------------------------------------------
# 검색만 실행 (답변을 만들지 않으므로 빠르고 싸다)
# ------------------------------------------------------------
def retrieve_docs(question, config=None):
    """① 질의 변환 → ② 검색 → ③ 재순위화까지만 실행하고 최종 문서를 돌려준다.
    사용: 파트2(2-3, 2-7, 2-9), 파트3(3-5, 3-6)
    """
    if config is None:
        config = RAGConfig()
    res = get_resources()
    timings = {}

    # ① 질의 변환: rewrite는 여기서 질의를 바꾼다 (multi는 ② 검색기 안에서 질의를 만든다)
    start = time.perf_counter()
    query = question
    if config.query_mode == "rewrite":
        query = res["rewrite_chain"].invoke({"question": question})
    timings["transform"] = seconds_since(start)

    # ② 검색
    start = time.perf_counter()
    retriever = build_retriever(config, res)
    docs = retriever.invoke(query)
    docs = unique_by_chunk_id(docs)   # 핵심: 같은 청크가 두 번 들어가지 않게 chunk_id로 거른다
    timings["retrieve"] = seconds_since(start)

    # ③ 재순위화: 재순위화는 '원래 질문' 기준으로 한다
    start = time.perf_counter()
    if config.rerank:
        reranker = make_reranker(top_n=config.top_n)
        docs = list(reranker.compress_documents(docs, question))
    else:
        docs = docs[: config.k]
    timings["rerank"] = seconds_since(start)

    return {"query": query, "docs": docs, "timings": timings}


# ------------------------------------------------------------
# 전체 파이프라인
# ------------------------------------------------------------
def advanced_rag(question, config=None):
    """설정(config)에 따라 질의 변환·검색·재순위화·답변 생성을 실행한다.
    사용: 파트2(2-1, 2-4, 2-5, 2-8, 2-9), 파트3(3-1, 3-6, part3_tools.py)
    """
    if config is None:
        config = RAGConfig()
    res = get_resources()

    # ①~③ 질의 변환, 검색, 재순위화
    retrieved = retrieve_docs(question, config)
    docs = retrieved["docs"]
    timings = retrieved["timings"]

    # ④ 답변 생성: 답변도 '원래 질문'으로 만든다. 사용자가 물은 것에 답해야 하기 때문이다.
    start = time.perf_counter()
    context = format_docs(docs, numbered=True)
    message = res["answer_chain"].invoke({"question": question, "context": context})
    timings["generate"] = seconds_since(start)
    timings["total"] = round(sum(timings.values()), 3)

    # 비용 기록: 답변 생성 단계의 토큰과 LLM 호출 횟수
    usage = message.usage_metadata
    if usage is None:
        usage = {}
    if config.query_mode == "none":
        llm_calls = 1
    else:
        llm_calls = 2

    chunk_ids = []
    contexts = []  # 검색된 청크 본문 (파트2 답변 평가에 쓴다)
    for doc in docs:
        chunk_ids.append(doc.metadata["chunk_id"])
        contexts.append(doc.page_content)

    return {
        "question": question,
        "answer": message.content,
        "query": retrieved["query"],   # 검색에 쓴 질의 (rewrite면 재작성한 질의)
        "chunk_ids": chunk_ids,        # 검색된 청크 번호 (전략 비교에 쓴다)
        "contexts": contexts,          # 검색된 청크 본문 (근거 확인, 파트2 평가에 쓴다)
        "timings": timings,
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "llm_calls": llm_calls,
        "config": asdict(config),
    }


# 1-8차시에서 비교할 기본 전략 묶음
# 사용: 없음
PRESETS = {
    "dense": RAGConfig(name="dense"),
    "hybrid": RAGConfig(name="hybrid", retrieval="hybrid"),
    "hybrid_rerank": RAGConfig(name="hybrid_rerank", retrieval="hybrid", rerank=True),
    "rewrite_hybrid_rerank": RAGConfig(
        name="rewrite_hybrid_rerank", query_mode="rewrite", retrieval="hybrid", rerank=True
    ),
}
