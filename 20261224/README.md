# 2026.12.24 | RAG 검색 품질 평가와 FastAPI 서비스 구성

문서에 정답이 있는데도 챗봇이 틀렸다면 어디부터 확인해야 할까? 전날 다룬 CES Foundry 사례에서는 PDF 8쪽의 일정표보다 7쪽의 ‘3일’이라는 문장이 더 직접적인 근거였다. 이번에는 **근거를 제대로 찾았는지, 그 근거로 답했는지, 근거가 부족할 때 어떤 경로로 돌아갈지**를 구분해 살펴봤다.


[FastAPI 기초](./practice/fastapi_basic/main.py) · [RAG 서버 코드](./practice/2.rag_basic/rag_app/) · [LangGraph 예제](./practice/3.langgraph_basic/)

## 1. RAG 구조에 따라 달라지는 문제 해결 방식

“2027년 AI 산업의 주요 기술 동향과 근거는 무엇인가?”라는 질문에는 여러 자료의 내용을 비교하고 출처까지 제시해야 한다. 첫 검색에서 한 보고서의 내용만 나온다면 답변을 길게 생성해도 빠진 근거가 채워지지 않는다.

| 구조 | 같은 질문을 처리하는 방식 | 확인할 점 |
|---|---|---|
| Naive RAG | 질문과 가까운 청크를 찾아 프롬프트에 넣고 답한다. | 첫 검색에서 필요한 문서가 빠졌는가? |
| Advanced RAG | 질문을 나누거나 재작성하고, 여러 검색 결과를 결합한 뒤 순위를 조정한다. | 어느 단계에서 검색 품질이 개선됐는가? |
| Modular RAG | 검색·평가·생성을 독립된 모듈로 나누고 결과에 따라 경로를 바꾼다. | 어떤 조건에서 다시 검색하고 언제 종료하는가? |
| Agentic RAG | 모델이 질문에 맞는 도구를 선택하고 검색 결과를 보며 다음 행동을 결정한다. | 도구의 권한, 호출 횟수, 비용을 어떻게 제한할 것인가? |

이 방식들은 함께 사용할 수 있다. 예를 들어 검색 모듈 안에 재정렬을 넣고, 근거가 부족할 때만 질문을 바꿔 다시 검색하도록 그래프를 구성할 수 있다.

### 검색 단계별 개선 방법

1. **검색 전** — PDF의 머리말·꼬리말을 제거하고 표의 열 제목과 값이 한 청크에 남도록 분할한다. 스캔 문서는 OCR이 필요할 수 있다. 강의에서는 문서 구조와 표를 추출하는 Docling도 소개했다. 실습의 [인덱싱 노트북](./practice/2.rag_basic/01_rag_offline.ipynb)은 PyMuPDF를 사용한다.
2. **검색 중** — 의미가 비슷한 표현은 벡터 검색이, 제품명·규정 번호처럼 정확한 표기가 중요한 질문은 BM25 같은 키워드 검색이 유리할 수 있다. 두 검색의 순위를 RRF로 합치거나 출처·날짜로 후보를 제한한다.
3. **검색 후** — Reranker로 질문과 후보 본문을 함께 평가한다. 중복이나 관련성이 낮은 청크를 줄이되, 답을 판단하는 데 필요한 조건과 예외가 함께 남는지 확인한다.
4. **답변 생성** — 검색 결과에 문서명과 쪽수를 붙이고 근거가 없을 때의 응답 규칙을 정한다. 검색된 자료가 부족하면 추가 검색이나 답변 보류로 연결한다.

## 2. 검색 평가와 생성 평가

### 2.1 정답 근거 3개 중 상위 5개에 2개가 포함된 경우

| 지표 | 계산 | 이 예시에서 알 수 있는 점 |
|---|---:|---|
| Hit@5 | 1 | 필요한 근거를 하나 이상 찾았다. |
| Recall@5 | 2/3 ≈ 66.7% | 필요한 근거 하나를 놓쳤다. |
| Precision@5 | 2/5 = 40% | 가져온 다섯 개 중 세 개는 관련 없는 결과다. |

