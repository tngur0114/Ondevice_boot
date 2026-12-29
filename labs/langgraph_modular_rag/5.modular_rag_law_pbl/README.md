# 파트5 · LangGraph 기반 Modular RAG 법령 PBL (5-1\~5-8차시)

**인공지능 기본법과 시행령**에 답하는 질의응답 API를 만든다. 문제를 정의하고, 노트북에서 노드를 하나씩 만들어 단위 테스트하고, py 모듈로 옮겨 회귀 테스트를 통과시킨 뒤, FastAPI 서버로 연다.

```
문제 정의(5-1) → 노트북 단위 테스트(5-2~5-6) → py 모듈화·회귀 테스트(5-7) → FastAPI backend(5-8)
```

> LangChain 기본(프롬프트, 체인, 검색기)과 LangGraph 기본(State, 노드, 엣지)은 이미 다뤄 본 것으로 보고 설명하지 않는다.

## 구성 원칙

- 5-1차시에서 **만들 것과 약속(설정, API 요청·응답)을 먼저 정한다**. 이후 차시는 그 그래프의 네모를 하나씩 만든다.
- 흐름은 **사람이 설계한 워크플로**로 만든다. LLM이 다음 도구를 스스로 고르는 에이전트는 다루지 않는다.
- 끈 기능은 노드 안에서 건너뛰지 않고 **그래프에 끼우지 않는다**. 그래프 그림이 곧 설계 설명이다.
- 함수는 처음 배우는 차시 노트북에서 정의하고 바로 시험한다. 다음 차시부터 `rag_modules/`에서 불러온다. 모듈의 함수 본문은 노트북 정의 셀과 같다.
- 검색 알고리즘은 라이브러리(LangChain 검색기, Qdrant, BGE 재순위화)를 쓰고 원리는 개념 절에서 설명한다.

## 폴더

```
5.modular_rag_law_pbl/
  01_problem_and_xml_structure.ipynb ~ 08_fastapi_backend.ipynb
  data/
    AI기본법_법률_2026-07-21시행.xml        현행 법률 (법제처 OpenAPI 본문 XML)
    AI기본법_시행령_2026-08-20시행.xml      현행 시행령
    AI기본법_법률_2027-04-21시행예정.xml    공포 후 시행 전 개정 법률 (실습 문제용)
    law_eval_set.csv                       평가셋 24문항
    SOURCE.md                              출처·기준일·이용 조건
  tests/
    test_law_modules.py                    모듈 시험 스크립트 (5-7차시)
  api/
    main.py                                FastAPI 앱 (/ask/stream은 SSE)
    schemas.py                             요청·응답 모양
    test_api.py                            API 시험 스크립트 (5-8차시)
    stream_client.py                       /ask/stream을 터미널에서 받아 보는 클라이언트
```

## 노트북

| 차시 | 단계 | 노트북 | 내용 | 필요한 것 | 산출물 |
|---|---|---|---|---|---|
| 5-1 | 정의·단위 | `01_problem_and_xml_structure` | 과제 정의, 목표 그래프, 설정·API 약속, XML 구조 분석 | 없음 | 요구사항 표, 설정·API 약속, metadata 설계표 |
| 5-2 | 단위 | `02_article_chunking` | XML 파싱, 조문 단위 청킹(긴 조는 항, 정의는 호), 청크 단위 테스트 | Qdrant, 임베딩 | `p5_law_article`, `rag_modules/law_parsing.py` |
| 5-3 | 단위 | `03_search_modules` | 조문 조회, Dense, 하이브리드, 시행령 확장을 노드로 만들어 한 노드 그래프로 시험 | Qdrant, 임베딩 | `rag_modules/law_retrievers.py` |
| 5-4 | 단위 | `04_modular_builder` | State·노드·엣지 설계서, 모듈 등록표, 순차형 빌더 | Qdrant, LLM, 재순위화 | `ModularConfig`, `MODULES`, `build_linear_graph()` |
| 5-5 | 단위 | `05_routing_grading_loop` | 질의 분류와 검색 전략, 근거 검증, 재검색 반복 | Qdrant, LLM, 재순위화 | `build_modular_graph()` |
| 5-6 | 단위 | `06_citation_law_rag` | 조문 인용 답변, 인용 검사, 함수 하나로 묶기, 레시피 | Qdrant, LLM, 재순위화 | `law_rag()`, `RECIPES` |
| 5-7 | 모듈·API | `07_modularize_and_test` | 모듈 위치, 같은 그래프·경로 확인, 평가셋 회귀 테스트, 레시피 5종 비교, 시험 스크립트 | Qdrant, LLM, 재순위화 | `tests/test_law_modules.py`, `checkpoints/part5/regression.csv`, `checkpoints/part5/recipe_compare.csv` |
| 5-8 | 모듈·API | `08_fastapi_backend` | 그래프를 `/ask`, `/ask/stream`으로 열고 스크립트로 시험 | Qdrant, LLM, 재순위화 | `api/`, `api/test_api.py` |

