# 2026.12.29 | RNGD에서 Qwen3-VL 서빙과 동시 요청 벤치마크와 LangGraph 실습

같은 모델에 여러 요청을 동시에 보내면 서버 전체가 초당 생성하는 토큰 수와 한 사람이 답변을 기다리는 시간은 어떻게 달라질까? 입력과 출력 길이를 각각 1,024토큰으로 고정하고 동시 요청 수를 1개에서 128개까지 늘렸다.

**7개 조건에서 총 253건의 요청이 모두 완료됐다.** 동시 요청 128개에서 서버는 초당 2,656.87토큰을 생성했다. 한 요청의 평균 응답 완료 시간은 1개일 때 9.85초에서 128개일 때 49.06초로 늘었다.

![실험 조건과 요약 지표](./images/08_benchmark_summary.png)

## 1. 원격 서버와 Python 환경 확인

전날 저장한 SSH 설정에서 호스트를 선택해 VS Code로 접속했다. SSH 설정의 `Host`는 접속할 때 쓰는 별칭이고 `HostName`, `User`, `Port`, `IdentityFile`은 각각 실제 주소, 계정, 포트, 개인키 경로다. 서버에는 공개키를 등록하고 개인키는 접속하는 PC에 둔다.

`cat /etc/os-release`로 확인한 실습 서버는 **Ubuntu 24.04.5 LTS (Noble)**였다. 강사님 저장소의 환경 예시는 Ubuntu 22.04였다.

![원격 서버 배포판](./images/01_ubuntu_release.png)

공용 서버에서 같은 계정을 써도 작업 폴더와 가상환경을 구분해야 패키지를 설치할 때 서로 영향을 덜 받는다. 개인 폴더 `~/gcu_lab03/performence_ex`에서 [check_env.py](./practice/check_env.py)를 작성했다.

![환경 확인 스크립트 작성](./images/02_create_check_env.png)

```bash
uv run check_env.py
source .venv/bin/activate
which python
```

![uv 실행 경로](./images/03_uv_python_path.png)

Python 버전은 3.12.3이었다. 사용자 이름은 여러 팀원이 공유할 수 있어 `sys.executable`이 현재 프로젝트의 `.venv/bin/python`을 가리키는지 함께 확인했다. `uv run`은 가상환경을 직접 활성화하지 않아도 프로젝트 환경에서 실행한다. 이후 셸 스크립트가 내부에서 `python`을 호출하므로 실행 전에 가상환경을 활성화했다.

## 2. RNGD 장치와 패키지 확인

```bash
command -v furiosa-smi
furiosa-smi info
furiosa-smi -h
furiosa-smi ps
watch -n 1 furiosa-smi status
```

![RNGD 장치 정보](./images/04_rngd_devices.png)

| 장치 | PCI-BDF | 점검 시 온도 | 점검 시 전력 |
|---|---|---:|---:|
| npu2 | 0000:44:00.0 | 35.13 °C | 38 W |
| npu3 | 0000:45:00.0 | 36.15 °C | 38 W |

두 장치의 펌웨어는 2026.4.0이었다. PCI-BDF는 PCI 버스에서 장치를 구분하는 주소다. 여기서 확인한 두 장치는 서버에서 조회 가능한 목록이다. 실제로 모델을 올린 카드와 측정 대상은 프로세스 및 모니터링 로그에서 따로 확인해야 한다.

![SMI 하위 명령](./images/05_furiosa_smi_help.png)

`info`로 장치 정보, `status`로 사용 상태, `ps`로 NPU를 점유한 프로세스를 확인한다. `watch`는 명령을 1초마다 다시 실행하며 Ctrl+C로 종료한다.

```bash
pip list | grep furiosa
furiosa-llm version
```

![Furiosa 패키지 버전](./images/06_furiosa_packages.png)

`pip list`에서 커널, LLM 런타임, SMI 등 7개 패키지가 모두 2026.4.0으로 표시됐다. 서버에서 CLI가 실행되더라도 가상환경에서 모니터링 모듈을 가져올 수 있는지 별도로 확인한다.

### Hugging Face 캐시에서 실험 모델 확인

```bash
uv run hf cache ls --no-truncate | grep furiosa-ai
```

서버에 저장된 모델 중 `furiosa-ai`에 해당하는 항목 37개를 확인했다. `--no-truncate`로 긴 이름까지 표시해 같은 Qwen3 계열에서도 모델 크기와 Instruct·Thinking 구분을 확인했다.

| 캐시의 모델 ID | 표시 용량 | 참조 이름 |
|---|---:|---|
| **`furiosa-ai/Qwen3-VL-4B-Instruct`** | **10.1G** | `main`, `v2026.4` |
| `furiosa-ai/Qwen3-VL-4B-Thinking` | 10.1G | `main`, `v2026.4` |
| `furiosa-ai/Qwen3-VL-2B-Instruct` | 4.9G | `main` |
| `furiosa-ai/Qwen3-VL-32B-Instruct` | 70.8G | `main` |

