# ollama_basic — 로컬 LLM 실습

Ollama에 설치한 로컬 모델로 텍스트, 이미지, 음성을 다룹니다.
Windows, macOS, Linux에서 모두 실습할 수 있으며, 운영체제마다 다른 부분은 따로 표시했습니다.
모든 실습은 **GPU 없이 CPU와 RAM 16GB**에서 실행되는 모델을 기본으로 사용합니다.

## 권장 PC 사양과 사용 모델

| 항목 | 최소 사양 |
|------|-----------|
| CPU | 최근 5년 이내의 4코어 이상 (GPU 없어도 됨) |
| RAM | 16GB |
| 저장 공간 | 여유 15GB 이상 (모델과 패키지) |

| 실습 | 기본 모델 | 크기 | 여유가 있을 때 (GPU 또는 RAM 32GB) |
|------|-----------|------|-------------------------------|
| 1, 3-1, 3-2, 3-3, 3-4 (텍스트·음성 대화) | `exaone3.5:2.4b` | 1.6GB | `exaone3.5:7.8b` (4.8GB), `gemma4:e4b` (6.6GB) |
| 2-1 (이미지 설명) | `gemma4:e2b` | 4.6GB | `gemma4:e4b` (6.6GB) |
| 2-2 (이미지 설명 비교) | `qwen3-vl:2b` | 1.9GB | `qwen3-vl:4b` (3.3GB), `qwen3-vl:8b` (6.2GB) |
| 2-3 (이미지 생성, macOS) | `x/flux2-klein` | - | - |

- `exaone3.5`는 LG AI연구원이 만든 모델이라 한국어 답변이 자연스럽고, 2.4b는 CPU에서도 빠르게 답합니다.
- 여유 있는 PC에서는 각 코드 위쪽의 모델 이름을 주석에 있는 큰 모델로 바꾸면 답변 품질이 좋아집니다. 바꾼 모델은 `ollama pull`로 먼저 받습니다.
- CPU 실행에서는 **모델을 한 번에 하나만** 올리는 것이 좋습니다. `ollama ps`로 올라간 모델을 보고 `ollama stop 모델이름`으로 내립니다. 브라우저 탭 등 다른 프로그램을 많이 열어 두면 RAM이 부족해 크게 느려집니다.

## 운영체제별 실습 가능 여부

| 실습 | Windows | macOS | Linux | WSL |
|------|:-------:|:-----:|:-----:|:---:|
| `hello.py` | ○ | ○ | ○ | ○ |
| `gpu_test.ipynb` | ○ (NVIDIA GPU) | × | ○ (NVIDIA GPU) | ○ (NVIDIA GPU) |
| `1.ollama_test.py` | ○ | ○ | ○ | ○ |
| `2-1.ai_docent.py` | ○ | ○ | ○ | ○ |
| `2-2.ai_docent_qwen3-v1.py` | ○ | ○ | ○ | ○ |
| `2-3.image_draw.py` | × | ○ | × | × |
| `3-1.mp3_stt_tts_winplayer.py` | △ | △ | △ | ○ |
| `3-2.mp3_stt_tts_linuxplayer.py` | ○ | ○ | ○ | ○ |
| `3-3.voice_chat_stt.py` | × | × | △ | ○ |
| `3-4.voice_chat_piper.py` | ○ | ○ | ○ | ○ |

