# 파트6 · Agentic RAG 법령 PBL (6-1\~6-8차시)

파트5의 Modular RAG로도 **끝까지 답하지 못한 법령 질문**에서 출발한다.
도구 사용(에이전트)과 자기 교정(CRAG, Self-RAG), 질문 라우팅, 사람 확인으로 해결한 뒤 같은 평가셋으로 비교·결정한다.

> 현재 정답(solution) 노트북만 있다. 수강생(student) 노트북은 코드가 확정된 뒤 만든다.
> 파트5(법령 Modular RAG)와 같은 법령·평가셋을 쓴다. 6-1·6-2차시는 파트5를 들은 반을 위한 짧은 복습이다(합쳐서 50분). 파트5를 듣지 않은 반은 5-1\~5-3차시를 먼저 한다.

## 구성 원칙

- 6-1에서 **파트5에 남은 실패를 먼저 본다**. 이후 차시는 '다음 행동을 고르는 문제'를 하나씩 해결한다.
- 에이전트(6-4, LLM이 도구를 선택함)와 워크플로(6-5\~6-7, 개발자가 경로를 정하고 LLM이 분류·검사함)를 모두 만들고, 6-8에서 평가로 고른다. 6-7은 6-4 에이전트를 직접 통합하는 구조가 아니라 CRAG·Self-RAG·라우팅·사람 확인을 결합한 워크플로다.
- 앞 파트 코드는 고치지 않고 불러 쓴다. 공유 RAG 노드(`retrieve_node`, `refuse_node`)가 CRAG·Self-RAG·통합 그래프의 부품이 된다.
- 파트6 기법 코드는 처음 만드는 차시의 노트북에서 정의한다. 아직 모듈로 묶지 않았다. 뒤 차시는 0절 '앞 차시 코드 다시 정의하기'에서 같은 셀을 다시 실행한다. 법령 파서는 파트5 모듈(`rag_modules/law_parsing.py`)을 그대로 쓴다. 학습용 코드는 노트북 안에서 유지한다.
- 검색 알고리즘·에이전트 루프·사람 확인은 라이브러리(LangChain `create_agent`·미들웨어, LangGraph `interrupt`)를 쓰고 원리는 개념 절에서 설명한다.

## 폴더

```
6.agentic_rag_law_pbl/
  01_law_rag_limits.ipynb ~ 08_evaluation_presentation.ipynb
  data/
    AI기본법_법률_2026-07-21시행.xml        현행 법률 (법제처 OpenAPI 본문 XML)
    AI기본법_시행령_2026-08-20시행.xml      현행 시행령
    AI기본법_법률_2027-04-21시행예정.xml    공포 후 시행 전 개정 법률 (실습 문제용)
    law_eval_set.csv                       평가셋 24문항
    SOURCE.md                              출처·기준일·이용 조건
```

## 노트북

| 차시 | 노트북 | 내용 | API·Qdrant | 산출물 |
|---|---|---|---|---|
| 6-1 | `01_law_rag_limits` | (복습 30분) 파트5 레시피로도 남은 실패, 워크플로 vs 에이전트, Agentic RAG 패턴 지도 | Qdrant, LLM | 남은 실패 정리표, 목표 그래프 |
| 6-2 | `02_law_parsing_chunking` | (복습 20분) 5-2차시 파서로 지식베이스 만들기, 도구가 쓸 조문 metadata(번호·위임·참조·시행일) | Qdrant, 임베딩 | `p6_law_article` |
| 6-3 | `03_law_tools` | 조회(payload 필터) vs 검색, `@tool` 설명서 설계, `content_and_artifact`, `bind_tools` | Qdrant, LLM | `LAW_TOOLS` (도구 3개) |
| 6-4 | `04_create_agent` | ReAct, `create_agent`, 호출 제한 미들웨어, 과정 추적, `graph_rag`와 비교 | Qdrant, LLM | `agent_rag()` |
| 6-5 | `05_corrective_rag` | CRAG 세 판정, 지식 정제, 참조 조문 보강, 재검색 루프 | Qdrant, LLM | `crag_rag()` |
| 6-6 | `06_self_rag` | 반성 토큰 → 검사 노드, 근거성·유용성, 다시 생성·재검색 | Qdrant, LLM | `self_rag()` |
| 6-7 | `07_agentic_rag_integration` | Adaptive 라우팅, CRAG + Self-RAG 통합, `interrupt`·checkpointer 사람 확인, 코드 정리 | Qdrant, LLM | `law_agentic_rag()` |
| 6-8 | `08_evaluation_presentation` | ranx 검색 비교, 5개 방식 오류 유형·비용 비교, RAGAS, 결정 기록, 발표·교육 적용 계획 | Qdrant, LLM, 평가 | `checkpoints/part6/*.csv`, 결정 기록서 |