4B Instruct와 4B Thinking은 표시 용량이 같다. 두 모델을 구분하기 위해 캐시 목록의 맨 앞에 붙은 `model/`을 제외하고 [벤치마크 CSV](./results/rngd_results.csv)의 `run` 열과 대조했다. 실험에 기록된 모델은 **Qwen3-VL-4B-Instruct**였다.

여기서 10.1G는 디스크 캐시 용량이다. NPU 메모리 사용량은 장치 상태에서, 현재 서버가 제공하는 모델 ID는 `/v1/models`에서 확인한다. 캐시에 두 참조 이름이 표시돼도 이번 실행에서 선택한 정확한 리비전까지는 알 수 없다.

조회 중 캐시 불일치 2건, 미완료 다운로드 8건(19.9G), 참조되지 않는 공유 데이터 파일 3건(7.6G)이 표시됐다. 출력만으로는 어느 모델과 관련된 경고인지 알 수 없다. 공용 서버에서 경고를 더 살펴볼 때는 아래 명령으로 상세 내용을 먼저 확인한다.

```bash
uv run hf cache ls --show-warnings
```

## 3. 팀 공용 모델 서버와 개인 벤치마크

팀원이 **Furiosa LLM**으로 모델을 한 번 띄우고, 각자 원격 터미널에서 **vLLM 벤치마크 클라이언트**로 요청을 보냈다. 모델 서버의 포트는 `8000`이다. 원격 터미널에서 `127.0.0.1`은 실습 서버를 가리킨다. 개인 PC의 브라우저에서 같은 주소로 접속하려면 VS Code의 SSH 포트 전달을 확인한다.

```bash
curl -fsS http://127.0.0.1:8000/v1/models | jq -r '.data[].id'
```

실험에 기록된 ID는 `furiosa-ai/Qwen3-VL-4B-Instruct`였다. 모델 목록이 응답하면 클라이언트에서 사용할 ID를 확인할 수 있다. 실제 생성 요청의 성공 여부는 아래 실험의 완료 건수로 확인했다.

서버를 새로 시작할 때는 [서버 설정 예시](./practice/3_npu_api/.env.example)를 복사해 배정받은 장치, 모델과 포트를 설정하고 `source .env`로 현재 셸에 적용한다. [서버 시작 스크립트](./practice/3_npu_api/02_run_llm_server.sh)는 [사전 점검](./practice/3_npu_api/01_check_server.sh)을 거쳐 실행된다. 이 예시의 기본 모델은 Qwen3-8B-FP8이므로 실제 실험과 구분한다. 이미 팀 서버가 실행 중이면 클라이언트만 실행한다.

## 4. 동시 요청 수를 바꿔 가며 측정

[script_run.sh](./practice/script_run.sh)는 `/v1/models`에서 첫 모델 ID를 읽고 조건별로 [benchmark_serving.py](./practice/vllm/benchmarks/benchmark_serving.py)를 호출한다. 실습 도구에서 실행에 쓰는 파일을 추려 상대 경로를 유지했다.

```bash
# 20261229 폴더에서 시작한다. RNGD 런타임이 설치된 실습 서버 기준
cd practice
command -v jq
python -c "import furiosa_smi"
uv pip install aiohttp datasets numpy pandas pillow tqdm transformers streamlit altair
bash script_run.sh my_benchmark 8000
streamlit run dashboard_compare.py
```

- `bash`로 실행하면 스크립트에 실행 권한을 추가할 필요가 없다. `./script_run.sh`로 직접 실행할 때는 `chmod +x script_run.sh`로 권한을 부여한다.
- `aiohttp`와 `datasets`를 찾지 못하면 벤치마크를 실행하는 가상환경에 두 패키지가 설치됐는지 확인한다.
- `--dataset-name fixed`로 입력과 출력 목표 길이를 각각 1,024로 맞췄다. VL 모델을 사용했지만 이 실험에서 측정한 것은 고정 길이 텍스트 요청의 처리 성능이다.
- `--max-concurrency`와 `--num-prompts`를 같은 값으로 설정했다. 동시 요청 32개 조건에서는 총 32건을 보낸다. 전체 요청 건수도 함께 바뀌므로 장시간 일정한 부하를 유지하는 실험과 차이가 있다.

예를 들어 32개 조건의 결과는 `vllm-result/results-my_benchmark_8000/1024.1024.32/`에 기록된다. JSON에는 요청별 지연 통계와 처리량이, `npu-*.csv`에는 시간별 전력과 온도 등이 저장된다.

