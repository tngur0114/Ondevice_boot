# LangGraph 기반 Modular RAG 실습

LangChain 기초와 Naive RAG에서 시작해 Advanced RAG, RAG 평가, 복합 문서 파싱(Docling), LangGraph 워크플로, Modular RAG, Agentic RAG까지 차례로 만드는 노트북 실습 저장소입니다.

## 학습 구성

| 파트 | 폴더 | 내용 | 노트북 |
|---|---|---|---|
| 0-1 | [0-1.langchain_basic](0-1.langchain_basic/) | LangChain 기초: 모델 호출, 프롬프트, 출력 파서, LCEL, 도구, 에이전트 | 8개 |
| 0-2 | [0-2.naive_rag](0-2.naive_rag/) | Naive RAG: 문서 로딩, 분할, 임베딩, FAISS, Retriever, 파이프라인 | 7개 |
| 1 | [1.advanced_rag](1.advanced_rag/README.md) | 질의 변환, Multi-Query, BM25, 하이브리드 검색(RRF), 재순위화 | 8개 |
| 2 | [2.rag_evaluation](2.rag_evaluation/README.md) | 평가셋, 검색 지표, LLM 채점, RAGAS, 전략 비교와 튜닝 | 9개 |
| 3 | [3.docling_fire_inspection_pbl](3.docling_fire_inspection_pbl/README.md) | PBL: 공동주택 세대점검 매뉴얼 QA (Docling 표·OCR·그림 설명) | 6개 |
| 4 | [4.langgraph_workflow](4.langgraph_workflow/README.md) | LangGraph State·분기·반복, 웹 검색 에이전트 | 8개 |
| 5 | [5.modular_rag_law_pbl](5.modular_rag_law_pbl/README.md) | PBL: 인공지능 기본법 Modular RAG, FastAPI | 8개 |
| 6 | [6.agentic_rag_law_pbl](6.agentic_rag_law_pbl/README.md) | PBL: 법령 Agentic RAG (에이전트, CRAG, Self-RAG, 사람 확인) | 8개 |

처음이라면 아래 1\~8절 순서로 환경을 준비한 뒤 노트북을 번호 순서대로 실행합니다.

---

## 환경 정보
- OS: Windows 11
- Shell: PowerShell
- Python: 3.12 (`.python-version`에 고정)
- 패키지 관리: uv (`pyproject.toml` + `uv.lock`으로 전원 같은 버전 설치)
- 벡터 DB: Qdrant 서버 1.20.3 (Docker, `docker-compose.yml`)
- LLM API: OpenAI API (기본 모델 gpt-6-luna, 임베딩 text-embedding-3-small). 대체 서비스는 `teaching_kit/대체모델_가이드.md`

Docker Desktop 설치와 과정 전 점검표는 `teaching_kit/환경점검가이드.md`에 있다. 아래는 uv 설치부터 노트북 실행까지의 순서다.

---

## 1. uv 설치

PowerShell을 **관리자 권한**으로 실행 후 아래 명령어를 실행합니다.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

PowerShell 터미널을 종료한 뒤 다시 엽니다.

설치 확인:

```powershell
uv --version
```

---

## 2. 프로젝트 받기

저장소를 내려받고 그 폴더로 이동합니다. 압축 파일로 받았다면 원하는 위치에 풀고 이동합니다.
`pyproject.toml`, `uv.lock`, `docker-compose.yml`이 보이는 곳이 **프로젝트 루트**입니다.

```powershell
git clone https://github.com/magpia000/langgraph_modular_rag.git
cd langgraph_modular_rag
dir pyproject.toml, uv.lock, .python-version
```

> 새로 `uv init`을 하지 않습니다. 패키지 목록은 이미 `pyproject.toml`에 들어 있습니다.

---

## 3. 가상환경 만들기와 패키지 설치: `uv sync`

