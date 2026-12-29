# performence_ex 실행 환경

서버의 `performence_ex` 프로젝트 설정과 그 안의 `benchmark-tool-simplev3` 실행 파일을 이 폴더에 모았다. [측정 방법](../README.md)과 [전체 로그](./vllm-result/)를 함께 확인한다.

- [pyproject.toml](./pyproject.toml), [uv.lock](./uv.lock), [src](./src/)는 원격 프로젝트의 의존성과 기본 패키지다. 서버에서 `uv sync --locked` 후 `uv run check_env.py`로 경로를 확인한다. 설정의 furiosa-llm 요구 버전은 2026.4.1 이상이며 수업 중 패키지 조회 화면에는 2026.4.0이 표시됐다.
- [dashboard.py](./dashboard.py)는 기본 통계, [dashboard_compare_remote.py](./dashboard_compare_remote.py)는 서버에서 사용한 비교 화면이다. [dashboard_compare.py](./dashboard_compare.py)는 CSV와 최신 로그를 선택하는 저장소용 버전이다.
- Windows에서 열 수 있도록 센서 로그 이름의 시각에서 콜론만 제거했다. 파일 내부의 시각과 수치는 그대로다. Python 3.12의 ISO 시각 파서를 사용한다.

```bash
uv run --with streamlit --with pandas --with altair --no-project streamlit run dashboard_compare.py
```
