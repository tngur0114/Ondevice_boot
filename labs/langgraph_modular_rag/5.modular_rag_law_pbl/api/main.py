"""파트5 법령 Modular RAG API.

5-6차시까지 만들고 5-7차시에서 시험한 LangGraph 그래프를 그대로 웹으로 연다. RAG 코드는 rag_modules/에 있고, 여기에는 없다.

    질문 → POST /ask        → 레시피에 맞는 LangGraph 그래프 실행 → 답변, 근거 조문, 지나간 노드 (한 번에)
    질문 → POST /ask/stream → 같은 그래프 실행 → 노드 진행·답변 토큰·최종 결과 (SSE로 차례차례)

실행 (5.modular_rag_law_pbl 폴더에서):
    uv run uvicorn api.main:app --reload
    브라우저에서 http://127.0.0.1:8000/docs

시험 (서버를 켠 채 다른 터미널에서, 프로젝트 루트에서):
    uv run python 5.modular_rag_law_pbl/api/test_api.py
"""

import json
import sys
import time
import warnings
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent

ROOT = Path(__file__).resolve().parents[2]   # 프로젝트 루트: common, rag_modules, .env가 있는 곳
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.schemas import ArticleResponse, AskRequest, AskResponse, GraphResponse, HealthResponse, RecipeInfo
from common.config import COLLECTION_LAW5
from common.tools import get_client
from rag_modules.evaluation import is_refusal                                      # 공용: 거부 답변 판정
from rag_modules.law_modular import RECIPES, build_modular_graph, make_inputs      # 5-4~5-6차시
from rag_modules.law_retrievers import fetch_law_docs, prepare_law_search          # 5-3차시

# 구조화 출력(질의 분류, 근거 검증)을 스트리밍으로 받을 때 나오는 직렬화 경고를 숨긴다. 결과에는 영향이 없다
warnings.filterwarnings("ignore", message=r"(?s)Pydantic serializer warnings:.*field_name='parsed'")

GRAPHS = {}   # 레시피 이름 → 컴파일한 LangGraph 그래프


# ------------------------------------------------------------
# 서버가 켜질 때 한 번만 하는 준비
# ------------------------------------------------------------
@asynccontextmanager
async def lifespan(app):
    """검색 자원을 준비하고, 레시피마다 그래프를 한 번씩 조립해 둔다."""
    GRAPHS.clear()   # 시작할 때 현재 레시피만 조립한다
    try:
        prepare_law_search()
        for name, config in RECIPES.items():
            GRAPHS[name] = build_modular_graph(config)   # 핵심: 설정만 다르고 조립하는 함수는 같다
        yield   # 여기서부터 서버가 요청을 받는다
    finally:
        GRAPHS.clear()   # 종료할 때 등록표를 비운다


app = FastAPI(
    title="인공지능 기본법 Modular RAG API",
    description="레시피(모듈 조합)를 바꿔 가며 같은 질문을 보내고 `path`를 비교해 본다.",
    lifespan=lifespan,
)


# ------------------------------------------------------------
# 엔드포인트
# ------------------------------------------------------------
@app.get("/health", response_model=HealthResponse, responses={503: {"model": HealthResponse}},
         summary="1. 서버와 Qdrant 상태 확인")
def health(response: Response):
    """Qdrant에 연결되고 조문이 들어 있으면 200, 준비되지 않았으면 503을 반환한다."""
    try:
        points = get_client().count(COLLECTION_LAW5).count
    except Exception:
        points = 0
    if points <= 0:
        response.status_code = 503   # 서버는 켜져 있지만 검색 자원이 준비되지 않았다
        return HealthResponse(status="error", collection=COLLECTION_LAW5, points=points)
    return HealthResponse(status="ok", collection=COLLECTION_LAW5, points=points)


def node_names(graph):
    """그래프의 노드 이름을 돌려준다. 시작·끝 표시(__start__, __end__)는 뺀다."""
    return [node for node in graph.get_graph().nodes if not node.startswith("__")]


@app.get("/recipes", response_model=list[RecipeInfo], summary="2. 레시피와 그래프 구조 보기")
def recipes():
    """레시피마다 어떤 모듈을 켰고, 그래프에 어떤 노드가 끼워졌는지 보여 준다."""
    result = []
    for name, graph in GRAPHS.items():
        result.append(RecipeInfo(name=name, config=asdict(RECIPES[name]), nodes=node_names(graph)))
    return result


@app.get("/recipes/{name}/graph", response_model=GraphResponse, summary="3. 레시피 하나의 그래프 그림 보기")
def recipe_graph(name: str):
    """레시피의 그래프를 Mermaid 문자열로 돌려준다. `mermaid` 값을 https://mermaid.live 에 붙여 넣으면 그림이 된다."""
    if name not in GRAPHS:
        raise HTTPException(404, f"'{name}' 레시피가 없다. GET /recipes에서 이름을 확인한다.")
    graph = GRAPHS[name]
    return GraphResponse(recipe=name, nodes=node_names(graph), mermaid=graph.get_graph().draw_mermaid())