```powershell
# .python-version(3.12)과 uv.lock 기준으로 .venv를 만들고 모든 패키지를 설치한다
uv sync

# 확인
uv run python --version          # Python 3.12.x
uv run python -c "import langgraph, langchain, qdrant_client, ragas, ranx, docling; print('ok')"
```

- Python 3.12가 없으면 uv가 자동으로 내려받습니다.
- 첫 설치는 Docling·PyTorch 때문에 수 분이 걸립니다. 강의장 네트워크가 느리면 과정 전에 미리 해 둡니다.
- 터미널에서 직접 `python`을 쓰려면 가상환경을 활성화합니다. 활성화 후 앞에 `(.venv)`가 보이면 정상입니다.

```powershell
.venv\Scripts\Activate.ps1
```

- 패키지를 더 넣을 때는 `uv add 패키지명`을 씁니다. `pyproject.toml`과 `uv.lock`에 함께 기록됩니다.
- 설치된 버전 확인: `uv pip show langchain`
- 가상환경을 처음부터 다시 만들기[참고]

```powershell
Remove-Item -Recurse -Force .venv
uv sync
```

### GPU로 실행하기 (NVIDIA)

재순위화(BGE)와 Docling 파싱은 PyTorch로 실행됩니다. Windows와 Linux에서는 `uv sync`가 **GPU(CUDA 13.2)용 PyTorch**를 설치하므로 따로 할 일은 없고, 드라이버만 확인합니다. (GPU용 PyTorch 내려받기는 약 2GB)

```powershell
nvidia-smi     # 첫 줄의 Driver Version이 580 이상인지 본다
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')"
```

`2.15.0+cu132 True NVIDIA GeForce RTX 3060`처럼 `True`와 GPU 이름이 나오면 GPU로 실행됩니다.

| 상황 | 조치 |
|---|---|
| `False`이고 드라이버가 580보다 낮다 | NVIDIA 드라이버를 최신으로 올리고 재부팅한 뒤 다시 확인한다 |
| `False`이고 버전에 `+cu132`가 없다 | 프로젝트 루트에서 `uv sync`를 다시 실행한다 |
| `nvidia-smi`를 찾을 수 없다 | NVIDIA GPU가 없거나 드라이버가 설치되지 않았다 |
| GTX 10 시리즈 이하 | 이 PyTorch가 지원하지 않는다. GTX 16·RTX 20 시리즈부터 쓸 수 있다 |
| GPU가 없다 (Mac 포함) | 그대로 실행한다. CPU로 돌고 시간이 더 걸린다. 재순위화(파트5) 결과는 GPU와 CPU가 같았다. Docling OCR(파트3)은 GPU/CPU에 따라 일부 글자가 다를 수 있다(텍스트 항목 404개 중 14개, 표 1개의 셀 글자) |

재순위화(후보 10개) 1회: GPU(RTX 3060) 약 0.7초, CPU 약 11초.

---

## 4. 설치되는 주요 패키지

버전은 `uv.lock` 기준(2026-12-16 확인)이다.

