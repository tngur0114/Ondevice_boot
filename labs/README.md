# 실습 다시 실행하기

예제별로 필요한 장비가 다르다. 모델을 직접 올릴 수 없을 때는 접속 가능한 모델 API를 이용하거나 [기존 벤치마크 결과](../20261229/results/rngd_results.csv)를 분석할 수 있다. 이 폴더의 예제 출력과 체크포인트는 [강사님](https://github.com/magpia000)이 제공한 자료다. 실습 파일은 원래 폴더 구조를 유지했다.

| 원본 저장소와 기준 커밋 | 이 저장소의 위치 |
|---|---|
| [local_llm_basic](https://github.com/magpia000/local_llm_basic) · `c4fcba9` | [../20261221/local_llm_basic](../20261221/local_llm_basic/) |
| [local_llm_rngd](https://github.com/magpia000/local_llm_rngd) · `42abe89` | [../20261224/practice](../20261224/practice/) |
| [gcu_rngd_ex_old](https://github.com/magpia000/gcu_rngd_ex_old) · `9f3fbcb` | [../20261228/practice](../20261228/practice/) |
| [gcu_rngd_ex](https://github.com/magpia000/gcu_rngd_ex) · `1be9721` | [./gcu_rngd_ex](./gcu_rngd_ex/) |
| [gg1th_rngd_lab](https://github.com/magpia000/gg1th_rngd_lab) · `e31c11c` | [./gg1th_rngd_lab](./gg1th_rngd_lab/) |
| [langgraph_modular_rag](https://github.com/magpia000/langgraph_modular_rag) · `2dd294d` | [./langgraph_modular_rag](./langgraph_modular_rag/) |

## 1. 환경 준비

아래 각 실습의 첫 번째 `cd`는 저장소 최상위에서 시작한다. 한 실습을 마치고 다른 실습으로 넘어갈 때는 새 터미널을 연다. Python 3.12와 uv를 사용하며, VS Code에서는 해당 프로젝트의 `.venv`를 노트북 커널로 선택한다.

- 처음 설치할 때 `uv sync --locked`로 잠금 파일과 설정이 맞는지 확인한다. 설치 오류가 나면 Python 버전과 운영체제, 패키지 인덱스부터 확인한다.
- 환경 파일은 해당 폴더에 `.env`가 없을 때만 예시를 복사한다. PowerShell에서는 `Copy-Item .env.example .env`, Bash에서는 `cp .env.example .env`를 쓴다. 원본 이름이 `.env_example`이나 `.env.sample`인 곳은 파일명에 맞춘다.
- 키는 개인 `.env`에만 기록한다. 모델 API를 호출하는 셀은 비용이 발생할 수 있다. 모델과 임베딩 제공자를 확인하고 작은 입력으로 먼저 테스트한다.

## 2. Ollama와 웹 앱

[첫날 실습](../20261221/README.md)의 Qwen 예제와 [강사님 원본](../20261221/local_llm_basic/README.md)의 첫 스크립트는 모델 설정이 다르다. 원본 `1.ollama_test.py`는 `exaone3.5:2.4b`를 요청한다. Ollama 서비스가 실행 중인지 확인한 후 다음 순서로 실행한다.

```bash
cd 20261221/local_llm_basic
uv sync --locked
ollama list
ollama pull exaone3.5:2.4b
uv run python ollama_basic/1.ollama_test.py
```

생성된 설명이 출력되면 같은 폴더에서 아래 예제 중 하나를 선택한다.

| 폴더 | 실행 방법 | 확인할 동작 |
|---|---|---|
| [fastapi_basic](../20261221/local_llm_basic/fastapi_basic/) | 폴더에서 `uv run fastapi dev main.py` | `/docs`에서 요청 본문과 반환값 비교 |
| [todos_app](../20261221/local_llm_basic/todos_app/) | 폴더에서 `uv run fastapi dev main.py` | 할 일을 추가하고 새로 고침한 뒤 SQLite에 남는지 확인 |
| [react_basic](../20261221/local_llm_basic/react_basic/) | 폴더에서 `npm install` 후 `npm run dev` | 브라우저에서 버튼을 눌러 상태 변경 확인 |

## 3. LangChain, Chroma, LangGraph

12월 22일과 23일 폴더에는 해당 수업에서 다룬 파일만 있다. 처음부터 끝까지 이어서 실행할 때는 [12월 24일 통합본](../20261224/practice/README.md)을 사용한다.

```bash
cd 20261224/practice
uv sync --locked
uv run python -c "import langchain, langgraph, langchain_chroma, fastapi"
```

1. `.env_example`을 `.env`로 복사해 `RNGD_BASE_URL`을 `/v1`까지 입력하고 `RNGD_API_KEY`, `RNGD_MODEL`을 설정한다. 07번 Tavily 검색 실습에는 `TAVILY_API_KEY`도 필요하다.
2. [LangChain](../20261224/practice/1.langchain_basic/) 01\~05에서 호출과 출력 파싱을 확인하고 06\~09에서 도구, 에이전트, 프롬프트를 연습한다. 09번 문제를 푼 뒤 같은 폴더의 해설과 비교한다.
3. [RAG](../20261224/practice/2.rag_basic/)에서 01번으로 PDF를 분할하고 Chroma 인덱스를 만든 뒤 02번으로 검색한다. 포함된 DB를 보존하려면 복사본에서 재색인한다.
4. 위 터미널에서 `cd 2.rag_basic` 후 `uv run uvicorn rag_app.main:app --reload --port 8001`을 실행한다. [API 문서](http://127.0.0.1:8001/docs)에서 `GET /sources`의 문서명을 확인한다. 같은 질문에 `use_rerank`만 바꿔 결과 순위를 비교한다.
5. [LangGraph](../20261224/practice/3.langgraph_basic/) 01\~04에서 상태와 조건부 분기를 확인하고 05\~07에서 대화, 도구 호출, 웹 검색, 보고서 작성 및 재검색 흐름을 연결한다.

검색 결과에 정답 근거가 없다면 문서 분할·임베딩·순위 문제부터 살펴본다. 근거가 검색됐는데도 답변이 틀리면 실제로 프롬프트에 들어간 문서와 답변의 출처를 대조한다.

## 4. Modular RAG와 Agentic RAG

[환경 점검](./langgraph_modular_rag/teaching_kit/환경점검가이드.md)과 [대체 모델 설정](./langgraph_modular_rag/teaching_kit/대체모델_가이드.md)을 확인한다. Docker를 시작하고 `.env.example`을 `.env`로 복사한다. 사용 가능한 `LLM_MODEL`, `OPENAI_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`을 지정한다. 임베딩 모델을 변경하면 새 벡터 차원에 맞춰 컬렉션도 다시 만든다.

```bash
cd labs/langgraph_modular_rag
uv sync --locked
docker compose up -d
docker compose ps
uv run jupyter lab
```

[Qdrant 대시보드](http://127.0.0.1:6333/dashboard)에서 컬렉션과 포인트 수를 확인한다. 작업을 마치면 Jupyter를 종료하고 같은 폴더에서 `docker compose stop`으로 데이터 볼륨을 유지한 채 서버를 멈춘다.

| 순서 | 실습 | 확인할 결과 |
|---|---|---|
| 0 | [LangChain](./langgraph_modular_rag/0-1.langchain_basic/) → [Naive RAG](./langgraph_modular_rag/0-2.naive_rag/) | 문서 로딩, 분할, 임베딩, FAISS 검색을 연결해 질문과 근거 확인 |
| 1 | [Advanced RAG](./langgraph_modular_rag/1.advanced_rag/) | 같은 질문으로 벡터 검색, BM25, RRF 순위 결합, 재정렬 결과 비교 |
| 2 | [RAG 평가](./langgraph_modular_rag/2.rag_evaluation/) | 같은 평가셋에 검색 지표와 답변 평가를 각각 적용 |
| 3 | [Docling 문서 처리](./langgraph_modular_rag/3.docling_fire_inspection_pbl/) | 세대점검 매뉴얼의 표와 그림이 추출 결과에 보존되는지 원문과 대조 |
| 4 | [LangGraph 워크플로](./langgraph_modular_rag/4.langgraph_workflow/) | 검색이 충분할 때의 종료 경로와 재검색 경로 비교 |
| 5 | [법령 Modular RAG](./langgraph_modular_rag/5.modular_rag_law_pbl/) | 검색 모듈을 조합하고 조문 근거와 API 응답 확인 |
| 6 | [법령 Agentic RAG](./langgraph_modular_rag/6.agentic_rag_law_pbl/) | 검색 결과 교정, 답변 검증, 사람의 확인이 필요한 시점 비교 |

[common](./langgraph_modular_rag/common/)은 공통 설정, [rag_modules](./langgraph_modular_rag/rag_modules/)는 재사용하는 검색·생성 모듈, [checkpoints](./langgraph_modular_rag/checkpoints/)는 단계별 스냅샷과 평가 결과다. 스냅샷 파일을 복사하는 것만으로 Qdrant에 컬렉션이 등록되지는 않는다. 각 파트의 README에 따라 복원하거나 색인 노트북을 실행한다.

법령 실습에서 색인을 구성한 후 `5.modular_rag_law_pbl` 폴더로 이동해 `uv run uvicorn api.main:app --reload --port 8002`로 실행하고 [Swagger UI](http://127.0.0.1:8002/docs)에서 확인한다.

## 5. RNGD 실습 순서

[현재 실습본](./gcu_rngd_ex/)은 Python 3.12, Linux x86-64 환경을 대상으로 한다. 전용 SDK와 NPU가 필요한 단계는 장비가 배정된 서버에서 실행한다. [12월 28일 버전](../20261228/practice/)과 [일차별 버전](./gg1th_rngd_lab/)의 번호가 달라 아래에서는 현재 실습본의 실제 폴더명을 사용한다.

```bash
cd labs/gcu_rngd_ex
uv sync --locked
uv run python check_env.py
furiosa-smi info
furiosa-smi ps
furiosa-llm version
uv run hf cache ls --no-truncate | grep furiosa-ai
```

### 장치에서 직접 추론하기

[SDK 실습](./gcu_rngd_ex/1_furiosa_sdk/)의 설명에는 `team_config.example.sh`가 나오지만 [day02_config.py](./gcu_rngd_ex/1_furiosa_sdk/day02_config.py)는 같은 폴더의 `.env`를 읽는다. `.env.sample`을 복사한 뒤 `TEAM_NPU_DEVICE=npu:__`의 밑줄을 배정받은 번호로 바꾸고 `FURIOSA_MODEL_ID`를 확인한다. 장치가 이미 사용 중이면 서버 담당자와 시간을 조정한다.

```bash
cd 1_furiosa_sdk
uv run 00_preflight.py
uv run 01_first_inference.py
uv run 02_batch_inference.py --batch-size 1 --output A_batch1.jsonl
uv run 02_batch_inference.py --batch-size 3 --output B_batch3.jsonl
uv run 03_sampling_experiment.py --output sampling_results.csv
```

같은 입력 묶음에 배치 크기만 바꿔 전체 처리 시간과 응답 내용을 비교한다. 샘플링 실험에서는 조건별 출력이 얼마나 반복되는지 살펴본다. 직접 추론 프로세스가 종료된 후 서빙을 시작한다.

### API 서버와 클라이언트

이미 모델 서버가 실행 중이면 서버 기동 단계를 건너뛴다. [3_npu_api](./gcu_rngd_ex/3_npu_api/)의 `.env.example`을 해당 폴더의 `.env`로 복사한다. `TEAM_NPU_DEVICE`, `TEAM_SERVER_PORT`, `MODEL_ID`를 설정하고 `OPENAI_BASE_URL`의 포트를 접속 위치에 맞춘다. 원격 터미널에서는 서버 포트, PC에서 SSH 터널을 쓰면 로컬 전달 포트를 쓴다.

```bash
# 터미널 A · 저장소 최상위에서 시작
cd labs/gcu_rngd_ex/3_npu_api
source .env
bash 01_check_server.sh
bash 02_run_llm_server.sh
```

```bash
# 터미널 B · 같은 서버에서 시작
cd labs/gcu_rngd_ex/3_npu_api
source .env
curl -fsS "$OPENAI_BASE_URL/models"
uv run 03_api_client.py
uv run 04_streaming_chat.py
uv run 05_multiturn_chat.py
```

단일 요청이 성공하면 스트리밍에서 토큰이 나뉘어 도착하는지, 멀티턴에서 이전 질문을 기억하는지 확인한다. [0_npu_chat_test](./gcu_rngd_ex/0_npu_chat_test/)의 메모리 계산과 텍스트·이미지 대화도 실습할 수 있다. 대화 스크립트에는 주소와 모델명이 직접 들어 있으므로 서버 포트와 모델 ID를 맞추고 8B 예제의 모델명 끝 공백도 제거한다.

### 동시 요청과 프리픽스 캐시

[4_benchmark_test](./gcu_rngd_ex/4_benchmark_test/)에서 별도의 `.env.example`을 복사해 위 서버와 동일한 모델·주소·인증 정보를 지정한다. 예제 CSV를 보존하려면 `results`의 복사본을 먼저 만든다.

```bash
cd labs/gcu_rngd_ex/4_benchmark_test
uv run 02_check_metrics.py
uv run 03_concurrency_benchmark.py --repeats 3 --max-tokens 64
uv run 05_visualize_results.py
uv run streamlit run 06_dashboard.py
```

[프리픽스 캐시 실험](./gcu_rngd_ex/4_benchmark_test/04_prefix_cache_benchmark.py)의 `--mode off`와 `--mode on`은 측정 조건을 기록하는 인자다. 서버 설정은 따로 바꿔야 한다. [실습 안내](./gcu_rngd_ex/4_benchmark_test/DAY04.실습내용.md)에 따라 캐시를 끈 서버에서 첫 명령을 실행하고, 캐시를 켠 서버로 재시작한 뒤 두 번째 명령을 실행한다. 공용 서버는 담당자와 합의한 시간에만 재시작한다.

```bash
uv run 04_prefix_cache_benchmark.py --mode off --repeats 3 --max-tokens 48
uv run 04_prefix_cache_benchmark.py --mode on --repeats 3 --max-tokens 48
```

같은 접두사가 반복될 때 캐시 적중 횟수와 첫 토큰 지연이 함께 바뀌는지 확인한다. 메트릭이 제공되지 않으면 적중 횟수를 0으로 해석하지 않는다. 두 조건의 CSV가 생성되면 시각화 스크립트를 다시 실행한다.

### 추가 실습

| 자료 | 실습 내용 |
|---|---|
| [LangGraph](./gcu_rngd_ex/2.langgraph_basic/) | 프로젝트 루트의 `.env_example`을 기준으로 RNGD와 Tavily를 설정한다. 상태 갱신, 조건부 연결, 검색과 보고서 생성 과정을 번호 순서대로 실행한다. |
| [FXB](./gcu_rngd_ex/5_fxb_ex/) | 실행 번들의 모델 정보와 호환성, 캐시 조회 전후 상태를 `logs`의 예시와 비교한다. 이전 버전에서는 폴더명이 `4_fxb_ex`다. |
| [다중 에이전트](./gcu_rngd_ex/5_nup_agent/) | 이 폴더의 `.env.example`에서 `MODEL_BASE_URL`, `MODEL_ID`와 필요한 API 키를 설정한다. 가상 이력서로 순차 실행, 하이브리드 실행, Supervisor 라우팅을 비교한다. |
| [Hermes](./gg1th_rngd_lab/day5_hermes_ex/hermes실습.md) | 프로필과 게이트웨이 상태를 조회하는 명령 모음이다. 프로필 설정이나 재시작은 별도 개인 환경에서 연습한다. |

## 6. 실행 오류 점검

| 증상 | 확인 순서 |
|---|---|
| 모듈을 찾지 못함 | 현재 폴더의 `pyproject.toml` → `uv run python -c "import sys; print(sys.executable)"` → 노트북 커널 확인 |
| 401 또는 모델 조회 실패 | 현재 실습의 환경 변수 이름 → 키 설정 여부 → `/v1/models`의 정확한 ID와 끝 공백 확인 |
| 검색 결과가 비어 있음 | 원문 로딩 → 청크 수 → 임베딩 차원 → 저장 경로와 컬렉션명 순서로 확인 |
| 포트 충돌 | 모델 서버와 RAG API에 다른 포트를 지정하고 클라이언트의 기본 URL도 변경 |
| 이전 설정이 계속 사용됨 | 새 터미널에서 환경 파일을 읽고 노트북 커널을 재시작한 뒤 첫 셀부터 실행 |
