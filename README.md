# Ondevice_boot

온디바이스 AI 고급 과정에서 로컬 LLM을 실행하고, 문서 검색과 답변 생성을 연결한 뒤, FuriosaAI RNGD에서 추론 성능을 측정했다. 날짜별 폴더에는 수업 기록과 실습 결과를, [실습 가이드](./labs/README.md)에는 환경별 실행 순서와 추가 예제를 정리했다.

## 프로젝트

**[전세보증금 반환 절차 내비게이터](./Project/README.md)**

Furiosa RNGD 기반 RAG 챗봇이다. 프로젝트 폴더에서 문서 전처리, 검색 DB 구축, 서버 실행과 답변 평가 과정을 확인할 수 있다.

## 수업 기록

| 날짜 | 주제 | 실습에서 확인한 문제 |
|---|---|---|
| [12.21](./20261221/README.md) | Ollama와 로컬 추론 | 모델 크기와 메모리 사용량은 어떻게 연결되는가? |
| [12.22](./20261222/README.md) | Transformer와 LangChain | 토큰 간 관계를 어떻게 계산하고 모델 출력을 다음 단계로 전달하는가? |
| [12.23](./20261223/README.md) | FlashAttention과 문서 검색 | 문서를 미리 색인하는 작업과 질문마다 실행하는 검색을 왜 분리하는가? |
| [12.24](./20261224/README.md) | RAG 평가와 FastAPI | 검색 실패와 답변 생성 오류를 어떻게 구분하는가? |
| [12.28](./20261228/README.md) | RNGD와 원격 개발 환경 | 원격 서버의 Python과 NPU를 어떻게 확인하는가? |
| [12.29](./20261229/README.md) | Qwen3-VL 동시 요청 벤치마크 | 처리량이 증가할 때 첫 토큰과 전체 응답 시간은 어떻게 달라지는가? |

## 실습 다시 실행하기

각 폴더의 `pyproject.toml`과 `uv.lock`을 기준으로 독립된 환경을 만든다. 아래 명령은 저장소를 처음 받을 때 한 번만 실행한다.

```bash
git clone https://github.com/tngur0114/Ondevice_boot.git
cd Ondevice_boot
```

| 사용할 수 있는 환경 | 시작할 실습 | 필요한 것 |
|---|---|---|
| 개인 PC | [Ollama와 웹 앱](./20261221/local_llm_basic/) | Python 3.12, uv, Ollama. React는 Node.js 추가 |
| 모델 API에 접속 가능한 PC | [LangChain → Chroma → LangGraph](./20261224/practice/) | OpenAI 호환 모델 주소와 인증 정보 |
| 문서 검색·평가 실험 | [Modular RAG](./labs/langgraph_modular_rag/) | Docker, Qdrant, 모델과 임베딩 API |
| RNGD Linux 서버 | [SDK → 서빙 → 벤치마크](./labs/gcu_rngd_ex/) | 할당된 NPU, 드라이버, Furiosa 런타임 |
| 이전 실습 환경 | [기존 RNGD 실습](./20261228/practice/) · [일차별 RNGD 실습과 Hermes](./labs/gg1th_rngd_lab/) | 각 버전의 설정 파일과 디렉터리 이름 확인 |

## 원격 실습 결과

[LangGraph 실행 노트북 10개](./20261229/langgraph/README.md)에서 상태와 분기, 챗봇, 도구 호출, 웹 검색과 검증 과정을 확인할 수 있다. [벤치마크 실행 환경](./20261229/practice/README.md)에는 2회분의 측정 로그와 대시보드를 모았다.

## 측정 결과 다시 보기

[실측 CSV](./20261229/results/rngd_results.csv)에는 Qwen3-VL-4B-Instruct의 동시 요청 수 7개 조건이 들어 있다. 입력과 출력 목표가 각각 1,024토큰일 때 동시 요청 1개에서 128개로 늘리자 전체 출력 처리량은 **103.90 → 2,656.87 tok/s**, 평균 응답 완료 시간은 **9.85 → 49.06초**로 늘었다.

다음 명령으로 NPU 없이 저장한 결과를 볼 수 있다. 대시보드에서 저장한 CSV와 최신 JSON을 선택할 수 있다.

```bash
uv run --with streamlit --with pandas --with altair streamlit run 20261229/practice/dashboard_compare.py
```

[추가 실습의 실행 순서와 오류 해결](./labs/README.md)에서 예제 데이터와 직접 측정한 결과의 차이, 환경 변수, 포트 설정을 확인할 수 있다.