여러 질문에서 Hit를 평균 내면 Hit Rate가 된다. 한 질문에 필요한 근거가 여럿이면 첫 번째 근거만 찾아도 Hit는 1이다. 예를 들어 신청 대상과 예외 조건을 함께 묻는 질문에서 대상만 찾았다면, Hit에 더해 Recall과 실제 답변까지 봐야 누락을 발견할 수 있다.

[평가 코드](./practice/2.rag_basic/rag_app/evaluate.py)는 파일명과 허용된 PDF 쪽수로 Hit@1과 Hit@k를 계산한다. 위의 Recall과 Precision은 강의자료의 계산 예시다. 같은 답을 뒷받침하는 대체 페이지와 서로 다른 필수 근거를 구분해야 평가 결과를 해석할 수 있다.

### 2.2 검색에 성공해도 답변이 틀리는 경우

| 평가 기준 | 확인할 질문 |
|---|---|
| Faithfulness | 생성한 답변의 각 주장을 검색 문맥에서 뒷받침할 수 있는가? |
| Answer Relevancy | 사용자가 물은 기간·대상·조건에 직접 답했는가? |
| Factual Correctness | 답이 원문과 검증된 사실에 부합하는가? |
| Semantic Similarity | 표현이 달라도 기준 답변과 의미가 비슷한가? |

예를 들어 ‘3일’이라고 적힌 청크가 검색됐는데 모델이 ‘2일’이라고 답한다면 최종 프롬프트에 그 근거가 전달됐는지 확인한다. 반대로 검색 단계부터 일정표의 일부만 보인다면 PDF 추출과 검색 순위부터 점검한다.

## 3. LangChain과 LangGraph의 역할

LangChain에서는 프롬프트, 모델, 출력 파서를 공통 실행 방식으로 연결한다. LCEL의 `prompt | llm | parser`는 앞 단계의 출력이 다음 단계로 전달되는 순서를 보여 준다. LangGraph에서는 이런 체인을 하나의 노드로 두고, 실행 중인 상태를 바탕으로 다음 노드를 선택할 수 있다.

| 구성 요소 | 문서 질의 서비스에 적용한 예 |
|---|---|
| State | 원래 질문, 검색에 사용할 질문, 후보 문서, 근거 충분 여부, 재시도 횟수, 답변 |
| Node | 검색, 근거 평가, 질문 재작성, 생성처럼 상태를 읽고 변경 사항을 반환하는 함수 |
| Edge | 검색 다음에 근거 평가를 실행하도록 고정한 연결 |
| Conditional Edge | 평가 결과와 재시도 횟수에 따라 생성·재검색·종료 중 하나를 선택하는 연결 |
| Reducer | 같은 상태 필드에 새 값이 들어올 때 덮어쓸지, 목록에 누적할지 정하는 규칙 |

### 근거가 부족할 때의 실행 흐름

```mermaid
flowchart TD
    A[질문 입력] --> B[문서 검색]
    B --> C{근거가 충분한가?}
    C -->|예| D[근거 기반 답변 생성]
    C -->|아니요| E{재시도 횟수가 2회 미만인가?}
    E -->|예| F[검색어 재작성 및 횟수 증가]
    F --> B
    E -->|아니요| G[근거 부족 안내]
    D --> H[종료]
    G --> H
```

강의자료의 조건부 라우팅 예시다. 최초 검색 이후 최대 두 번 더 검색할 수 있다. 재작성한 검색어는 원래 질문과 분리해 보관해야 최종 답변이 처음 질문에서 벗어났는지 확인하기 쉽다.