| 패키지 | 버전 | 용도 | 차시 |
|---|---|---|---|
| langchain, langchain-core | 1.3.4, 1.4.1 | LangChain 핵심, LCEL 체인 | 전체 |
| langchain-classic | 1.0.7 | `MultiQueryRetriever`, `EnsembleRetriever`, `ContextualCompressionRetriever` | 1-5, 1-7, 1-8 |
| langchain-community | 0.4.2 | `BM25Retriever` 등 커뮤니티 컴포넌트 | 1-6 |
| langchain-openai | 1.2.2 | OpenAI 채팅·임베딩 연동 | 전체 |
| langchain-text-splitters | 1.1.2 | 텍스트 분할 | 1-1, 1-3 |
| langchain-qdrant, qdrant-client | 1.1.0, 1.18.0 | Qdrant 벡터 스토어 | 전체 |
| faiss-cpu | 1.16.1 | FAISS 벡터 스토어 | 0-2 (05\~07) |
| langchain-pymupdf4llm, pypdf | 0.5.0, 6.13.1 | PDF → Markdown, PDF 텍스트 추출 | 1-1, 1-2 |
| kiwipiepy | 0.25.1 | 한국어 형태소 분석(BM25 토크나이저) | 1-6\~ |
| rank-bm25 | 0.2.2 | BM25 점수 계산 | 1-6\~ |
| sentence-transformers | 5.5.1 | BGE 재순위화 모델 `BAAI/bge-reranker-v2-m3` | 1-8\~ |
| torch, torchvision | 2.15.0, 0.29.2 (Windows·Linux는 `+cu132`) | 재순위화·Docling 모델 실행 (GPU 자동 사용) | 1-8\~ |
| ragas | 0.4.4 (고정) | 답변 품질 평가 | 2-5 |
| ranx | 0.3.21 | 검색 지표, 전략 비교 유의성 검정 | 2-3 |
| pandas, matplotlib | 3.1.2, 3.11.2 | 결과 표·그래프 | 파트2\~ |
| docling (easyocr 포함) | 2.158.0 | 복합 PDF 파싱, OCR, 그림 설명 | 파트3 |
| langgraph, grandalf | 1.2.4, 0.8 | LangGraph 워크플로, ASCII 그래프 그림 | 파트4\~ |
| langchain-tavily | 0.2.18 | 웹 검색 도구 Tavily (`.env`의 `TAVILY_API_KEY`) | 파트4 |
| ddgs | 9.16.1 | 웹 검색 도구 DuckDuckGo (Tavily 키가 없을 때, 키 불필요) | 파트4 |
| fastapi, uvicorn | 0.136.3, 0.49.0 | 파트5 API (`/docs`에서 테스트) | 5-8 |
| langsmith | 0.8.9 | 실행 기록 (선택, `.env`의 `LANGSMITH_*` 설정 시 자동 기록) | 전체 |
| python-dotenv, tiktoken | 1.2.2, 0.13.0 | `.env` 읽기, 토큰 계산 | 전체 |
| jupyter, ipykernel | 1.1.1, 7.2.0 | 노트북 실행 환경, 커널 | 전체 |

- qdrant-client는 1.18이 설치되어 서버(1.20.3)와 버전 차이 경고가 나온다. 결과에는 영향이 없다. 경고를 없애려면 `uv add "qdrant-client>=1.20,<1.21"`.

---

## 5. Jupyter 커널 등록 및 삭제
- 등록 (프로젝트 루트에서)
```powershell
uv run python -m ipykernel install --user --name langgraph-modular-rag --display-name "langgraph-modular-rag (3.12)"

# 확인
uv run jupyter kernelspec list
```
- 삭제[참고]
```powershell
uv run jupyter kernelspec uninstall langgraph-modular-rag
```
- VS Code에서 열 때는 커널 선택에서 프로젝트의 `.venv`(Python 3.12)를 고르면 된다. 이때 이름은 `langgraph-modular-rag (3.12.x)`처럼 보인다.

---

## 6. Qdrant 서버 실행

```powershell
# 프로젝트 루트(docker-compose.yml이 있는 폴더)에서 실행
docker compose up -d
docker compose ps
```

브라우저에서 http://127.0.0.1:6333/dashboard 에 접속되면 정상입니다. 자세한 점검과 오류 대응은 `teaching_kit/환경점검가이드.md` 4단계를 봅니다.

---

## 7. OpenAI API 키 설정

프로젝트 루트의 `.env.example`을 `.env`로 복사한 뒤 키를 입력합니다.

```powershell
copy .env.example .env
```

```
OPENAI_API_KEY=sk-...여기에_본인_키_입력...
LLM_MODEL=gpt-6-luna
LLM_REASONING_EFFORT=none
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIM=1536
```