## 준비

- `uv sync`. 파트6에 새 패키지는 없다. (`langchain`의 `create_agent`·미들웨어, `langgraph`의 checkpointer·`interrupt`, `ranx`, `ragas`는 이미 `pyproject.toml`에 있다)
- `common/config.py`의 **파트5 블록**(LAW_* 경로·도메인, 파트5·6이 함께 쓴다)과 **파트6 블록**(PART6_DATA, COLLECTION_LAW)이 필요하다.
- 6-1차시는 파트5 결과(`checkpoints/part5/recipe_compare.csv`, `p5_law_article`)를 쓴다. 컬렉션이 없으면 `checkpoints/part5/`의 스냅샷에서 자동 복원된다.
- 6-3\~6-8차시는 `p6_law_article`이 필요하다. 없으면 `checkpoints/part6/p6_law_article.snapshot`에서 자동 복원된다.
- 6-7의 `law_agentic_rag()`는 기본적으로 사람 확인 시 승인 대기 상태와 `thread_id`를 반환한다. `resume_law_agentic_rag()`로 재개하고, 6-8 비교 평가에서만 `auto_approve=True`를 명시한다. `InMemorySaver`는 영구 저장소가 아니다.
- 재순위화(BGE)는 6-8차시 검색 비교에서만 쓴다. 나머지 차시는 하이브리드 검색(`LAW_CONFIG`)만 쓴다.

## 불러오는 공유 코드

| 위치 | 이름 | 쓰는 차시 |
|---|---|---|
| `common/config.py` | `LAW_ACT_XML`, `LAW_DECREE_XML`, `LAW_ACT_NEXT_XML`, `LAW_EVAL_SET_PATH`, `LAW_DOMAIN_*`, `COLLECTION_LAW` | 6-1\~6-8 |
| `common/tools.py` | `ensure_collection`, `create_snapshot`, `save_documents_jsonl`, `show_graph`, `print_updates`, `point_to_document` | 6-1\~6-8 |
| `rag_modules/law_parsing.py` | `split_law_articles`, `read_law_xml`, `add_law_user_words` (5-2차시) | 6-2\~6-8 |
| `rag_modules/law_retrievers.py` | `prepare_law_search`, `fetch_law_docs` (5-3차시) | 6-1 |
| `rag_modules/law_modular.py` | `law_rag`, `RECIPES` (5-6차시) | 6-1 |
| `rag_modules/indexing.py` | `build_dense_collection` (2-7차시) | 6-2 |
| `rag_modules/pipeline.py` | `RAGConfig`, `retrieve_docs`, `get_resources`, `NO_ANSWER` (1-8), `set_domain` (공유 도메인 설정) | 6-3\~6-8 |
| `rag_modules/evaluation.py` | `contains_any`, `is_refusal`, `classify_case`, `load_eval_set`, `hit_at_k`, `make_qrels`, `make_run` | 6-1, 6-4\~6-6, 6-8 |
| `rag_modules/graph_rag.py` | `graph_rag`, `retrieve_node`, `refuse_node` (비교용 공유 RAG 모듈) | 6-4\~6-8 |

`graph_rag()`는 현재 4-8차시의 웹 검색 에이전트와 별개인 비교용 기준선이다.

## 차시 간 연결

```
5-7 남은 실패 ─→ 6-1 실패 복습 ─→ 6-2 지식베이스 ─→ 6-3 도구 ─┬→ 6-4 에이전트(create_agent) ─────────┐
                                                           └→ 6-5 CRAG ─→ 6-6 Self-RAG ─→ 6-7 통합 ─┴→ 6-8 평가·결정·발표
```

## 다른 법령·규정으로 바꾸기

법제처 OpenAPI에서 받은 다른 법령 XML(`lawService.do`, `target=eflaw`, `type=XML`)이면 코드는 그대로다. 5-1차시의 MST·시행일자만 바꿔 받는다. 바꿀 곳은 세 군데다.
1. `common/config.py`: 파트5 블록의 파일 경로·도메인 이름·용어·관점, 파트6 블록의 컬렉션 이름
2. `rag_modules/law_parsing.py`의 `LAW_USER_WORDS`
3. 도구 docstring의 법령 이름, 6-7차시 `ROUTE_PROMPT`의 범위 설명