[Streamlit 대시보드](./practice/dashboard_compare.py)는 같은 실험과 토큰 길이에서 동시 요청 수별로 최신 JSON을 선택한다. 저장소에는 [내보낸 통계 CSV](./results/rngd_results.csv)를 포함했다. 원본 로그가 없는 환경에서도 결과를 확인할 수 있도록 CSV를 읽는 기능을 추가했다.

```bash
# 개인 PC에서 저장된 결과만 열기. 20261229 폴더 기준
uv run --with streamlit --with pandas --with altair streamlit run practice/dashboard_compare.py
```

## 5. 처리량과 지연 시간 비교

![처리량과 평균 지연 그래프](./images/07_throughput_latency.png)

| 동시 요청 | 출력 tok/s | 평균 전력 W | 효율 tok/J | 평균 TTFT ms | P95 TTFT ms | 평균 TPOT ms | 평균 E2EL 초 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 103.90 | 109.37 | 0.95 | 25.62 | 25.62 | 9.61 | 9.85 |
| 4 | 366.87 | 116.27 | 3.16 | 58.97 | 70.91 | 10.85 | 11.16 |
| 8 | 643.07 | 119.20 | 5.39 | 95.97 | 106.37 | 12.35 | 12.73 |
| 16 | 1115.03 | 127.41 | 8.75 | 139.96 | 188.67 | 14.20 | 14.67 |
| 32 | 1591.77 | 134.83 | 11.81 | 241.63 | 400.81 | 19.84 | 20.54 |
| 64 | 2111.45 | 142.34 | 14.83 | 444.58 | 787.02 | 29.81 | 30.94 |
| 128 | 2656.87 | 154.14 | 17.24 | 880.76 | 1670.01 | 47.09 | 49.06 |

- **TTFT**는 요청 전송부터 첫 토큰 도착까지 걸린 시간이다. P95는 관측한 지연 시간의 95번째 백분위수다.
- **TPOT**는 첫 토큰 이후 남은 출력 토큰 하나당 걸린 평균 시간이다. **ITL**은 연속해서 도착한 토큰 사이의 간격을 측정한다.
- **E2EL**은 요청부터 응답 완료까지의 시간이다. 대시보드는 JSON의 밀리초 값을 초로 변환해 CSV에 저장한다.
- **출력 처리량**은 전체 출력 토큰 수를 실험 경과 시간으로 나눈 값이다. CSV의 `requests`는 초당 완료 요청 수이고, `done`과 `total`은 완료 건수와 요청 건수다.

### 처리량이 늘어도 응답이 느려지는 이유

동시 요청이 많아지면 여러 요청을 묶어 처리할 수 있어 서버 전체의 출력 처리량이 증가한다. 각 요청이 연산 자원을 나눠 쓰는 동안 첫 토큰 대기 시간과 이후 토큰 간격도 길어질 수 있다. 128개 조건의 평균값으로 응답 시간을 계산하면 다음과 같다.

```math
0.88076 + (1024 - 1) \times 0.047093 \approx 49.06\ \mathrm{s}
```

첫 토큰은 약 0.88초 만에 도착했지만 이후 1,023개 토큰을 받는 데 약 48초가 걸렸다. 긴 답변을 생성하는 서비스에서는 첫 토큰이 빨리 표시돼도 전체 답변을 받기까지 오래 걸릴 수 있다.

### 전력과 에너지 효율

128개 조건의 평균 전력은 154.14 W, 최고 온도는 53.537 °C였다. 전력은 같은 시각에 기록된 모니터링 대상 장치의 전력을 합친 뒤 평균을 구한다. 포트에 연결된 장치를 찾지 못하면 측정 코드가 활성 NPU 전체를 대상으로 삼을 수 있다.

```math
\frac{2656.87\ \mathrm{tok/s}}{154.14\ \mathrm{J/s}} \approx 17.24\ \mathrm{tok/J}
```

1개에서 128개로 늘렸을 때 평균 전력은 약 1.41배, 출력 처리량은 약 25.57배가 됐다. 이 조건에서 모니터링 대상의 에너지 효율은 0.95에서 17.24 tok/J로 높아졌다.

### 서비스에 맞는 동시 요청 수

- 대화형 서비스에서 첫 토큰 지연의 P95를 500ms 이내로 정한다고 가정하면, 측정한 조건 중 **32개**까지 충족한다. 32개에서 400.81ms, 64개에서 787.02ms였다.
- 일괄 생성처럼 전체 처리량을 우선하면 **128개**에서 가장 높은 값을 얻었다. 128개를 초과하는 조건은 측정하지 않았다.
- CSV의 128개 기록 시각은 1\~64개 조건보다 이르다. 여러 차례 실행한 결과가 섞일 수 있고 팀원도 같은 서버에 요청을 보낼 수 있었다. 동시 요청 수의 영향만 비교하려면 서버를 단독으로 사용하는 시간에 각 조건을 반복 측정해야 한다.