- 파트1\~6은 `.env`의 `LLM_MODEL`, `EMBEDDING_MODEL`만 바꾸면 모든 차시에 반영됩니다. 파트0은 노트북 코드에 모델 이름(`gpt-4o-mini`)이 직접 적혀 있으므로 셀에서 바꿉니다.
- `gpt-6-luna`는 추론 모델이라 실습에서는 `LLM_REASONING_EFFORT=none`으로 추론을 끄고 씁니다.
- OpenAI 모델은 주기적으로 지원이 종료됩니다(예: gpt-4o-mini는 2027-01-14 종료). 강의 전 OpenAI Deprecations 페이지를 확인합니다.
- 무료·저가 대체 서비스(OpenRouter, Gemini 무료 등급, Ollama)는 `teaching_kit/대체모델_가이드.md`에서 따로 안내합니다.
- **웹 검색(선택, 파트4)**: Tavily 키가 있으면 `TAVILY_API_KEY`의 주석을 풀고 채웁니다. 없으면 키가 필요 없는 DuckDuckGo로 검색합니다.
- **LangSmith(선택)**: LangSmith 키가 있으면 `.env`의 `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` 세 줄의 주석을 풀고 채웁니다. 노트북을 실행하면 LLM·그래프 호출 기록이 LangSmith 웹의 해당 프로젝트에 쌓입니다. 키가 없으면 주석인 채로 두면 되고, 실습에는 영향이 없습니다.

> `.env` 파일은 절대 GitHub 등 외부에 공유하지 마세요.

파트1\~6은 `common/config.py`가 `.env`를 읽으므로 노트북에서 따로 불러올 필요가 없습니다. 파트0은 노트북에서 `load_dotenv()`로 직접 읽습니다.

---

## 8. Jupyter Notebook 실행

```powershell
uv run jupyter notebook
```

브라우저에서 자동으로 열리며, 커널은 5단계에서 등록한 `langgraph-modular-rag (3.12)`를 선택합니다.
노트북은 각 파트 폴더(예: `1.advanced_rag`) 안에서 엽니다. 0절이 상위 폴더의 `common/`, `rag_modules/`를 찾기 때문입니다.

파트1\~6 노트북은 공통 설정 셀 바로 다음에 **LLM 캐시**(`enable_llm_cache()`)를 켭니다. 같은 모델에 같은 프롬프트를 다시 보내면 저장해 둔 답을 바로 돌려주므로, 셀을 다시 실행할 때 시간과 비용이 줄어듭니다. 캐시는 메모리에만 있어 커널을 다시 시작하면 비워집니다. 새 답을 받아 보려면 `disable_llm_cache()`로 끕니다.

---

## 9. 폴더 구조

```
langgraph_modular_rag/
├── .env.example              # 환경 변수 예시 (.env로 복사해 API 키를 채운다)
├── .python-version           # Python 3.12 고정
├── pyproject.toml, uv.lock   # 패키지 목록과 잠근 버전 (uv sync)
├── docker-compose.yml        # Qdrant 1.20.3
├── common/                   # 공통 설정(config.py)과 도구(tools.py)
├── rag_modules/              # 앞 차시에서 만든 RAG 기법 코드 (전 파트 공유)
├── 0-1.langchain_basic/      # 파트0-1 LangChain 기초
├── 0-2.naive_rag/            # 파트0-2 Naive RAG (FAISS)
├── 1.advanced_rag/           # 파트1 Advanced RAG 기법
├── 2.rag_evaluation/         # 파트2 RAG 평가
├── 3.docling_fire_inspection_pbl/ # 파트3 PBL: 공동주택 세대점검 매뉴얼 QA (Docling 표·OCR·그림 설명)
├── 4.langgraph_workflow/     # 파트4 LangGraph 워크플로 + 웹 검색 도구 (Tavily / DuckDuckGo)
├── 5.modular_rag_law_pbl/    # 파트5 PBL: 인공지능 기본법 Modular RAG (+ api/ FastAPI)
├── 6.agentic_rag_law_pbl/    # 파트6 PBL: 인공지능 기본법 Agentic RAG
├── checkpoints/              # 파트별 Qdrant 스냅샷과 저장된 실행 결과
└── teaching_kit/             # 환경 점검·대체 모델 가이드
```