def make_response(state, path, start):
    """그래프가 끝난 State를 API 응답 모양으로 바꾼다. /ask와 /ask/stream이 함께 쓴다."""
    return AskResponse(
        answer=state["answer"], sources=state["sources"], route=state["route"],
        refused=is_refusal(state["answer"]), path=path, llm_calls=state["llm_calls"],
        seconds=round(time.perf_counter() - start, 1),
    )


def summarize_update(update):
    """노드가 바꾼 State 중 진행 상황을 보는 데 필요한 값만 골라 짧게 만든다."""
    update = update or {}
    summary = {key: update[key] for key in ["route", "grade", "query", "retries"] if key in update}
    if "docs" in update:
        summary["docs"] = len(update["docs"])   # 문서 본문 대신 개수만 보낸다
    return summary


def make_event(name, data):
    """SSE 이벤트 하나를 만든다. data를 한글이 그대로 보이는 JSON으로 바꿔 담는다. /ask/stream의 네 이벤트가 함께 쓴다."""
    # ensure_ascii=False: 기본값(True)이면 한글이 \uc778 같은 기호로 바뀐다. False면 한글을 그대로 적는다
    text = json.dumps(data, ensure_ascii=False)
    # raw_data: 넘긴 글을 그대로 보낸다. data로 넘기면 FastAPI가 기본값으로 JSON을 만들어 한글이 다시 기호가 된다
    return ServerSentEvent(event=name, raw_data=text)


@app.post("/ask", response_model=AskResponse, summary="4. 질문하기 (LangGraph 그래프 실행)")
def ask(request: AskRequest):
    """고른 레시피의 그래프로 질문에 답한다. `path`에 실제로 지나간 노드가 순서대로 나온다."""
    graph = GRAPHS[request.recipe]
    inputs = make_inputs(request.question, RECIPES[request.recipe])

    start = time.perf_counter()
    path, state = [], inputs
    # 핵심: 그래프를 실행하면서 updates로 지나간 노드 이름을, values로 그때까지의 State를 받는다
    for mode, data in graph.stream(inputs, stream_mode=["updates", "values"]):
        if mode == "updates":
            path.extend(data)
        else:
            state = data

    return make_response(state, path, start)


@app.post("/ask/stream", response_class=EventSourceResponse,
          summary="5. 질문하기, 스트리밍 (SSE로 노드 진행과 답변 토큰 받기)")
def ask_stream(request: AskRequest):
    """/ask와 같은 그래프를 실행하되, 일어나는 일을 SSE 이벤트로 바로바로 보낸다.

    - `event: node`  노드 하나가 끝날 때마다. 예: `{"node": "grade", "step": 4, "update": {"grade": "relevant"}}`
    - `event: token` generate 노드가 답변을 만드는 동안 글자 조각. 예: `"국내대리인은"`
    - `event: done`  마지막에 한 번. 내용은 /ask 응답과 같다. 화면에는 이 answer를 최종본으로 쓴다
    - `event: error` 실행 중 오류가 나면 한 번 보내고 끝낸다
    """
    graph = GRAPHS[request.recipe]
    inputs = make_inputs(request.question, RECIPES[request.recipe])

    start = time.perf_counter()
    path, state = [], inputs
    try:
        # 핵심: /ask의 두 모드에 messages를 더한다. messages는 노드 안에서 부른 LLM의 토큰 조각이다
        for mode, data in graph.stream(inputs, stream_mode=["updates", "messages", "values"]):
            if mode == "updates":
                for node, update in data.items():
                    path.append(node)
                    yield make_event("node", {
                        "node": node, "step": len(path), "update": summarize_update(update)})
            elif mode == "messages":
                chunk, metadata = data
                # 분류·검증 노드의 LLM 출력(JSON)은 빼고, 답변을 만드는 generate 노드의 토큰만 보낸다
                if metadata.get("langgraph_node") == "generate" and chunk.content:
                    yield make_event("token", chunk.content)
            else:
                state = data
    except Exception as error:
        yield make_event("error", {"message": str(error)})
        return

    # 토큰을 이어 붙인 글과 최종 answer는 다를 수 있다(거부 문장을 한 모양으로 맞추기 때문). done을 최종본으로 쓴다
    yield make_event("done", make_response(state, path, start).model_dump())


@app.get("/articles/{law}/{article_no}", response_model=ArticleResponse, summary="6. 조문 원문 보기")
def article(law: Literal["act", "decree"], article_no: str):
    """검색 없이 조문 번호로 원문을 꺼낸다. law는 act(법)나 decree(시행령), article_no는 `제31조`처럼 적는다."""
    law_name = "법" if law == "act" else "시행령"
    docs = fetch_law_docs({"law": law_name, "article_no": article_no})
    if not docs:
        raise HTTPException(404, f"{law_name} {article_no}을(를) 찾지 못했다. `제31조`처럼 적었는지 확인한다.")
    return ArticleResponse(
        law=law_name, article_no=article_no, title=docs[0].metadata["article_title"],
        texts=[doc.page_content for doc in docs],
    )
