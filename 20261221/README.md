# 2026.12.21 | 로컬 LLM 추론과 Ollama 실습

같은 모델을 내려받아도 `ollama list`와 `ollama ps`에 표시되는 시점이 달랐다. Qwen3 4B를 내려받은 직후에는 디스크에만 있었고, 대화를 시작한 뒤에야 CPU와 GPU에 나뉘어 올라갔다. 이후 Python에서 텍스트와 이미지를 입력하고, 답변을 생성하는 데 시간이 얼마나 걸리는지 확인했다.

[환경 구성](#setup) · [모델 실행](#model) · [텍스트 생성](#text) · [이미지 설명](#vision) · [성능 측정](#speed) · [실습 파일](./practice/ollama_basic/)

## 1. 추론 환경을 선택하는 기준

학습에서는 손실을 줄이는 방향으로 가중치를 갱신한다. 추론에서는 학습된 가중치를 유지한 채 입력에 이어질 토큰을 예측한다. 서비스를 운영하면 요청이 들어올 때마다 이 연산을 반복한다. 한 번 실행할 수 있는지에 더해, 여러 사용자가 동시에 요청했을 때의 지연과 토큰당 비용도 따져야 한다.

### 로컬 실행과 서비스 구성

- **온디바이스**에서는 사용자 기기에서 직접 추론한다. **온프레미스**에서는 조직이 관리하는 내부 서버에 모델을 올리고 여러 클라이언트가 공유할 수도 있다.
- **소버린 AI**는 데이터의 저장 위치, 언어와 문화, 모델과 인프라에 대한 통제권까지 고려한다. 내부망에서 실행해도 로그 저장 위치, 외부 도구로 전송되는 데이터, 접근 권한을 확인해야 한다.
- **RAG**는 질문과 관련된 문서를 검색해 입력에 추가한다. 에이전트는 목표에 따라 검색이나 API 호출 등의 작업을 선택하고 결과를 다음 판단에 사용한다. MCP는 도구·데이터 연결에, A2A는 에이전트 간 작업 교환에 쓰인다. 예를 들어 오늘 날씨를 정확히 답하려면 최신 관측 정보를 가져올 경로가 필요하다.
- 개인 PC에서는 Python이 로컬 Ollama 서버에 직접 요청한다. 서비스로 확장하면 웹 화면과 모델 사이에 FastAPI를 두고 사용자 요청과 DB 조회를 처리할 수 있다. 모델 서버를 별도로 두면 클라이언트와 추론 장비를 분리할 수 있다.

### 인프라 선택 예시

| 환경 | 비용과 확장성 | 지연과 모델 선택 | 데이터 관리 |
|---|---|---|---|
| 로컬 CPU | 기존 PC 활용, 동시 요청에 한계 | RAM과 메모리 대역폭에 영향, 소형 모델부터 검토 | 기기 안에서 처리 가능 |
| GPU 서버 | 구입비·전력 부담, 배치 처리 가능 | 병렬 처리에 유리, VRAM과 지원 연산 확인 | 내부 서버 접근 권한 관리 |
| NPU 서버 | 장비 비용과 실제 전력 효율 비교 | 추론 전용 가속기. 지원 모델·정밀도·컴파일러 확인 | 내부 배포 시 데이터 경로 통제 가능 |
| 상용 API | 초기 장비 부담이 작고 사용량에 따라 과금 | 네트워크 지연, 호출 한도와 제공 모델 확인 | 외부 전송·보관 조건 확인 |

개인 실습에는 기존 PC를 사용했다. 사내 문서 챗봇이라면 외부 전송 제한과 동시 접속자 수를 먼저 확인한다. 내부 GPU 서버를 기준으로 잡고, 같은 품질을 내는 모델이 FuriosaAI RNGD 같은 NPU에서 지원되면 전력과 처리량을 비교할 수 있다. 장비 가격 외에도 전력·냉각·운영 비용을 합친 **총소유비용(TCO)** 을 고려한다.

## 2. 모델이 메모리에 올라가는 과정

### 가중치 크기와 양자화

모델 이름의 B는 파라미터 10억 개를 의미한다. 가중치만 저장할 때 필요한 용량은 다음과 같이 어림할 수 있다.

**가중치 용량(byte) ≈ 파라미터 수 × 가중치당 비트 수 ÷ 8**

| 7B 모델 가정 | 가중치당 크기 | 이론상 가중치 용량 |
|---|---:|---:|
| FP16 | 16 bit | 14 GB |
| INT8 | 8 bit | 7 GB |
| INT4 | 4 bit | 3.5 GB |

양자화는 가중치를 더 적은 비트로 표현한다. 메모리 점유와 읽어야 할 데이터가 줄지만 표현 오차가 생긴다. 실제 질문에서 답변 품질이 유지되는지도 확인해야 한다.

- **GGUF**는 가중치와 모델 설정, 토크나이저 정보 등을 담는 파일 형식이다. `Q4_K_M`에서 Q4는 주로 4비트를 쓴다는 뜻이고, K와 M은 양자화 방식과 세부 구성을 나타낸다. 모든 값이 정확히 4비트로 저장되는 것은 아니다.
- **llama.cpp**는 모델의 연산을 수행하는 추론 엔진이다. **Ollama**는 모델 다운로드, 로딩·해제, 실행 요청과 API를 관리한다. 실습 화면의 RUNNER에는 `llamacpp`가 표시됐다.
- **컨텍스트 윈도우**는 한 번에 다룰 수 있는 토큰 범위다. 시스템 지시, 이전 대화, 현재 질문과 생성 토큰이 이 범위를 사용한다. 앞선 토큰의 Key와 Value를 보관하는 **KV 캐시**와 연산 버퍼도 메모리를 차지한다.
- GPU 메모리에 모델 전체를 올리기 어려우면 일부 레이어를 GPU에 두고 나머지는 CPU에서 처리할 수 있다. 이때 CPU 연산과 장치 간 데이터 이동으로 지연이 늘 수 있다.

<a id="setup"></a>

## 3. Windows 개발 환경 구성

강의 실습 기준은 최근 4코어 이상 CPU, RAM 16GB, 여유 저장 공간 15GB 이상이다. 실제 필요량은 모델과 컨텍스트 길이에 따라 달라진다. 이날 사용한 Python 패키지는 `requests`와 `ollama`로 분리했다.

### uv와 Python

[uv 설치 안내](https://docs.astral.sh/uv/getting-started/installation/)에 따라 설치한 뒤 PowerShell을 새로 연다. 아래 명령은 이 저장소의 최상위 폴더에서 시작한다.

```powershell
uv --version
uv python install 3.12
cd .\20261221\practice
uv sync
uv run python --version
cd .\ollama_basic
uv run .\hello.py
```

![PowerShell에서 확인한 uv 0.14.0](./images/01_uv_version.png)

- [pyproject.toml](./practice/pyproject.toml)에 필요한 패키지를 선언하고 `uv.lock`에 실제로 결정된 버전을 기록한다. `uv sync`는 이 설정에 맞춰 프로젝트의 `.venv`를 구성한다.
- `uv run`은 가상환경을 따로 활성화하지 않아도 해당 프로젝트의 Python을 사용한다. VS Code에서는 **Python: Select Interpreter**로 `practice/.venv/Scripts/python.exe`를 선택한다.
- 패키지를 추가하거나 제거할 때는 `practice`에서 `uv add 패키지명`, `uv remove 패키지명`을 사용한다. 실습 화면의 원본 폴더명은 `local_llm_basic`이다. 이 저장소에서는 `practice`가 같은 역할을 한다.

### Ollama 서버 확인

[Ollama](https://ollama.com/download)를 설치하고 앱을 실행한다. Python의 `ollama` 패키지는 이 서버에 요청을 보내는 클라이언트다.

```powershell
ollama --version
ollama
```

![Ollama 0.40.25 실행 메뉴](./images/02_ollama_cli_menu.png)

메뉴는 Esc로 닫는다. [localhost:11434](http://localhost:11434)에서 `Ollama is running`을 확인한다. 클라이언트 버전만 나오고 서버에 연결되지 않으면 앱을 시작하거나 별도 터미널에서 `ollama serve`를 실행해 둔다.

<a id="model"></a>

## 4. Qwen3 4B 다운로드와 메모리 확인

```powershell
ollama pull qwen3:4b
ollama list
ollama ps
ollama run qwen3:4b
```

대화가 시작되면 다른 PowerShell에서 `ollama ps`를 다시 실행한다.

![왼쪽은 모델 다운로드와 실행, 오른쪽은 실행 중인 모델의 배치 상태](./images/03_qwen3_4b_cpu_gpu_loading.png)

| 시점 | 확인한 내용 |
|---|---|
| `pull` 직후 | `list`에 `qwen3:4b`가 2.5 GB로 표시됐고 `ps`는 비어 있었다. |
| `run` 이후 | `ps`에 SIZE 1.7 GB, PROCESSOR 52%/48% CPU/GPU, CONTEXT 4096이 표시됐다. |

`list`는 저장된 모델을, `ps`는 현재 로드된 모델을 보여 준다. 두 SIZE의 차이로 메모리 절감률을 계산할 수 없다. **52%/48%는 모델이 CPU와 GPU 쪽에 나뉘어 배치된 비율**이다. 작업 관리자의 순간 연산 사용률과 구분한다. 이 화면은 CPU와 GPU를 함께 사용한 실행이다.

대화창에서는 `/bye`로 종료한다. 모델이 메모리에 남아 있으면 `ollama stop qwen3:4b`로 내린다. 저장된 파일은 그대로이므로 다음 실행 때 다시 다운로드할 필요가 없다.

<a id="text"></a>

## 5. Python에서 텍스트 생성 요청

[1.ollama_test.py](./practice/ollama_basic/1.ollama_test.py) · 강의 예제 `exaone3.5:2.4b` → 실습 저장본 `qwen3:4b`

```powershell
uv run .\1.ollama_test.py
```

`requests.post()`로 `http://localhost:11434/api/generate`에 모델명과 프롬프트를 JSON으로 전달했다. `stream=False`로 설정해 응답이 완성되면 `data["response"]`에서 본문을 읽는다. `raise_for_status()`로 HTTP 오류를 먼저 확인하고 연결 실패와 시간 초과를 따로 처리한다.

> 로컬 LLM 기반 앱 개발을 배우는 이유를 3문장으로 설명해줘.

![텍스트 생성 요청 코드와 터미널에 출력된 세 문장](./images/04_ollama_generate_api_response.png)

영어 세 문장으로 데이터 보호, 모델 맞춤화, 외부 API 비용과 지연 감소를 설명했다. 문장 수는 지켰지만 질문과 응답 언어가 달랐다. 한국어 출력이 필요할 때는 “한국어로 정확히 세 문장으로 답해줘”처럼 조건을 구체화할 수 있다. 캡처에는 모델명을 `qwen`으로 편집하던 중간 화면이 보인다. 재실행할 때는 저장된 코드와 `ollama list`의 태그를 맞춘다.

<a id="vision"></a>

## 6. AI 도슨트로 이미지 설명하기

[2-1.ai_docent.py](./practice/ollama_basic/2-1.ai_docent.py) · [입력 이미지](./practice/ollama_basic/imgs/sunflower.jpg)

강의 예제의 기본 모델은 `gemma4:e2b`다. 실습 저장본에서는 양자화된 Qwen3-VL 2B Instruct를 사용하도록 변경했다. 텍스트 전용 모델과 달리 이미지 입력을 처리할 수 있는 모델이 필요하다.

```powershell
ollama stop qwen3:4b
ollama pull dlasher/Qwen3-VL-2B-Instruct:IQ4_NL
uv run .\2-1.ai_docent.py
```

`/api/generate`에 프롬프트 하나를 보내던 방식에서 `ollama.chat()`으로 바꿨다. 사용자 메시지의 `content`에 설명 형식을 적고 `images`에 파일 경로를 넣는다. `think=False`, `stream=False`로 요청하고 `response.message.content`를 출력한다.

![해바라기 이미지와 버퍼 할당 오류, 재실행 후 한국어 설명](./images/05_ai_docent_buffer_error_and_result.png)

첫 요청은 `failed to allocate compute buffers (status code: 500)`에서 중단됐다. 추론에 쓸 연산 버퍼를 확보하지 못한 상태다. 다시 실행했을 때는 네 항목으로 된 한국어 설명이 출력됐다. 두 실행 사이에 어떤 조치가 결정적이었는지는 화면만으로 알 수 없다.

| 요청 항목 | 결과 검토 |
|---|---|
| 전체 장면 | 파란 하늘을 배경으로 한 노란 꽃을 설명했다. |
| 주요 객체 | 꽃, 잎, 줄기를 찾았다. 본문에서 잎을 흰색으로 표현한 부분은 실제 녹색 잎과 다르다. |
| 배경 | 푸른 하늘을 구분했다. |
| 추론 가능한 상황 | 햇빛을 받고 있다고 해석했다. 밝기와 색으로 추정한 내용이며 빛의 세기까지 확정하기는 어렵다. |

**비교용 코드**인 [2-2.ai_docent_qwen3-v1.py](./practice/ollama_basic/2-2.ai_docent_qwen3-v1.py)는 같은 사진을 사용한다. 두 파일의 질문 형식도 다르므로 모델 차이만 비교하려면 프롬프트와 옵션을 먼저 통일한다.

```powershell
ollama stop dlasher/Qwen3-VL-2B-Instruct:IQ4_NL
ollama pull qwen3-vl:2b-instruct
uv run .\2-2.ai_docent_qwen3-v1.py
```

## 7. 다음 토큰을 결정하는 방법

입력 문장을 토큰으로 나눈 뒤 모델이 다음 토큰 후보의 점수(logit)를 계산한다. 이 점수를 확률로 변환하고 후보를 선택한다. 선택한 토큰을 문맥에 추가하면서 종료 조건까지 반복한다.

| 설정 | 역할 |
|---|---|
| `temperature` | 양수일 때 점수를 이 값으로 나눈 뒤 softmax를 적용한다. 낮을수록 높은 점수에 확률이 집중된다. 0은 가장 높은 후보를 고르는 설정이다. |
| `top_k` | 확률 순으로 상위 k개 후보를 남긴다. |
| `top_p` | 확률이 큰 순서로 더해 누적 확률이 p 이상이 되는 최소 후보 집합을 남긴다. |
| `repeat_penalty` | 최근에 나온 토큰의 재등장을 조절한다. 너무 높으면 필요한 용어의 반복도 어려워진다. |
| `num_ctx` / `num_predict` | 처리할 문맥 범위와 새로 생성할 토큰 수의 상한을 각각 정한다. |

예를 들어 후보 확률이 0.50, 0.25, 0.15, 0.10이라면 `top_k=2`는 앞의 두 개를 남긴다. `top_p=0.8`만 적용하면 두 개까지의 합이 0.75이므로 세 번째까지 포함한다. 같은 개수로 고정하는 방식과 확률 분포에 따라 개수가 달라지는 방식의 차이다.

<a id="speed"></a>

## 8. 추론 성능 측정

```powershell
ollama run qwen3:4b --verbose
```

![Ollama verbose 출력의 입력 처리량과 생성 처리량](./images/06_ollama_verbose_inference_metrics.png)

| 단계 | 화면에 기록된 값 | 의미 |
|---|---:|---|
| 전체 요청 | 3분 4.4460449초 | 로딩과 입력 처리, 생성 등을 포함한 시간 |
| 모델 로딩 | 7.6467 ms | 이 요청에서 모델 준비에 소요된 시간 |
| 입력 처리(Prefill) | 35 tokens / 656.64 ms | 53.30 tokens/s |
| 출력 생성(Decode) | 1,903 tokens / 183.773047초 | 10.36 tokens/s |

**전체 시간의 약 99.6%가 출력 생성에 쓰였다.** 입력 토큰은 한꺼번에 처리할 수 있지만 출력은 앞에서 선택한 토큰에 의존한다. 이 실행에서는 출력 토큰 하나당 평균 약 96.6 ms가 걸렸다. 화면에는 최종 세 문장에 앞서 thinking 과정도 나타난다. 최종 문장 길이만 보고 계산량을 판단하기 어려운 이유다.

단일 요청에서 매 토큰마다 가중치를 한 번씩 읽는다고 가정하면, 생성 속도의 이론상 상한을 메모리 대역폭 ÷ 가중치 크기로 어림할 수 있다. 예를 들어 80 GB/s에서 4 GB를 읽으면 약 20 tokens/s다. 실제로는 KV 캐시 접근과 연산, 장치 간 이동에도 시간이 든다.

### 비교 실험을 설계할 때

- 모델 선택 시 후보 두 개 이상에 같은 질문 세 개를 입력하고 파일 크기, 로드 상태와 품질(1~5점)을 함께 기록한다. 모델 배포 전에는 해당 버전의 사용·재배포 조건도 확인한다.
- 강의안의 측정 조건은 입력 약 50·500·2,000토큰과 출력 상한 64·256토큰을 조합한 여섯 가지다. 같은 모델·양자화·전원 모드에서 다른 프로그램을 닫고 조건별로 3회 반복해 평균을 CSV로 남긴다. 실제 생성량은 상한보다 작을 수 있다.
- 예를 들어 대화창에서 `/set parameter temperature 0`, `/set parameter num_predict 64`를 입력한다. 조건을 바꿀 때 이전 대화의 영향을 제거하고 첫 로딩과 반복 실행을 구분한다.
- 장비 간 비교는 품질 기준, 입출력 길이, 동시 요청 수와 배치 크기를 맞춘다. 첫 토큰 지연(TTFT), 이후 토큰 간 시간(TPOT), 처리량, CPU 사용률, 메모리와 요청당 에너지를 함께 기록한다. 위 화면은 단일 실행 기록이며 TTFT와 전력은 별도로 측정하지 않았다.

## 9. 실행 오류 확인 순서

| 증상 | 먼저 확인할 내용 |
|---|---|
| `could not connect` 또는 `Connection refused` | Ollama 앱과 11434 포트 응답 확인 |
| `model not found` | `ollama list`와 코드의 태그를 대조한 뒤 해당 태그로 `pull` |
| `ModuleNotFoundError` | `practice`에서 `uv sync` 후 `uv run`으로 실행 |
| `FileNotFoundError` | 현재 위치가 `practice/ollama_basic`인지, `imgs/sunflower.jpg`가 있는지 확인 |
| 버퍼 할당 실패 | `ollama ps`로 다른 모델 확인 → 불필요한 모델 종료 → 컨텍스트 축소 또는 작은 모델 검토 |
| 텍스트 요청 시간 초과 | 코드의 읽기 제한은 120초다. 비스트리밍 응답을 오래 기다리면 시간 초과가 날 수 있어 출력 상한과 제한 시간을 검토한다. |

## 10. 강의 예제 파일 안내

[local_llm_basic](./local_llm_basic/)에는 강의 예제 원본을, [practice](./practice/)에는 이날 모델 설정을 바꿔 실행한 코드를 두었다.

| 파일 또는 폴더 | 용도 |
|---|---|
| [ollama_basic/gpu_test.ipynb](./local_llm_basic/ollama_basic/gpu_test.ipynb) | CUDA 사용 가능 여부, GPU 메모리와 Whisper 모델 로딩 확인 |
| [2-3.image_draw.py](./local_llm_basic/ollama_basic/2-3.image_draw.py) | macOS에서 텍스트로 이미지 생성 |
| [3-1](./local_llm_basic/ollama_basic/3-1.mp3_stt_tts_winplayer.py) · [3-2](./local_llm_basic/ollama_basic/3-2.mp3_stt_tts_linuxplayer.py) | MP3를 텍스트로 변환한 뒤 모델의 답변을 음성으로 합성하고 각각 Windows 플레이어와 pygame으로 재생 |
| [3-3.voice_chat_stt.py](./local_llm_basic/ollama_basic/3-3.voice_chat_stt.py) | 마이크 입력과 대화 기록을 이용한 음성 채팅 |
| [3-4.voice_chat_piper.py](./local_llm_basic/ollama_basic/3-4.voice_chat_piper.py) | Piper를 이용한 오프라인 음성 합성 |
| [voice/](./local_llm_basic/ollama_basic/voice/) · [models/piper/](./local_llm_basic/ollama_basic/models/piper/) | 음성 인식용 MP3 두 개와 한국어·영어 음성 합성 모델 및 설정 |
| [fastapi_basic/main.py](./local_llm_basic/fastapi_basic/main.py) | GET·POST 요청, 경로·쿼리 매개변수, Pydantic 요청·응답 모델 예제 |
| [todos_app/](./local_llm_basic/todos_app/) | `main.py`는 할 일 조회·추가·수정·삭제, `database.py`와 `models.py`는 DB 연결과 테이블 정의 |
| [todos.sqlite3](./local_llm_basic/todos_app/todos.sqlite3) · [templates/](./local_llm_basic/todos_app/templates/) · [static/](./local_llm_basic/todos_app/static/) | 예제 데이터, 목록·수정 화면, CSS와 이미지 |
| [react_basic/src/](./local_llm_basic/react_basic/src/) | `main.jsx`와 `App.jsx`에서 화면을 구성하고 Header·Greeting·Counter 컴포넌트로 속성 전달과 상태 변경을 보여 주는 예제 |
| [react_basic/](./local_llm_basic/react_basic/) | HTML 진입점, 아이콘, 이미지, npm 의존성 및 Vite·ESLint 설정 |
| [pyproject.toml](./local_llm_basic/pyproject.toml) · [uv.lock](./local_llm_basic/uv.lock) · [.gitignore](./local_llm_basic/.gitignore) | Python 프로젝트 의존성, 설치 버전과 Git 추적 제외 규칙 |

## 참고 자료

- 12월 21일 강의 「AI 추론의 원리와 최적화」 및 수업 녹음. 인프라와 측정 설계는 6에서 33쪽, 추론 엔진과 샘플링은 39에서 56쪽, 서비스 구성은 62~-에서 66쪽 참고.
- 강의 실습 원본 [개발 환경 구성](https://github.com/magpia000/local_llm_basic/blob/c4fcba9a8145afc442c06edf50d80bf8835794d7/README.md) · [Ollama 실습 안내 및 코드](https://github.com/magpia000/local_llm_basic/tree/c4fcba9a8145afc442c06edf50d80bf8835794d7/ollama_basic)
