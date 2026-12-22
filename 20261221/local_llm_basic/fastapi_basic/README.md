# fastapi_basic — FastAPI 기초

FastAPI로 간단한 REST API를 만들며 라우팅과 데이터 검증을 익힙니다.

## 설치 및 환경 셋팅

### 1단계. Python 가상환경 준비

uv 설치와 Python 설치는 [메인 README](../README.md#uv-설치-및-환경-구성)를 따릅니다.
메인 폴더 `local_llm_basic`에서 `uv sync`를 실행하면 `fastapi[standard]`가 설치되고, 여기에 웹 서버 `uvicorn`, 데이터 검증 `pydantic`, `fastapi` 명령이 함께 들어 있습니다.

```bash
cd local_llm_basic
uv sync
```

### 2단계. 설치 확인

```bash
uv run fastapi --version
```

### 3단계. 서버 실행

```bash
cd fastapi_basic
uv run fastapi dev        # 또는 uv run main.py
```

- API 문서(Swagger UI): http://localhost:8000/docs — 여기서 각 엔드포인트를 바로 호출해 볼 수 있습니다.
- `todos_app`도 8000번 포트를 쓰므로 두 서버를 동시에 켜지 말고 하나를 끈 뒤(`Ctrl+C`) 실행합니다.

## 실습 엔드포인트

| 엔드포인트 | 학습 내용 |
|------------|-----------|
| `GET /` | 기본 JSON 응답 |
| `GET /items` | 고정 값 반환 |
| `GET /items/{item_id}?q=사과` | **경로 매개변수**(`item_id: int`)와 **쿼리 매개변수**(`q`) |
| `POST /user_info/` | **Pydantic DTO**: 요청 본문을 `UserCreate`로 검증하고, `response_model=UserResponse`로 응답 필드를 제한(비밀번호 제외) |
| `POST /user_info/{user_id}` | POST 요청에서 경로/쿼리 매개변수 사용 |