`StateGraph`에 노드와 연결을 등록하고 `compile()`로 실행 가능한 그래프를 만든다. LangGraph가 경로를 제어하고, Furiosa RNGD 엔드포인트는 요청받은 모델의 추론을 수행한다. 아래 FastAPI 예제에서는 검색과 생성을 Python 함수로 순서대로 호출한다. 위 재검색 루프는 별도의 설계 예시다.

## 4. FastAPI에서 요청이 처리되는 과정

### 4.1 프레임워크가 함수를 호출하는 시점

[기초 예제 main.py](./practice/fastapi_basic/main.py)에서 `@app.get(...)`은 HTTP 메서드와 경로를 함수에 연결한다. 서버가 요청을 받으면 FastAPI가 경로를 찾고, 매개변수를 변환·검증한 뒤 등록된 함수를 호출한다. 함수가 값을 반환하면 응답 모델을 적용해 클라이언트로 보낸다.

| 요청 | 함수가 받는 값 |
|---|---|
| `GET /items` | 예제에서 지정한 상품 번호와 이름 반환 |
| `GET /items/300?q=치킨` | 경로의 `item_id`는 정수 300, 쿼리의 `q`는 문자열 ‘치킨’ |
| `POST /user_info/` | JSON 본문을 `UserCreate`로 검증한 뒤 `UserResponse`로 응답 |
| `POST /user_info/100?q=사과` | 경로의 사용자 ID와 선택적 쿼리 값 전달 |

`UserCreate`는 비밀번호도 입력받지만 `UserResponse`에는 사용자명과 아바타 URL만 있다. 따라서 응답에 비밀번호가 포함되지 않는다. 예제에서는 `avatar_url`이 입력에서 선택 사항이고 출력에서는 필수이므로 재현할 때 유효한 URL을 함께 전달한다.

### 4.2 노트북을 RAG API로 나누기

[온라인 노트북](./practice/2.rag_basic/02_rag_online.ipynb)에서는 셀을 순서대로 실행한다. 서버에서는 매 요청마다 실행할 검색·생성 코드와 여러 요청이 공유할 설정·모델 연결을 분리한다.

| 모듈 | 역할 |
|---|---|
| [config.py](./practice/2.rag_basic/rag_app/config.py) | 환경 변수, 모델 ID, Chroma 경로, 기본 검색 개수 설정 |
| [models.py](./practice/2.rag_basic/rag_app/models.py) | 모델 클라이언트와 벡터 저장소 연결을 만들고 캐시로 재사용 |
| [schemas.py](./practice/2.rag_basic/rag_app/schemas.py) | 질문, 검색 옵션, 문서와 응답 형식 검증 |
| [retrieval.py](./practice/2.rag_basic/rag_app/retrieval.py) | 벡터 검색, 출처 필터, 선택적 재정렬 |
| [generation.py](./practice/2.rag_basic/rag_app/generation.py) | 문맥 구성, 일반 답변과 스트리밍 답변 생성 |
| [main.py](./practice/2.rag_basic/rag_app/main.py) | 서버 시작 시 DB 확인, 요청별 함수 연결과 응답 처리 |

### 4.3 같은 질문으로 검색과 답변 비교하기

```json
{
  "question": "CES Foundry는 며칠 동안 운영되나?",
  "k": 4,
  "use_rerank": true,
  "source": "samilpwc_ces2027-preview.pdf"
}
```

| API | 확인할 내용 |
|---|---|
| `GET /health` | 저장된 청크 수와 사용 중인 모델 |
| `GET /sources` | 필터에 사용할 실제 파일명과 문서별 청크 수 |
| `POST /search` | 답변을 생성하기 전 문서명, 쪽수, 본문, 점수 |
| `POST /ask` | 질문과 최종 답변. 검색한 문맥은 서버 터미널에서 확인 |
| `POST /ask/stream` | 줄마다 JSON 한 개를 보내는 NDJSON 형식의 토큰 이벤트와 완료 이벤트 |
| `POST /ask/no-rag` | `question`만 보내 검색을 생략한 결과와 비교 |

