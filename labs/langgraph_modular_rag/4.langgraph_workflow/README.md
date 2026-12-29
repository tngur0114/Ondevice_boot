# 파트4 · LangGraph 워크플로와 웹 검색 도구 (4-1\~4-8차시)

LCEL 체인 같은 한 줄 파이프라인은 단계가 고정되어 있다. 파트4에서는 LangGraph(v1.x)가 **왜** 필요하고 **어떻게** 쓰는지를 개념부터 다진다.
State·Node·Edge를 익히고(4-1\~4-3), 웹 검색 도구로 병렬·순차·분기·반복 워크플로를 만든 뒤(4-4\~4-7), LLM이 도구를 고르는 웹 검색 에이전트로 마무리한다(4-8).

> 현재 정답(solution) 노트북만 있다. 수강생(student) 노트북은 코드가 확정된 뒤 만든다.

## 구성 원칙

- 파트4는 LangGraph 개념에 집중한다. RAG는 다루지 않고, 실습 소재는 웹 검색 도구(Tavily, 키가 없으면 DuckDuckGo)다.
- 4-1\~4-3차시는 API 없이 실행한다. 4-4차시부터 LLM과 웹 검색을 쓴다. **Qdrant는 쓰지 않는다.**
- 설정은 `common/config.py`, 그래프 출력·웹 검색 도구는 `common/tools.py`에서 불러온다. 웹 검색 함수는 4-4차시 노트북에서 처음 만들고 4-5차시부터 불러온다.

## 폴더

```
4.langgraph_workflow/
  01_langgraph_concept.ipynb ~ 07_loop_workflow.ipynb
  08_web_search_agent.ipynb
  data/
    web_questions.csv     실습 질문 12개와 라우팅 정답 (4-5~4-8차시)
    SOURCE.md
```

## 노트북

| 차시 | 노트북 | 내용 | API | 산출물 |
|---|---|---|---|---|
| 4-1 | `01_langgraph_concept` | 파이프라인의 한계, LCEL vs LangGraph, 첫 그래프 | 없음 | 첫 그래프, 설계 스케치 |
| 4-2 | `02_langgraph_components` | State·Node·Edge·StateGraph·START·END, 조립 5단계, 조립 오류 | 없음 | 조립 템플릿 |
| 4-3 | `03_state_management` | 덮어쓰기 규칙, reducer(`operator.add`, 직접 만든 reducer), MessagesState | 없음 | `merge_docs` reducer |
| 4-4 | `04_node_edge_parallel` | 도구(tool)와 `@tool`, 웹 검색 결과 맞추기, Fan-out/Fan-in, superstep, `add_sequence` | 웹 검색 | `search_web()`, 병렬 검색 그래프 |
| 4-5 | `05_sequential_workflow` | 검색어 만들기 → 웹 검색 → 답변 → 출처 정리, 개인정보 가리기 | LLM, 웹 검색 | 출처 달린 답변 순차 그래프 |
| 4-6 | `06_conditional_routing` | 규칙·LLM 분류, `add_conditional_edges`, 개인정보 검사 경로 | LLM, 웹 검색 | 질문 유형 라우팅 그래프 |
| 4-7 | `07_loop_workflow` | 루프, `recursion_limit`, 검색 → 충분성 판단 → 검색어 고치기 | LLM, 웹 검색 | 검색 충분성 루프 |
| 4-8 | `08_web_search_agent` | `bind_tools`, `ToolNode`, `tools_condition`, 반복 상한, 체크포인터, `create_agent` | LLM, 웹 검색 | 웹 검색 에이전트 |

## 준비

- `uv sync`로 패키지를 맞춘다. `langgraph`, `grandalf`, `langchain-tavily`, `ddgs`가 `pyproject.toml`에 들어 있다.
- 웹 검색: 루트 `.env`에 `TAVILY_API_KEY`가 있으면 Tavily, 없으면 DuckDuckGo를 쓴다(키 불필요). `WEB_SEARCH_PROVIDER`로 직접 고를 수도 있다. (`.env.example` 참고)
- 그래프 그림은 mermaid.ink(인터넷)를 쓴다. 막혀 있으면 ASCII 그림, 그것도 안 되면 Mermaid 문법으로 보여 준다.
- 웹 검색 결과는 실행할 때마다 달라질 수 있다. 저장된 출력과 다르더라도 정상이다.

## LangGraph v1 작성 규칙 (과정 전체 공통)

| 규칙 | 쓰는 방식 | 쓰지 않는 방식 |
|---|---|---|
| 시작점 | `builder.add_edge(START, "첫 노드")` | `set_entry_point()` |
| 에이전트 | 4-8: `ToolNode` + `tools_condition`으로 직접 조립, 참고로 `langchain.agents.create_agent` | `langgraph.prebuilt.create_react_agent` |
| 노드 반환 | 바꿀 값만 `dict`로 | State 직접 수정 |
| 분기 | `add_conditional_edges(노드, 라우팅 함수, path_map)` | path_map 생략 (그림에 길이 안 보인다) |
| 반복 | State의 횟수 + 최대값, `recursion_limit` | 종료 조건만 두기 |

## 불러오는 공유 코드

| 위치 | 이름 | 쓰는 차시 |
|---|---|---|
| `common/config.py` | `WEB_QUESTIONS_PATH`, `WEB_SEARCH_PROVIDER` | 4-4\~4-8 |
| `common/tools.py` | `show_graph(app)`: Mermaid PNG → ASCII → Mermaid 문법 순서로 시도 | 4-1\~4-8 |
| | `print_updates(app, inputs)`: 노드별 바뀐 값과 시간 출력, 최종 State 반환 | 4-5, 4-7 |
| | `make_search_tool`, `search_web`, `format_web_results` (**4-4차시에서 처음 만든다**) | 4-5\~4-8 |
| | `get_llm`, `enable_llm_cache` | 4-1\~4-8 |

## 이 파트의 독립성

- 파트4는 다른 파트의 코드·데이터·벡터DB 컬렉션 없이 실행된다. 함께 쓰는 것은 공통 설정·연결·출력 도구(`common/`)뿐이다.
- 4-1\~4-3은 API 없이, 4-4\~4-8은 LLM API와 웹 검색(Tavily 또는 DuckDuckGo)만 있으면 된다.

## 차시 간 연결

```
4-1 첫 그래프 → 4-2 조립 5단계 → 4-3 State·reducer·메시지 → 4-4 도구 + 병렬 검색
                                                                  ↓
4-5 순차(질문→출처 답변) → 4-6 분기(질문 유형) → 4-7 반복(검색어 고치기) → 4-8 웹 검색 에이전트
```
