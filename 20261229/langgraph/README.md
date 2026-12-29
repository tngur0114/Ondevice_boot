# LangGraph 원격 실습

`/root/gcu_lab03/gcu_rngd_ex/2.langgraph_basic`에서 실행한 노트북 10개다. [강의 원본](../../labs/gcu_rngd_ex/2.langgraph_basic/)과 셀 내용이 같고 아래 파일에는 실행 당시의 출력이 남아 있다.

| 노트북 | 실행 결과와 관찰 |
|---|---|
| [01 숫자 계산](./01_langgraph_concept.ipynb) | `invoke`는 (5 + 10) × 2 = 30을 반환했다. `stream`은 다른 입력 3과 4에서 7 → 14의 중간 상태를 보여 줬다. |
| [02 상태 갱신](./02_langgraph_state.ipynb) | 기본 리스트는 `new_item`으로 대체됐다. `Annotated`와 덧셈 연산을 사용하면 `existing_item` 뒤에 새 항목이 남았다. |
| [03 노드와 에지](./03_langgraph_node_edge.ipynb) | 입력 문장을 소문자로 정리한 뒤 후속 노드가 정리된 값을 읽었다. 병렬 분기의 결과를 합산 노드로 모았다. |
| [04 조건부 분기](./04_langgraph_conditional_edge.ipynb) | VIP 주문은 전담 처리로, 일반 주문 500원은 최소 금액 1,000원 미달로 분기했다. |
| [05 멀티턴 챗봇](./05_langgraph_llm_chatbot.ipynb) | 사용자 질문을 기록에 추가하고 `invoke`가 반환한 `messages`를 다음 턴으로 넘겼다. 일부 긴 생성 결과는 문장 중간에서 끝났다. |
| [06 도구 호출](./06_langgraph_tool_agent.ipynb) | 모델이 `multiply(12, 8)`을 호출해 96을 얻었다. 제주 날씨는 실습 함수에 지정된 예시 값이다. |
| [07-1 Tavily 검색](./07-1_langgraph_tavily_search_basic.ipynb) | ‘2027년 인공지능 트렌드 전망’으로 검색 결과 5건을 받았다. |
| [07-2 보고서 생성](./07-2_langgraph_tavily_report_pipeline.ipynb) | 검색한 자료를 바탕으로 제목과 본문을 갖춘 보고서를 생성했다. |
| [07-3 검색 검증](./07-3_langgraph_tavily_advanced_loop.ipynb) | 첫 검색 결과가 충분하다고 판정해 검색 1회로 종료했다. 재검색은 조건부 경로다. |
| [07-4 기사 요약과 검증](./07-4_langgraph_tavily_summary_loop.ipynb) | 기사 요약을 검증한 뒤 유효한 요약이 3개 이상이라 보고서 작성 노드로 이동했다. |

## 실행 순서

1. [RNGD 실습 환경](../../labs/gcu_rngd_ex/)에서 `uv sync --locked`를 실행하고 VS Code에서 그 환경의 Python 3.12 커널을 선택한다.
2. 01~04는 로컬 상태 변화를 확인한다. 05부터는 모델 ID와 주소를 맞춘다. 06은 도구 호출을 지원하는 모델 서버가 필요하다.
3. 노트북이 `../.env`를 읽으므로 실행 디렉터리를 이 폴더로 두고 [설정 예시](../../labs/gcu_rngd_ex/.env_example)를 복사해 `20261229/.env`를 만든다. `RNGD_BASE_URL`, `RNGD_MODEL`, `RNGD_API_KEY`와 검색용 `TAVILY_API_KEY`를 개인 환경에 입력한다.
4. 07-1부터 07-4까지 검색 결과, 요약, 검증 피드백과 검색 횟수를 비교한다. 검색 시점과 모델에 따라 보고서가 달라지며 생성한 전망은 검증된 사실로 간주하지 않는다.

07-3은 검색 문서를 곧바로 검증하고 07-4는 문서별 요약을 먼저 만든다. 후자의 경우 검색 건수가 많아도 유효한 요약이 부족하면 재검색할 수 있다. 두 방식의 차이는 다음 노드로 넘기기 전에 어떤 데이터를 검사하느냐에 있다.