기본 검색 개수는 4개이며 1\~20개를 허용한다. 재정렬이 꺼져 있으면 코사인 거리가 **작을수록** 가깝다. 재정렬을 켜면 후보 20개를 가져와 관련도 점수가 **높은** 순으로 k개를 선택한다. 두 점수는 척도와 방향이 달라 수치 자체를 비교할 수 없다.

먼저 `/search`에서 7쪽의 ‘3일’이라는 문구가 포함되는지 확인하고, 같은 요청을 `/ask`에 보내 답변과 인용 쪽수를 대조한다. 생성 모듈은 모델이 표시한 청크 번호를 실제 문서명과 쪽수로 치환한다. 출처가 맞더라도 해당 문장에 답을 뒷받침하는 근거가 있는지 별도로 확인한다.

## 5. AI 코딩 실습 | 요구사항에서 구현까지

오후에는 기존 RAG 노트북을 웹 서비스로 옮기는 과정을 예로 들어 작업을 세 단계로 나눴다. 강의에서 소개한 3-file system은 단계별 지침을 분리하고, 앞 단계에서 검토한 결과물을 다음 단계에 넘기는 방식이다.

| 단계 | 남길 결과물 | RAG 챗봇에 적용할 내용 |
|---|---|---|
| 요구사항 정의 | PRD | 사용자, 입력 문서, 답변·출처 형식, 근거 부족 처리, Python·uv·FastAPI 등 개발 환경 |
| 작업 분해 | 상위·하위 작업 목록 | 환경 확인 → 인덱스 확인 → 검색 API → 답변 생성 → 테스트 → 화면 연결 |
| 단위 작업 실행 | 구현 코드와 확인 기록 | 한 작업을 완료할 때마다 변경 파일, 실행 결과, 남은 오류를 확인하고 다음 작업으로 진행 |

예를 들어 “RAG 웹앱을 만들어줘”만 전달하면 기존 Python 코드와 다른 기술로 구현될 수 있다. 먼저 수정할 폴더와 재사용할 함수, 사용할 패키지와 버전, 결과를 확인할 방법을 정한다. 백엔드에서 검색 결과와 출처가 맞는지 확인한 뒤 프런트엔드를 붙이면 화면과 검색 로직 중 어디에서 오류가 났는지 구분하기 쉽다.

## 6. 실행 순서

저장소 최상위 폴더에서 PowerShell을 열고 시작한다.

```powershell
cd .\20261224\practice
uv sync --locked
if (!(Test-Path .env)) { Copy-Item .env_example .env }
code .
```

[환경 변수 예시](./practice/.env_example)에서 복사한 `.env`에 `RNGD_API_KEY`를 입력한다. `RNGD_BASE_URL`은 `/v1`까지 지정하고 `RNGD_MODEL`에는 사용할 모델 ID를 넣는다. Tavily 검색 예제만 별도의 `TAVILY_API_KEY`가 필요하다. 노트북은 VS Code에서 프로젝트의 `.venv` 커널을 선택한다.

**FastAPI 기초 예제**는 다음 명령으로 실행한다.

```powershell
uv run fastapi dev fastapi_basic/main.py
```

기초 예제를 실행했다면 Ctrl+C로 종료한 뒤 같은 터미널에서 **RAG 서버**를 실행한다.

```powershell
cd .\2.rag_basic
uv run uvicorn rag_app.main:app --reload
```