5-1부터 순서대로 실행한다. 5-3차시부터는 `p5_law_article` 컬렉션이 필요하다.

## 레시피

앞 레시피에 모듈을 하나씩 더한다. 이웃한 두 줄을 비교하면 그 모듈의 효과가 보인다.

| 레시피 | 검색 | 재순위화 | 질의 분류 | 시행령 확장 | 근거 검증·재검색 |
|---|---|---|---|---|---|
| `dense` | Dense | | | | |
| `hybrid_rerank` | 하이브리드 | O | | | |
| `route` | 하이브리드 | O | O | | |
| `route_expand` | 하이브리드 | O | O | O | |
| `full` | 하이브리드 | O | O | O | O |

```python
from rag_modules.law_modular import RECIPES, law_rag

result = law_rag("생성형 AI 표시 의무를 어떤 방법으로 이행하나요?", RECIPES["route_expand"])
print(result["answer"], result["sources"])
```

## 준비

- `uv sync`로 패키지를 맞춘다. 파트5에만 쓰는 새 패키지는 없다.
- `docker compose up -d`로 Qdrant를 켠다. `.env`에 `OPENAI_API_KEY`가 있어야 한다.
- 재순위화는 NVIDIA GPU가 있으면 GPU로, 없으면 CPU로 돈다. 결과는 같고 시간만 다르다. 후보 10개 1회에 GPU(RTX 3060) 약 0.7초, CPU 약 11초다. GPU 확인 방법은 루트 README 3절에 있다.
- `common/config.py`의 **파트5 블록**(PART5_DATA, LAW_* 경로·도메인, COLLECTION_LAW5)이 필요하다.
- `p5_law_article`이 없으면 `checkpoints/part5/p5_law_article.snapshot`에서 자동 복원된다.
- 5-7차시는 저장된 결과(`checkpoints/part5/regression.csv`, `recipe_compare.csv`)를 불러온다. 다시 재려면 `RERUN = True`, `RERUN_COMPARE = True`로 바꾼다.

## 모듈 시험

모듈을 고칠 때마다 프로젝트 루트에서 실행한다. 실패가 있으면 종료 코드 1로 끝난다.

```powershell
uv run python 5.modular_rag_law_pbl/tests/test_law_modules.py           # 빠른 시험 + 저장된 평가 결과 확인
uv run python 5.modular_rag_law_pbl/tests/test_law_modules.py --rerun   # 평가셋 24문항도 다시 실행
```

## 불러오는 공유 코드