- ○ 그대로 실행 가능, △ 일부만 동작하거나 코드 수정 필요, × 지원 안 됨
- **2-3**: Ollama 이미지 생성 모델은 2026.09 기준 macOS에서만 지원됩니다.
- **3-1**: 재생 부분이 WSL 전용 코드(`wslpath`, `powershell.exe`)입니다. 다른 운영체제에서는 STT → LLM → TTS까지는 동작하고 `voice/answer.mp3` 파일도 만들어지지만 자동 재생만 실패합니다. 파일을 직접 열어 들으면 되며, 같은 흐름을 자동 재생까지 하려면 **3-2**를 실행하세요.
- **3-3**: 녹음에 PulseAudio 명령 `parecord`와 WSL 전용 마이크 이름 `RDPSource`를 씁니다. Windows·macOS는 **3-4**로 마이크 음성 챗을 실습하세요. Linux는 [마이크 이름을 바꾸면](#linux-ubuntu--debian) 실행할 수 있습니다.

## 설치 및 환경 셋팅

아래 순서대로 진행합니다. 실습마다 필요한 단계가 다르므로 [실습별 필요한 단계](#실습별-필요한-단계) 표를 함께 보세요.

### 1단계. Python 가상환경 준비 (모든 실습)

uv 설치와 Python 설치는 [메인 README](../README.md#uv-설치-및-환경-구성)를 따릅니다.
메인 폴더 `local_llm_basic`에서 기본 패키지(`ollama`, `requests` 등)를 설치합니다.

```bash
cd local_llm_basic
uv sync
```

### 2단계. Ollama 설치 및 실행 (1번\~3번 실습)

| 운영체제 | 설치 방법 |
|----------|-----------|
| Windows | [ollama.com/download](https://ollama.com/download)에서 Windows용 설치 파일을 받아 실행합니다. 설치 후 작업 표시줄 트레이에서 Ollama가 자동으로 실행됩니다. |
| macOS | [ollama.com/download](https://ollama.com/download)에서 macOS용 앱을 받아 `응용 프로그램` 폴더로 옮기고 실행합니다. 메뉴 막대에 Ollama 아이콘이 보이면 실행 중입니다. |
| Linux / WSL | 터미널에서 `curl -fsSL https://ollama.com/install.sh \| sh` 를 실행합니다. 서비스로 등록되어 자동 실행됩니다. |

설치를 확인합니다. (Windows는 PowerShell, macOS·Linux는 터미널)

```bash
ollama --version
```

브라우저에서 http://localhost:11434 를 열어 `Ollama is running`이 보이면 정상입니다.
보이지 않으면 Ollama 앱을 실행하거나, 터미널에서 `ollama serve`를 실행한 채로 다른 터미널에서 실습합니다.

### 3단계. 실습에 쓰는 모델 내려받기 (1번\~3번 실습)

실습별로 쓰는 모델만 받으면 됩니다. 세 모델을 모두 받으면 약 8GB입니다. 명령은 운영체제와 관계없이 같습니다.

```bash
ollama pull exaone3.5:2.4b      # 1, 3-1, 3-2, 3-3, 3-4 (1.6GB)
ollama pull gemma4:e2b          # 2-1 (4.6GB)
ollama pull qwen3-vl:2b         # 2-2 (1.9GB)
ollama pull x/flux2-klein       # 2-3 (macOS 전용)

ollama list                     # 받은 모델 확인
```

> 처음 실행할 때는 모델을 메모리에 올리느라 10\~30초쯤 걸립니다. 두 번째 질문부터는 빨라집니다.

### 4단계. 음성 실습용 Python 패키지 설치 (3-1 \~ 3-4)

메인 폴더 `local_llm_basic`에서 추가합니다. 명령은 운영체제와 관계없이 같습니다.

```bash
cd local_llm_basic
uv add faster-whisper edge-tts pygame     # 3-1, 3-2, 3-3
uv add sounddevice scipy piper-tts        # 3-3, 3-4
```

| 패키지 | 용도 |
|--------|------|
| `faster-whisper` | STT(음성 → 텍스트). 첫 실행 때 Whisper `base` 모델을 인터넷에서 자동으로 내려받습니다. |
| `edge-tts` | TTS(텍스트 → 음성). Microsoft 온라인 음성 서비스를 쓰므로 인터넷 연결이 필요합니다. |
| `pygame` | 음성 파일 재생 |
| `sounddevice`, `scipy` | 마이크 녹음과 WAV 파일 저장 |
| `piper-tts` | 오프라인 TTS(3-4). `piper` 명령이 `.venv` 안에 설치되므로 반드시 `uv run`으로 실행합니다. |

### 5단계. 운영체제별 오디오 설정 (3-1 \~ 3-4)

자신의 운영체제 항목만 진행합니다.

#### Windows

- 추가로 설치할 프로그램은 없습니다. (`sounddevice`, `pygame`에 오디오 라이브러리가 포함되어 있습니다.)
- 마이크 실습(3-4) 전에 **설정 → 개인 정보 및 보안 → 마이크**에서 *마이크 액세스*와 *데스크톱 앱이 마이크에 액세스하도록 허용*을 켭니다.
- **설정 → 시스템 → 소리**에서 사용할 마이크와 스피커가 기본 장치로 선택되어 있는지 확인합니다.

#### macOS

- 추가로 설치할 프로그램은 없습니다.
- 마이크 실습(3-4)을 처음 실행하면 마이크 접근 허용 창이 뜹니다. **허용**을 누릅니다.
- 창이 뜨지 않거나 거부했다면 **시스템 설정 → 개인정보 보호 및 보안 → 마이크**에서 실습에 쓰는 앱(`터미널`, `iTerm`, `Visual Studio Code` 등)을 켜고, 그 앱을 다시 실행합니다.

#### Linux (Ubuntu / Debian)

오디오 라이브러리와 도구를 설치합니다.

```bash
sudo apt update
sudo apt install -y libportaudio2 portaudio19-dev libasound2-dev \
  libpulse0 pulseaudio-utils libasound2-plugins alsa-utils mpg123
```

| 패키지 | 용도 |
|--------|------|
| `libportaudio2`, `portaudio19-dev` | `sounddevice` 녹음 (3-4) |
| `libpulse0`, `pulseaudio-utils` | PulseAudio(PipeWire) 연결, `pactl`·`parecord`·`paplay` 명령 (3-3, 3-4) |
| `libasound2-dev`, `libasound2-plugins`, `alsa-utils` | ALSA 재생, `aplay` 명령 |
| `mpg123` | MP3 재생 (3-3) |

3-3을 실행하려면 코드의 마이크 이름 `RDPSource`(WSL 전용)를 자신의 마이크 이름으로 바꿉니다.

```bash
pactl list short sources      # 두 번째 칸이 마이크 이름 (예: alsa_input.pci-0000_00_1f.3.analog-stereo)
```

`3-3.voice_chat_stt.py`에서 `os.environ["PULSE_SOURCE"] = "RDPSource"`와 `PULSE_SOURCE = "RDPSource"` 두 곳을 찾은 마이크 이름으로 바꿉니다.

#### WSL (Windows 안의 Ubuntu)

1. 위 **Linux** 항목의 `apt install` 명령을 WSL 터미널에서 실행합니다.
2. Windows 쪽에서 위 **Windows** 항목의 마이크 권한을 켭니다.
3. WSLg는 Windows 마이크를 `RDPSource`라는 이름으로 연결합니다. 기본 입력으로 정합니다.

   ```bash
   pactl list short sources
   pactl set-default-source RDPSource
   pactl info | grep "Default Source"     # Default Source: RDPSource 확인
   ```

### 6단계. Piper 한국어 음성 모델 준비 (3-4)

`models/piper/piper-kss-korean.onnx`와 `.onnx.json` 파일이 이미 들어 있습니다. 파일이 없을 때만 내려받습니다.

macOS / Linux / WSL:

```bash
cd ollama_basic
mkdir -p models/piper
curl -L -o models/piper/piper-kss-korean.onnx \
  https://huggingface.co/neurlang/piper-onnx-kss-korean/resolve/main/piper-kss-korean.onnx
curl -L -o models/piper/piper-kss-korean.onnx.json \
  https://huggingface.co/neurlang/piper-onnx-kss-korean/resolve/main/piper-kss-korean.onnx.json
```

Windows (PowerShell):

```powershell
cd ollama_basic
mkdir models\piper -Force
Invoke-WebRequest -Uri https://huggingface.co/neurlang/piper-onnx-kss-korean/resolve/main/piper-kss-korean.onnx -OutFile models\piper\piper-kss-korean.onnx
Invoke-WebRequest -Uri https://huggingface.co/neurlang/piper-onnx-kss-korean/resolve/main/piper-kss-korean.onnx.json -OutFile models\piper\piper-kss-korean.onnx.json
```

### 7단계. (선택) GPU 사용 확인 (`gpu_test.ipynb`)

이 노트북은 **NVIDIA GPU(CUDA)** 가 있는 Windows·Linux·WSL에서만 의미가 있습니다. macOS(Apple Silicon)는 CUDA를 지원하지 않으므로 건너뜁니다. GPU가 없어도 모든 실습은 CPU로 동작합니다.

1. NVIDIA 그래픽 드라이버를 최신으로 설치합니다. 터미널에서 `nvidia-smi`가 GPU 정보를 보여 주면 됩니다.
2. 메인 폴더 `local_llm_basic`에서 패키지를 추가합니다.

   ```bash
   cd local_llm_basic
   uv add faster-whisper ipykernel
   ```

3. `torch`는 CUDA 버전에 맞는 것을 설치해야 합니다. [pytorch.org/get-started](https://pytorch.org/get-started/locally/)에서 OS, `Pip`, CUDA 버전을 고르면 설치 명령이 나옵니다. 그 명령의 `pip install`을 `uv pip install`로 바꿔 메인 폴더에서 실행합니다. (그냥 `uv add torch`로 설치하면 Windows에서는 CPU 전용 버전이 설치될 수 있습니다.)
4. VS Code에서 `gpu_test.ipynb`를 열고 오른쪽 위 커널 선택에서 `local_llm_basic/.venv`를 고른 뒤 실행합니다.

> GPU가 확인되면 3-x 실습 코드의 `WHISPER_DEVICE = "cpu"`를 `"cuda"`로, `WHISPER_COMPUTE_TYPE`을 `"float16"`으로 바꿔 STT를 빠르게 할 수 있습니다. faster-whisper의 GPU 실행에는 NVIDIA cuBLAS·cuDNN 라이브러리가 추가로 필요합니다.

### 실습별 필요한 단계

| 실습 | 필요한 단계 |
|------|-------------|
| `hello.py` | 1 |
| `gpu_test.ipynb` | 1, 7 |
| `1.ollama_test.py` | 1, 2, 3 |
| `2-1.ai_docent.py` | 1, 2, 3 |
| `2-2.ai_docent_qwen3-v1.py` | 1, 2, 3 |
| `2-3.image_draw.py` | 1, 2, 3 (macOS) |
| `3-1.mp3_stt_tts_winplayer.py` | 1, 2, 3, 4 |
| `3-2.mp3_stt_tts_linuxplayer.py` | 1, 2, 3, 4, 5 |
| `3-3.voice_chat_stt.py` | 1, 2, 3, 4, 5 (Linux / WSL) |
| `3-4.voice_chat_piper.py` | 1, 2, 3, 4, 5, 6 |

## 실행

스크립트는 `ollama_basic/` 폴더 안에서 실행해야 상대 경로(`imgs/`, `voice/`, `models/`)가 맞습니다. 명령은 운영체제와 관계없이 같습니다.

```bash
cd ollama_basic
uv run 1.ollama_test.py
```

## 자주 막히는 문제

| 증상 | 해결 방법 |
|------|-----------|
| `Connection refused`, `연결 오류` | Ollama가 실행 중이 아닙니다. 2단계처럼 앱을 실행하거나 `ollama serve`를 실행합니다. |
| `model "..." not found` | 3단계의 `ollama pull 모델이름`으로 모델을 받습니다. |
| `ModuleNotFoundError: No module named 'faster_whisper'` 등 | 4단계 패키지를 메인 폴더에서 `uv add` 했는지, `python` 대신 `uv run`으로 실행했는지 확인합니다. |
| `piper` 명령을 찾을 수 없음 (3-4) | `uv run 3-4.voice_chat_piper.py`로 실행해야 `.venv` 안의 `piper` 명령을 찾습니다. |
| `FileNotFoundError: ./voice/...`, `./imgs/...` | `ollama_basic` 폴더 안에서 실행했는지 확인합니다. |
| 녹음은 되는데 인식 결과가 비어 있음 (3-3, 3-4) | 5단계의 마이크 권한과 기본 입력 장치를 확인합니다. 3-4는 실행 시 출력되는 장치 목록에서 마이크 번호를 찾아 `INPUT_DEVICE_INDEX`에 넣습니다. |
| 답변이 너무 느림 | 다른 프로그램을 닫고 `ollama ps`로 모델이 하나만 올라가 있는지 확인합니다. 음성 실습은 `WHISPER_MODEL_SIZE`를 `tiny`로 줄입니다. 2-1이 느리면 모델을 `qwen3-vl:2b`로 바꿉니다. |

## 실습 파일

| 파일 | 내용 |
|------|------|
| `hello.py` | 실행 환경 확인용 Hello 출력 |
| `gpu_test.ipynb` | GPU(CUDA) 사용 가능 여부, VRAM, faster-whisper GPU 로딩 확인 노트북 |
| `1.ollama_test.py` | `requests`로 Ollama REST API(`/api/generate`)를 직접 호출해 텍스트 답변 받기. 연결 오류, 시간 초과 같은 예외 처리 포함 |
| `2-1.ai_docent.py` | **이미지 → 텍스트**: `gemma4:e2b` 모델로 `imgs/img01.jpg`를 "전체 장면 / 주요 객체 / 배경 / 상황" 형식으로 설명 (AI 도슨트) |
| `2-2.ai_docent_qwen3-v1.py` | 같은 실습을 비전 모델 `qwen3-vl:2b`로 수행해 결과 비교 |
| `2-3.image_draw.py` | **텍스트 → 이미지**: `x/flux2-klein` 모델로 이미지를 생성해 `img_output/`에 저장 (2026.09 기준 macOS에서만 지원) |
| `3-1.mp3_stt_tts_winplayer.py` | **음성 파일 → STT → LLM → TTS**: `voice/voice1.mp3`를 faster-whisper로 텍스트 변환 → Ollama(`exaone3.5:2.4b`) 답변 → edge-tts로 `voice/answer.mp3` 생성 → WSL에서 Windows 기본 플레이어로 재생 |
| `3-2.mp3_stt_tts_linuxplayer.py` | 3-1과 같은 흐름이지만 pygame으로 바로 재생. Windows·macOS·Linux 모두 동작 (WSL에서는 PulseAudio 사용) |
| `3-3.voice_chat_stt.py` | **마이크 음성 챗**: PulseAudio `parecord`로 5초 녹음(WSL은 `RDPSource`) → STT → Ollama → edge-tts → mpg123/pygame으로 출력. 대화 히스토리를 최근 10개로 유지하는 반복 대화 앱 |
| `3-4.voice_chat_piper.py` | **미션**: 3-3의 TTS를 오프라인 TTS인 **Piper**(한국어 `piper-kss-korean.onnx`)로 바꾸고, 녹음은 `sounddevice`로 처리해 모든 운영체제에서 동작. 출력은 paplay → aplay → pygame 순서로 시도 (Windows·macOS는 pygame으로 재생) |