## 6. 실습 파일 구성

| 경로 | 역할 |
|---|---|
| [vllm/benchmarks](./practice/vllm/benchmarks/) | `benchmark_dataset.py`는 입력 생성, `backend_request_func.py`는 비동기 요청, `benchmark_utils.py`는 결과 변환, `monitor_power.py`는 전력 측정 보조 함수 제공 |
| [3_npu_api](./practice/3_npu_api/) | 강사님 서버 설정과 포트 점검, 모델 실행 예제 |
| [4_benchmark_test](./practice/4_benchmark_test/) | 별도 비교 실습용 예제. 01은 NPU 확인, 02는 메트릭 조회, 03은 동시 요청 측정, 04는 프리픽스 캐시 비교, 05는 결과 시각화, 06은 대시보드 실행 |
| [공통 함수](./practice/4_benchmark_test/day04_common.py) 및 [프롬프트](./practice/4_benchmark_test/data/benchmark_prompts.json) | 비교 예제의 설정과 요청 데이터. 위 측정표는 `script_run.sh`로 얻은 결과만 사용 |

## 7. 같은 결과를 다른 실험과 비교할 때

[강의용 벤치마크 전체 예제](../labs/gcu_rngd_ex/4_benchmark_test/)에는 동시 요청 실험과 프리픽스 캐시 실험용 CSV가 포함돼 있다. 이 수업에서 얻은 [실측 CSV](./results/rngd_results.csv)는 Qwen3-VL-4B-Instruct로 입력·출력 길이를 1,024토큰에 맞춘 결과다. 예제 결과를 합산하기 전에 모델, 토큰 길이, 요청 건수와 동시 요청 수가 같은지 확인한다.

[프리픽스 캐시 비교 절차](../labs/README.md#동시-요청과-프리픽스-캐시)에서는 같은 접두사의 재사용 여부와 첫 토큰 지연을 비교한다. `--mode` 인자는 실험 조건을 구분하며 실제 캐시 활성화 여부는 서버에서 확인한다.

## 8. 원격 서버의 두 차례 측정 결과

[원본 로그](./practice/vllm-result/)에는 각 조건별로 JSON 2개와 센서 CSV 2개가 있다. 아래는 JSON 기록 시각순으로 나눈 출력 처리량이다.

| 동시 요청 | 1회차 tok/s | 2회차 tok/s |
|---:|---:|---:|
| 1 | 103.92 | 103.90 |
| 4 | 367.19 | 366.87 |
| 8 | 642.39 | 643.07 |
| 16 | 1108.74 | 1115.03 |
| 32 | 1591.73 | 1591.77 |
| 64 | 2095.84 | 2111.45 |
| 128 | 2656.87 | 2654.46 |

두 회차 모두 각각 253건이 완료됐다. 앞의 표와 캡처는 저장 당시 CSV 기준으로 1\~64개는 2회차, 128개는 1회차 값이다. [대시보드](./practice/README.md)에서 최신 JSON을 선택하면 128개 조건은 2,654.46 tok/s, 평균 TTFT 889.74 ms, 평균 E2EL 49.10초로 표시된다.

## 9. LangGraph 실습

[실행 결과가 포함된 노트북 10개](./langgraph/README.md)에서 상태 갱신과 조건 분기부터 멀티턴 챗봇, 도구 호출, Tavily 검색과 보고서 생성까지 확인했다. 검색 결과를 바로 검증하는 방식과 기사별 요약을 만든 뒤 검증하는 방식을 비교했다. 이번 실행에서는 첫 검색이 검증을 통과해 재검색 없이 보고서를 작성했다.

### 계산 그래프에서 검색 에이전트까지

첫 실습에서는 `State`에 두 입력과 계산 결과를 저장하고 `Node`가 반환한 값으로 결과를 갱신했다. `Edge`가 덧셈 다음에 곱셈을 실행하도록 연결해 `result`가 0 → 15 → 30으로 바뀌었다. 최종값은 `invoke`로 확인하고 노드별 갱신 과정은 `stream`으로 추적했다.

챗봇에서는 계산 결과 대신 대화 기록을 상태로 관리했다. 모델이 도구 호출을 요청하면 프로그램이 함수를 실행한 뒤 결과를 대화 기록에 추가했다. 검색 실습에서는 검색어, 수집한 기사, 요약과 검증 결과를 상태에 저장하고 검증 결과에 따라 재검색 또는 보고서 작성을 선택했다.

[원격 커널 설정과 노드별 실행 과정](./langgraph/README.md)에서 계산 예제와 도구 호출 흐름, 검색 단계별 출력을 확인할 수 있다.
