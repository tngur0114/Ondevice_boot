# todos_app — 할 일 관리 웹 앱 (CRUD)

FastAPI + SQLAlchemy ORM + Jinja2 템플릿으로 만든 서버 렌더링 Todo 앱입니다.

## 설치 및 환경 셋팅

### 1단계. Python 가상환경 준비

uv 설치와 Python 설치는 [메인 README](../README.md#uv-설치-및-환경-구성)를 따릅니다.
메인 폴더 `local_llm_basic`에서 `uv sync`를 실행하면 이 앱에 필요한 `fastapi[standard]`(uvicorn, jinja2 포함)와 `sqlalchemy`가 설치됩니다.

```bash
cd local_llm_basic
uv sync
```

### 2단계. 데이터베이스 (SQLite)

SQLite는 Python에 기본으로 들어 있어서 **DB 서버를 따로 설치하거나 계정을 만들 필요가 없습니다.**

- DB 파일: `todos_app/todos.sqlite3` (`database.py`에서 이 폴더 기준 절대 경로로 지정)
- 첫 실행 때 `main.py`의 `Base.metadata.create_all()`이 파일과 `todos` 테이블을 자동으로 만듭니다.
- 데이터를 처음부터 다시 시작하려면 서버를 끄고 `todos.sqlite3` 파일을 지운 뒤 다시 실행합니다.
- (선택) 테이블 내용을 눈으로 보려면 VS Code 확장 **SQLite Viewer** 등을 설치해 `todos.sqlite3`를 엽니다.

### 3단계. 서버 실행

```bash
cd todos_app
uv run main.py            # 또는 uv run fastapi dev
```

- 브라우저에서 http://localhost:8000 에 접속합니다.
- `fastapi_basic`도 8000번 포트를 쓰므로 두 서버를 동시에 켜지 않습니다.

## 파일 구성

| 파일 | 역할 |
|------|------|
| `database.py` | DB 연결(엔진, 세션, `Base`) 설정. **SQLite** 파일(`todos_app/todos.sqlite3`)을 사용하며, 별도 DB 서버 설치가 필요 없음 |
| `models.py` | `todos` 테이블 모델: `id`, `task`, `completed` |
| `main.py` | 라우터와 CRUD 로직. `Depends(get_db)`로 요청마다 DB 세션 주입 |
| `templates/` | `base.html`(공통 레이아웃), `index.html`(목록·추가), `edit.html`(수정) |
| `static/` | CSS와 이미지 (`/static` 경로로 마운트) |

## 기능

| 기능 | 엔드포인트 |
|------|-----------|
| 목록 조회 | `GET /` (최신순) |
| 추가 | `POST /add` (Form 데이터) |
| 수정 화면 / 저장 | `GET /edit/{id}` / `POST /edit/{id}` (내용, 완료 여부) |
| 삭제 | `GET /delete/{id}` |

처리 후에는 `RedirectResponse`(303)로 목록 화면으로 돌아가는 **PRG 패턴**을 사용합니다.
