# local_llm_basic
ollama, fastapi, react, sqlite

로컬 LLM 기반 앱 개발을 위한 기초 실습 저장소입니다.
Ollama로 로컬 모델을 다루고, FastAPI로 백엔드를, React로 프론트엔드를 만드는 과정을 단계별로 실습합니다.
메인(루트) 폴더는 `local_llm_basic`이며, 모든 Python 의존성은 이 폴더의 `pyproject.toml` 하나로 관리합니다.

## 실행 환경

- Python 3.12 이상, 패키지 관리: [uv](https://docs.astral.sh/uv/)
- Node.js (React 실습용)
- [Ollama](https://ollama.com/) 설치 및 실행 (`ollama serve`)

## uv 설치 및 환경 구성

### 1) uv 설치

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

```bash
# macOS / Linux / WSL
curl -LsSf https://astral.sh/uv/install.sh | sh
```

설치 후 터미널을 새로 열고 확인합니다.

```bash
uv --version
```

### 2) Python 설치

uv가 Python도 직접 내려받아 관리합니다. PC에 Python이 따로 없어도 됩니다.

```bash
uv python install 3.12
```

### 3) 의존성 설치 (가상환경 생성)

메인 폴더 `local_llm_basic`으로 이동해 `uv sync`를 실행하면 `.venv/` 가상환경이 만들어지고,
`pyproject.toml`과 `uv.lock`에 적힌 패키지(FastAPI, SQLAlchemy, Ollama 등)가 그대로 설치됩니다.

```bash
cd local_llm_basic
uv sync
```

### 4) 실행

`uv run`을 쓰면 가상환경을 활성화하지 않아도 `.venv`의 Python으로 실행됩니다.

```bash
uv run python --version
cd fastapi_basic && uv run fastapi dev
```

가상환경을 직접 활성화해서 쓰려면:

```bash
# Windows (PowerShell)
.venv\Scripts\activate
# macOS / Linux / WSL
source .venv/bin/activate
```

### 5) 패키지 추가 / 제거

패키지는 메인 폴더 `local_llm_basic`에서 추가합니다. `pyproject.toml`과 `uv.lock`이 함께 갱신됩니다.

```bash
uv add 패키지명
uv remove 패키지명
```

> VS Code에서는 `Ctrl+Shift+P` → **Python: Select Interpreter** → `local_llm_basic/.venv`를 선택하면 됩니다.

## 폴더 구성

```
local_llm_basic/          # 메인 폴더 (pyproject.toml, uv.lock, .venv)
├── ollama_basic/
├── fastapi_basic/
├── todos_app/
└── react_basic/
```

| 폴더 | 주제 | 주요 기술 |
|------|------|-----------|
| [ollama_basic](ollama_basic/README.md) | 로컬 LLM 사용하기 | Ollama, faster-whisper, edge-tts, Piper |
| [fastapi_basic](fastapi_basic/README.md) | 웹 API 기초 | FastAPI, Pydantic, Uvicorn |
| [todos_app](todos_app/README.md) | DB 연동 웹 앱 | FastAPI, SQLAlchemy, Jinja2, SQLite |
| [react_basic](react_basic/README.md) | 프론트엔드 기초 | React 19, Vite |

각 폴더의 파일 설명과 실행 방법은 폴더 안의 `README.md`에 있습니다.