[Swagger UI](http://127.0.0.1:8000/docs)에서 요청을 선택하고 **Try it out**으로 입력값을 바꾼 뒤 **Execute**를 누른다. 서버를 종료한 뒤 같은 폴더에서 아래 두 명령으로 재정렬 전후의 검색 결과를 비교할 수 있다.

```powershell
uv run python -m rag_app.evaluate --k 4
uv run python -m rag_app.evaluate --k 4 --rerank
```

| 증상 | 확인할 사항 |
|---|---|
| 벡터 저장소가 비어 있음 | [예제 DB](./practice/2.rag_basic/chroma_db/)와 `rag_basic` 컬렉션을 확인한다. 재생성이 필요하면 01번 노트북을 실행한다. 저장 셀은 기존 컬렉션을 초기화한다. |
| `No module named rag_app` | 현재 폴더가 `2.rag_basic`인지 확인한다. |
| 401 또는 모델 호출 실패 | 환경 변수와 모델 ID를 확인한 뒤 서버나 커널을 다시 시작한다. |
| 문서 검색 404 | `source`를 `/sources`의 파일명과 맞춘다. 전체 문서를 검색하려면 생략하거나 `null`로 둔다. |
| 재정렬 502 | `use_rerank=false`로 기본 검색을 먼저 확인한 뒤 재정렬 API 연결을 점검한다. |

## 7. 나머지 예제 파일

강의에서 설명한 개념을 추가로 확인할 수 있는 예제다. 각 노트북의 실행 여부와 별개로 파일별 용도를 정리했다.

| 폴더 | 파일별 내용 |
|---|---|
| [1.langchain_basic](./practice/1.langchain_basic/) | 01\~05는 모델 호출, 메시지, 파서와 Runnable 복습. 06은 Tool, 07은 Agent, 08은 프롬프트 구성, 09는 종합 문제와 예시 풀이 |
| [2.rag_basic](./practice/2.rag_basic/) | [data](./practice/2.rag_basic/data/)의 PDF 두 개로 인덱스를 만드는 01번과 검색·생성·평가를 수행하는 02번 |
| [3.langgraph_basic](./practice/3.langgraph_basic/) | 01은 그래프의 기본 실행, 02는 상태 덮어쓰기와 누적, 03은 순차·병렬 연결, 04는 조건부 분기와 반복 |
| [05 챗봇](./practice/3.langgraph_basic/05_langgraph_llm_chatbot.ipynb) · [06 도구 에이전트](./practice/3.langgraph_basic/06_langgraph_tool_agent.ipynb) | 대화 상태를 기억하는 챗봇과 모델이 도구를 선택하는 ReAct 예제 |
| [07-1 검색](./practice/3.langgraph_basic/07-1_langgraph_tavily_search_basic.ipynb) · [07-2 보고서](./practice/3.langgraph_basic/07-2_langgraph_tavily_report_pipeline.ipynb) | Tavily 검색 결과를 정리하고 뉴스 보고서를 생성하는 과정 |
| [07-3 검증](./practice/3.langgraph_basic/07-3_langgraph_tavily_advanced_loop.ipynb) · [07-4 요약](./practice/3.langgraph_basic/07-4_langgraph_tavily_summary_loop.ipynb) | 결과가 부족하면 검색어를 바꿔 재검색하는 흐름과 기사별 요약 노드 |

## 8. 검색 방식별 결과 비교하기

[실습 환경과 오류별 점검표](./practice/README.md)를 기준으로 모델 호출과 Chroma 검색을 먼저 확인한다. [추가 평가 실습](../labs/langgraph_modular_rag/2.rag_evaluation/)에서 검색 전략을 비교할 때는 질문 목록과 정답 근거, 반환 문서 수를 고정한다. 정답 문서가 처음 등장한 순위와 최종 답변이 인용한 문서를 따로 기록하면 검색 개선이 답변 개선으로 이어졌는지 확인할 수 있다.

표·이미지가 포함된 문서에는 [Docling 파싱](../labs/langgraph_modular_rag/3.docling_fire_inspection_pbl/), 법령의 조문 단위 검색에는 [Modular RAG](../labs/langgraph_modular_rag/5.modular_rag_law_pbl/)를 적용해 볼 수 있다. 이 예제들은 별도 환경에서 Qdrant를 사용하므로 [환경 준비](../labs/README.md#4-modular-rag와-agentic-rag)부터 진행한다.