| 위치 | 이름 | 쓰는 차시 |
|---|---|---|
| `common/config.py` | 법령 XML 경로(`LAW_ACT_XML` 등), `LAW_EVAL_SET_PATH` | 5-1, 5-2, 5-7 |
| `common/config.py` | 컬렉션 이름(`COLLECTION_LAW5`), 도메인 설명(`LAW_DOMAIN_NAME` 등) | 5-3 |
| `common/tools.py` | `enable_llm_cache`, `short_text`, `show_graph`, `print_updates` | 5-1\~5-8 |
| `common/tools.py` | `ensure_collection`, `create_snapshot`, `save_documents_jsonl` | 5-2, 5-3 |
| `common/tools.py` | `get_llm`, `format_docs`, `get_chunk_ids` | 5-3\~5-6 |
| `rag_modules/evaluation.py` | 평가셋 읽기, 검색 적중, 거부 판정, 사례 분류 | 5-1, 5-3, 5-6, 5-7 |
| `rag_modules/indexing.py` | `build_dense_collection` | 5-2 |
| `rag_modules/sparse.py` | `kiwi` 형태소 분석기 | 5-2 |
| `rag_modules/pipeline.py` | `RAGConfig`, `build_retriever`, `get_resources`, `set_domain`, `NO_ANSWER` | 5-3\~5-6 |
| `rag_modules/retrievers.py` | `make_bm25_retriever`, `make_reranker`, `rerank_device` | 5-3, 5-4 |
| `rag_modules/law_parsing.py` | 5-2차시에서 만든 파싱·청킹 함수 | 5-3, 5-7 |
| `rag_modules/law_retrievers.py` | 5-3차시에서 만든 검색 함수 | 5-4\~5-7 |
| `rag_modules/law_modular.py` | 5-4\~5-6차시에서 만든 설정·노드·빌더 | 5-5\~5-8, API |

## 차시 간 연결

```
5-1 과제 정의·구조 분석 → 5-2 조문 청킹 → 5-3 검색 노드 → 5-4 설계서·빌더
                                                              ↓
5-8 FastAPI backend ← 5-7 모듈화·회귀 테스트 ← 5-6 인용·law_rag ← 5-5 분류·검증·반복
```

## 파트5 API로 실행하기

노트북에서 만든 그래프를 그대로 웹 API로 연다. API는 얇은 껍데기다. 켜질 때 레시피마다 `build_modular_graph()`로 그래프를 조립해 두고, 질문이 오면 그 그래프를 실행한다.

**실행** (Qdrant가 켜져 있고 `.env`에 `OPENAI_API_KEY`가 있어야 한다)

```powershell
cd 5.modular_rag_law_pbl
uv run uvicorn api.main:app --reload
```

`Application startup complete.`가 나오면 브라우저에서 `http://127.0.0.1:8000/docs`(Swagger)를 연다. 끝낼 때는 터미널에서 `Ctrl+C`를 누른다.

**Swagger에서 시험하는 순서** (각 항목에서 `Try it out` → `Execute`)

| 순서 | 엔드포인트 | 볼 것 |
|---|---|---|
| 1 | `GET /health` | `status`가 `ok`, `points`가 117 |
| 2 | `GET /recipes` | 레시피마다 `nodes`가 다르다. 켠 모듈만 그래프에 있다 |
| 3 | `GET /recipes/{name}/graph` | 레시피 하나의 노드 목록과 그림. `mermaid` 값을 <https://mermaid.live>에 붙여 넣으면 그래프가 보인다. 없는 이름은 404 |
| 4 | `POST /ask` | 같은 질문을 `recipe`만 `dense` → `route` → `full`로 바꿔 보내고 `path`와 `sources`를 비교한다 |
| 5 | `POST /ask/stream` | 같은 질문을 보낸다. `event: node`(노드 진행) → `event: token`(답변 조각) → `event: done`(최종 결과) 순서로 온다. Swagger는 스트림이 끝난 뒤 한꺼번에 보여 준다 |
| 6 | `GET /articles/{law}/{article_no}` | `sources`에 나온 조문의 원문을 확인한다. 예: `act`, `제36조` |

**스크립트로 시험하기** (서버를 켠 터미널은 그대로 두고 새 터미널에서, 프로젝트 루트에서)

```powershell
uv run python 5.modular_rag_law_pbl/api/test_api.py
uv run python 5.modular_rag_law_pbl/api/test_api.py --base-url http://127.0.0.1:8001 --recipe full --skip-stream
```

상태, 레시피, 그래프, 조문, 질문 3개, 스트림을 차례로 확인하고 한 줄씩 `PASS`/`FAIL`을 출력한다. 실패가 있으면 종료 코드 1로 끝난다. 옵션을 주지 않으면 `http://127.0.0.1:8000`의 `route` 레시피를 시험한다. 서버를 켠 뒤 첫 실행은 재순위화 모델을 읽는 시간이 더 걸린다.

