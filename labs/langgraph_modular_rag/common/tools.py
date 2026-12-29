"""연결·출력 도구 함수 (전 part 공통).

설정값은 common.config에서 읽는다.
RAG 기법 코드는 여기에 두지 않는다. 기법 코드는 노트북에서 처음 만들고, 다음 차시부터 쓰는 것은 루트 rag_modules/에 둔다.

  1. Qdrant 연결          get_client, check_connection
  2. 저장·스냅샷          make_point_id, create_snapshot, restore_snapshot,
                          get_snapshot_dir, ensure_collection, load_vector_store
  3. point ↔ Document    point_to_document, scroll_all_points, load_documents
  4. 출력·변환            get_chunk_id, get_chunk_ids, short_text, print_scored,
                          print_docs, format_docs
  5. LLM·임베딩 연결      get_llm, get_embeddings, enable_llm_cache, disable_llm_cache
  6. LangGraph 출력       show_graph, short_value, print_updates (파트4)
  7. 청크 파일 저장       save_documents_jsonl, load_documents_jsonl (파트3, 파트5)
  8. 웹 검색             make_search_tool, search_web, format_web_results (파트4)
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import time
import uuid

import requests
from langchain_core.caches import InMemoryCache
from langchain_core.documents import Document
from langchain_core.globals import set_llm_cache
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient

from common.config import (
    CHECKPOINT_DIR, EMBEDDING_MODEL, LLM_MODEL, LLM_REASONING_EFFORT, QDRANT_URL, WEB_SEARCH_PROVIDER,
)


# ------------------------------------------------------------
# 1. Qdrant 연결
# ------------------------------------------------------------
def get_client():
    """Qdrant 서버에 연결하는 클라이언트를 만든다."""
    return QdrantClient(url=QDRANT_URL, timeout=30)


def check_connection(client):
    """서버 연결을 확인하고 컬렉션 이름 목록을 출력한다."""
    try:
        collections = client.get_collections().collections
    except Exception as error:
        message = (
            "Qdrant 서버에 연결할 수 없다. 다음을 확인한다.\n"
            "  1) Docker Desktop이 실행 중인가\n"
            "  2) 프로젝트 루트에서 `docker compose up -d`를 실행했는가\n"
            "  3) http://127.0.0.1:6333/dashboard 에 접속되는가"
        )
        raise RuntimeError(message) from error

    names = []
    for collection in collections:
        names.append(collection.name)

    print("Qdrant 연결 성공:", QDRANT_URL)
    print("컬렉션 목록:", names)
    return names


# ------------------------------------------------------------
# 2. 저장·스냅샷
# ------------------------------------------------------------
def make_point_id(collection_name, chunk_id):
    """컬렉션 이름과 chunk_id로 항상 같은 point ID를 만든다.

    핵심: 같은 입력이면 같은 ID가 나오므로
    같은 청크를 다시 저장하면 새로 쌓이지 않고 덮어쓴다.
    """
    text = f"{collection_name}/{chunk_id}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, text))


def create_snapshot(client, collection_name, save_dir):
    """서버에서 스냅샷을 만들고 로컬 파일로 내려받는다."""
    save_dir = Path(save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)

    # 1) 서버 안에 스냅샷 파일을 만든다.
    snapshot = client.create_snapshot(collection_name=collection_name)

    # 2) 서버의 스냅샷 파일을 내 PC로 내려받는다.
    url = f"{QDRANT_URL}/collections/{collection_name}/snapshots/{snapshot.name}"
    response = requests.get(url, timeout=300)
    response.raise_for_status()

    save_path = save_dir / f"{collection_name}.snapshot"
    save_path.write_bytes(response.content)
    print("스냅샷 저장:", save_path)
    return save_path


def restore_snapshot(collection_name, snapshot_path):
    """로컬 스냅샷 파일을 서버에 올려 컬렉션을 복원한다.

    핵심: 벡터가 파일에 들어 있으므로 임베딩을 다시 하지 않는다(비용 0).
    """
    snapshot_path = Path(snapshot_path)
    url = f"{QDRANT_URL}/collections/{collection_name}/snapshots/upload?priority=snapshot"

    with open(snapshot_path, "rb") as f:
        response = requests.post(url, files={"snapshot": f}, timeout=600)
    response.raise_for_status()
    print("복원 완료:", collection_name, "←", snapshot_path.name)


def get_snapshot_dir(collection_name):
    """컬렉션 이름의 파트 접두어로 스냅샷 폴더를 정한다.

    예: "p1_aitrend_dense" → checkpoints/part1, "p3_inspection_docling" → checkpoints/part3
    """
    prefix = collection_name.split("_")[0]     # "p1"
    part_name = prefix.replace("p", "part")    # "part1"
    return CHECKPOINT_DIR / part_name


def ensure_collection(client, collection_name, made_in=""):
    """컬렉션이 없으면 그 파트의 스냅샷(checkpoints/partN)으로 복원한다.

    앞 차시를 끝내지 못한 수강생도 다음 차시를 바로 시작할 수 있게 한다.
    """
    if client.collection_exists(collection_name):
        count = client.count(collection_name).count
        print(f"컬렉션 확인: {collection_name} (points={count})")
        return

    snapshot_path = get_snapshot_dir(collection_name) / f"{collection_name}.snapshot"
    if snapshot_path.exists():
        restore_snapshot(collection_name, snapshot_path)
        return

    raise FileNotFoundError(
        f"'{collection_name}' 컬렉션과 스냅샷이 모두 없다. {made_in}을(를) 먼저 실행한다."
    )


def load_vector_store(collection_name):
    """이미 만든 컬렉션을 LangChain QdrantVectorStore로 연다."""
    embeddings = get_embeddings()
    return QdrantVectorStore.from_existing_collection(
        embedding=embeddings,
        collection_name=collection_name,
        url=QDRANT_URL,
    )


# ------------------------------------------------------------
# 3. Qdrant point ↔ LangChain Document
# ------------------------------------------------------------
def point_to_document(point):
    """Qdrant point를 LangChain Document로 바꾼다.

    LangChain은 payload를 {"page_content": 본문, "metadata": {...}} 형태로 저장한다.
    검색 결과라면 점수도 metadata["score"]에 넣어 둔다.
    """
    payload = point.payload
    metadata = dict(payload["metadata"])

    score = getattr(point, "score", None)  # scroll 결과에는 score가 없다
    if score is not None:
        metadata["score"] = score

    return Document(page_content=payload["page_content"], metadata=metadata)


def scroll_all_points(client, collection_name, with_vectors=False):
    """컬렉션의 모든 point를 리스트로 가져온다.

    scroll은 한 번에 일부만 돌려주므로, 다음 위치(next_offset)가 없을 때까지 반복한다.
    """
    all_points = []
    next_offset = None

    while True:
        points, next_offset = client.scroll(
            collection_name=collection_name,
            limit=256,
            offset=next_offset,
            with_payload=True,
            with_vectors=with_vectors,
        )
        all_points.extend(points)
        if next_offset is None:
            break

    return all_points


def load_documents(client, collection_name):
    """컬렉션에 저장된 청크를 chunk_id 순서대로 불러온다."""
    docs = []
    for point in scroll_all_points(client, collection_name):
        docs.append(point_to_document(point))

    docs.sort(key=get_chunk_id)
    return docs


# ------------------------------------------------------------
# 4. 출력·변환
# ------------------------------------------------------------
def get_chunk_id(doc):
    """Document의 chunk_id를 돌려준다. 정렬 기준으로 쓴다."""
    return doc.metadata["chunk_id"]


def get_chunk_ids(docs):
    """Document 리스트에서 chunk_id만 뽑아 리스트로 돌려준다."""
    chunk_ids = []
    for doc in docs:
        chunk_ids.append(doc.metadata["chunk_id"])
    return chunk_ids


def short_text(text, max_chars=200):
    """줄바꿈을 없애고 앞부분만 잘라 보여준다."""
    one_line = " ".join(text.split())
    if len(one_line) > max_chars:
        return one_line[:max_chars] + " …"
    return one_line


def print_scored(query, results, max_chars=200):
    """similarity_search_with_score 결과 [(Document, 점수), ...]를 출력한다."""
    print("=" * 90)
    print("[질문]", query)
    print("Qdrant cosine 유사도: 1에 가까울수록 유사하다")
    print("-" * 90)

    rank = 1
    for doc, score in results:
        print(f"{rank:>2}. score={score:.4f} | chunk_id={doc.metadata['chunk_id']}")
        print("    " + short_text(doc.page_content, max_chars))
        rank += 1
    print()


def print_docs(docs, title="", score_key=None, max_chars=200):
    """Document 리스트를 순위와 함께 출력한다. score_key를 주면 그 점수도 출력한다."""
    if title:
        print(f"[{title}]")

    rank = 1
    for doc in docs:
        line = f"{rank:>2}. chunk_id={doc.metadata['chunk_id']}"
        if score_key and score_key in doc.metadata:
            line += f" | {score_key}={doc.metadata[score_key]:.4f}"
        print(line)
        print("    " + short_text(doc.page_content, max_chars))
        rank += 1
    print()


def format_docs(docs, numbered=False):
    """검색 문서를 프롬프트에 넣을 context 문자열 하나로 합친다.

    numbered=True면 [1], [2]처럼 번호를 붙여 답변에서 근거를 표시할 수 있게 한다.
    """
    parts = []
    number = 1
    for doc in docs:
        if numbered:
            parts.append(f"[{number}] {doc.page_content}")
        else:
            parts.append(doc.page_content)
        number += 1
    return "\n\n".join(parts)


# ------------------------------------------------------------
# 5. LLM·임베딩 연결
# ------------------------------------------------------------
def get_llm(temperature=0, model=None):
    """채팅 모델을 만든다. model을 주지 않으면 LLM_MODEL(기본 gpt-6-luna)을 쓴다.

    API 키(OPENAI_API_KEY)와 주소(OPENAI_BASE_URL)는 .env에서 자동으로 읽는다.
    """
    if model is None:
        model = LLM_MODEL
    reasoning_effort = None
    if LLM_REASONING_EFFORT:
        reasoning_effort = LLM_REASONING_EFFORT  # 핵심: 추론 모델은 추론을 꺼야 temperature가 적용되고 빠르다
    return ChatOpenAI(model=model, temperature=temperature, reasoning_effort=reasoning_effort,
                      timeout=60, max_retries=2)  # 핵심: 60초 안에 응답이 없으면 멈춰 있지 않고 다시 요청한다(기본은 600초)


def get_embeddings():
    """임베딩 모델을 만든다. (기본 text-embedding-3-small)"""
    return OpenAIEmbeddings(
        model=EMBEDDING_MODEL,
        check_embedding_ctx_length=False,  # 글을 그대로 보낸다. OpenAI 호환 서비스로 바꿔도 동작한다
    )


def enable_llm_cache():
    """LLM 캐시를 켠다. 같은 모델에 같은 프롬프트를 다시 보내면 저장해 둔 답을 바로 돌려준다.

    셀을 다시 실행할 때 시간과 비용이 줄어든다. 메모리에만 두므로 커널을 다시 시작하면 비워진다.
    """
    set_llm_cache(InMemoryCache())


def disable_llm_cache():
    """LLM 캐시를 끈다. 응답 시간을 재거나, 같은 질문을 여러 번 물어 답이 달라지는지 볼 때 쓴다."""
    set_llm_cache(None)


# ------------------------------------------------------------
# 6. LangGraph 출력 (파트4)
# ------------------------------------------------------------
def show_graph(app, title=""):
    """컴파일된 그래프의 구조를 보여 준다.

    1) Mermaid PNG 그림 (인터넷 필요: mermaid.ink 서비스를 쓴다)
    2) 실패하면 ASCII 그림 (grandalf 패키지 필요)
    3) 그래도 실패하면 Mermaid 문법 텍스트
    """
    if title:
        print(f"[{title}]")

    graph = app.get_graph()

    try:
        from IPython.display import Image, display

        display(Image(graph.draw_mermaid_png()))
        return
    except Exception as error:
        print("Mermaid 그림을 만들지 못해 ASCII로 출력한다:", type(error).__name__)

    try:
        print(graph.draw_ascii())
        return
    except Exception as error:
        print("ASCII 그림도 만들지 못해 Mermaid 문법을 출력한다:", type(error).__name__)

    print(graph.draw_mermaid())


def short_value(value, max_chars=80):
    """State 값을 한 줄로 짧게 바꾼다. 문서 목록은 개수만 보여 준다."""
    if isinstance(value, list) and len(value) > 0 and isinstance(value[0], Document):
        return f"Document {len(value)}개"

    if hasattr(value, "name") and hasattr(value, "collection"):   # RAGConfig는 이름만 보여 준다
        return f"RAGConfig({value.name})"

    text = " ".join(str(value).split())
    if len(text) > max_chars:
        return text[:max_chars] + " …"
    return text


def print_updates(app, inputs, max_chars=80):
    """그래프를 실행하면서 노드가 끝날 때마다 '바꾼 값'과 걸린 시간을 출력한다.

    마지막에는 최종 State를 돌려준다. (invoke()의 결과와 같다)
    """
    final_state = None
    start = time.perf_counter()

    # 핵심: stream_mode를 두 개 주면 (모드 이름, 값) 묶음이 차례로 나온다.
    #   "updates" → {노드 이름: 그 노드가 반환한 값}
    #   "values"  → 그 시점의 전체 State
    for mode, chunk in app.stream(inputs, stream_mode=["updates", "values"]):
        if mode == "values":
            final_state = chunk
            continue

        elapsed = round(time.perf_counter() - start, 2)
        for node_name, update in chunk.items():
            print(f"[{node_name}] {elapsed}초")
            if not update:
                print("    (바꾼 값 없음)")
                continue
            for key, value in update.items():
                print(f"    {key}: {short_value(value, max_chars)}")
        start = time.perf_counter()

    return final_state


# ------------------------------------------------------------
# 7. 청크 파일 저장 (파트3, 파트5)
# ------------------------------------------------------------
def save_documents_jsonl(docs, path):
    """청크(Document)를 한 줄에 하나씩 JSON으로 저장한다. 임베딩 전에 저장해 두면 다시 청킹하지 않아도 된다."""
    with open(path, "w", encoding="utf-8") as f:
        for doc in docs:
            record = {"page_content": doc.page_content, "metadata": doc.metadata}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print("저장:", path, f"({len(docs)}개 청크)")


def load_documents_jsonl(path):
    """save_documents_jsonl()로 저장한 파일을 Document 리스트로 다시 읽는다."""
    docs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            record = json.loads(line)
            docs.append(Document(page_content=record["page_content"], metadata=record["metadata"]))
    return docs


# ------------------------------------------------------------
# 8. 웹 검색 (파트4, 4-4차시에서 처음 만든다)
# ------------------------------------------------------------
# Tavily 키가 있으면 Tavily, 없으면 DuckDuckGo를 쓴다. (common/config.py의 WEB_SEARCH_PROVIDER)
# 두 도구는 결과 모양이 달라서, search_web()이 title·url·content 세 키로 맞춰 돌려준다.
_search_cache = {}   # 같은 검색을 다시 부르지 않도록 결과를 메모리에 둔다 (검색 크레딧 절약)
SEARCH_TIMEOUT = 60                              # 검색 한 번을 기다리는 최대 시간(초)
_search_pool = ThreadPoolExecutor(max_workers=4)  # 검색을 대기 상한과 함께 실행할 작업자


def make_search_tool(provider=None, max_results=5, topic="general"):
    """웹 검색 도구(LangChain Tool)를 만든다.

    provider: "tavily" 또는 "duckduckgo". 비우면 설정값(WEB_SEARCH_PROVIDER)을 쓴다.
    topic   : "general"(일반 웹) 또는 "news"(뉴스)
    """
    provider = provider or WEB_SEARCH_PROVIDER
    if provider == "tavily":
        from langchain_tavily import TavilySearch

        return TavilySearch(max_results=max_results, topic=topic)

    from langchain_community.tools import DuckDuckGoSearchResults
    from langchain_community.utilities import DuckDuckGoSearchAPIWrapper

    wrapper = DuckDuckGoSearchAPIWrapper(region="kr-kr")            # 한국어 결과를 먼저 받는다
    backend = "news" if topic == "news" else "text"
    return DuckDuckGoSearchResults(api_wrapper=wrapper, num_results=max_results,
                                   backend=backend, output_format="list")


def search_web(query, topic="general", max_results=5, domains=None, provider=None):
    """웹을 검색하고 결과를 [{"title", "url", "content"}, ...] 목록으로 돌려준다.

    domains: 이 도메인 안에서만 찾는다. 예: ["go.kr"]
    실패하거나 결과가 없으면 이유를 출력하고 빈 목록을 돌려준다. (그래프가 멈추지 않게 한다)
    빈 목록은 저장하지 않으므로, 원인을 고친 뒤 다시 부르면 새로 검색한다.
    """
    provider = provider or WEB_SEARCH_PROVIDER
    key = (provider, query, topic, max_results, tuple(domains or []))
    if key in _search_cache:
        return _search_cache[key]

    tool = make_search_tool(provider, max_results, topic)
    try:
        if provider == "tavily":
            # 핵심: Tavily 도구에는 대기 상한이 없다. 다른 스레드에서 실행하고 60초까지만 기다린다
            future = _search_pool.submit(tool.invoke, {"query": query, "include_domains": domains})
            raw = future.result(timeout=SEARCH_TIMEOUT)   # 60초를 넘기면 TimeoutError → 아래 except로 간다
            if isinstance(raw, str):            # 맞는 결과가 없으면 목록 대신 안내 글이 온다
                items = []
            elif "error" in raw:                # 키 오류, 한도 초과는 {"error": ...}로 온다
                raise RuntimeError(raw["error"])
            else:
                items = raw.get("results", [])
        else:
            if domains:
                query = f"{query} site:{domains[0]}"   # DuckDuckGo는 검색어에 site:로 도메인을 건다
            items = []
            for row in tool.invoke(query):
                items.append({"title": row["title"], "url": row["link"], "content": row["snippet"]})
    except Exception as error:
        message = re.sub("Bearer .*", "Bearer ***", str(error))   # 오류 글에 API 키가 섞이면 가린다
        print(f"[웹 검색 실패] {provider}: {type(error).__name__}: {message[:120]}")
        return []

    if not items:   # 검색은 됐지만 맞는 결과가 없다
        print(f"[웹 검색 결과 없음] {provider}: {query[:60]}")
        return []

    results = []   # 핵심: 결과를 title, url, content 세 키로 맞춘다
    for item in items[:max_results]:
        results.append({"title": item.get("title", ""), "url": item.get("url", ""), "content": item.get("content", "")})
    _search_cache[key] = results
    return results


def format_web_results(results, max_chars=300):
    """검색 결과를 LLM에 넣을 글로 바꾼다. 앞에 [1], [2] 번호를 붙여 출처를 인용할 수 있게 한다."""
    if not results:
        return "(검색 결과 없음)"
    lines = []
    for number, item in enumerate(results, start=1):
        content = " ".join(item["content"].split())[:max_chars]
        lines.append(f"[{number}] {item['title']}\n{item['url']}\n{content}")
    return "\n\n".join(lines)