**스트리밍을 실시간으로 보기** (서버를 켠 터미널은 그대로 두고 새 터미널에서)

```powershell
cd 5.modular_rag_law_pbl
uv run python api/stream_client.py
uv run python api/stream_client.py "AI 기본법 위반 시 과태료는 얼마인가?" full
```

노드가 하나 끝날 때마다 `[2] retrieve {'docs': 10}`처럼 한 줄씩 나오고, 답변은 generate 노드에서 글자 조각으로 이어진다. `node` 이벤트는 노드가 **끝났을 때** 오므로, 글자 조각(`token`)이 모두 나온 뒤에 `[4] generate {}`가 한 번 더 온다. 그다음이 `done`이다. `/ask`와 `/ask/stream`은 같은 그래프를 실행한다. 다른 점은 `stream_mode`에 `messages`(노드 안 LLM 토큰)를 더해 결과를 기다리지 않고 바로 보낸다는 것뿐이다. 거부 답변은 서버가 한 모양으로 맞추므로, 화면에는 `done`의 `answer`를 최종본으로 쓴다.

**자주 나는 오류**

| 증상 | 원인 | 대응 |
|---|---|---|
| `address already in use` 또는 `WinError 10048`, `10013` | 8000번 포트를 다른 프로그램이 쓰고 있다 | 명령 끝에 `--port 8001`을 붙이고 주소도 8001로 연다 |
| 켜지다가 연결 오류로 멈춘다, `/health`가 `error` | Qdrant가 꺼져 있다 | 루트에서 `docker compose up -d` |
| 켜지다가 `api_key` 오류로 멈춘다 | `.env`에 키가 없다 | 루트 `.env`의 `OPENAI_API_KEY`를 확인한다 |
| `No module named 'api'` | 다른 폴더에서 실행했다 | `5.modular_rag_law_pbl` 폴더로 옮겨 실행한다 |
| `/ask`가 422 | `recipe` 이름이 틀렸다 | `GET /recipes`의 이름을 쓴다 |
| `stream_client.py`가 `ConnectError` | 서버가 꺼져 있거나 포트가 다르다 | 서버를 먼저 켜고, 포트를 바꿨다면 파일 위의 `URL`도 고친다 |
| 스트림에 `token` 없이 `done`만 온다 | 근거가 없어 refuse 노드로 끝났다 | 정상이다. `path`에 `refuse`가 있는지 본다 |
| `/recipes/{name}/graph`가 404 | 없는 레시피 이름이다 | `GET /recipes`의 이름을 쓴다 |
| 새 레시피가 `/recipes`에는 있는데 `/ask`는 422 | `schemas.py`의 `RecipeName`에 이름이 없다 | 이름을 넣고 서버를 다시 켠다 |
| 서버 기록에 `Pydantic serializer warnings ... field_name='parsed'` | 구조화 출력(질의 분류, 근거 검증)을 스트리밍으로 받을 때 나오는 경고 | 무시해도 된다. 결과에는 영향이 없고, `main.py`에서 숨겨 두었다 |
| `Qdrant client version ... is incompatible with server version` | qdrant-client 1.18과 서버 1.20.3의 버전 차이 | 동작에는 영향이 없다. 없애려면 클라이언트와 서버 버전을 맞춘다 |
| 첫 `/ask`만 오래 걸린다 | 재순위화 모델을 처음 읽는다 | 정상이다 |

## 다른 법령·규정으로 바꾸기

법제처 OpenAPI에서 받은 다른 법령 XML(`lawService.do`, `target=eflaw`, `type=XML`)이면 5-2차시 파싱 코드를 다시 쓸 수 있다. 바꿀 곳은 다음과 같다.
1. `common/config.py` 파트5 블록: 파일 경로, 문서 이름·용어·관점, 컬렉션 이름
2. `law_parsing.py`의 `LAW_USER_WORDS`: 형태소 분석기에 넣을 그 법의 용어
3. `law_modular.py`의 `ROUTE_PROMPT`(범위 설명)와 `PENALTY_CHAPTER`(벌칙이 있는 장)
4. 평가셋: 근거 문구(`evidence`)를 새 법령의 문장으로 다시 만든다
