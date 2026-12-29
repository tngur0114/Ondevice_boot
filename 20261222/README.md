# 2026.12.22 | Transformer의 Attention과 Furiosa RNGD API 실습

전날에는 PC에서 Ollama로 모델을 실행했다. 이번에는 Furiosa RNGD 서버에 올라간 모델을 API로 호출했다. 오전에는 Transformer가 문맥을 계산하는 과정을 살펴보고, 오후에는 LangChain으로 질문을 구성하고 응답을 Python에서 사용할 수 있는 형태로 변환했다.

## 1. Transformer는 어떤 순차 계산을 줄였나

RNN은 앞 시점의 은닉 상태를 받아 다음 시점을 계산한다. 긴 문장의 처음과 끝에 있는 단어가 서로 영향을 주려면 여러 시점을 거쳐야 한다. Transformer의 Self-Attention은 각 토큰이 같은 층에서 다른 토큰과 직접 관련도를 계산한다. 입력 전체가 주어지면 여러 위치를 한 번에 처리할 수 있다.

그런데 채팅 모델은 여전히 한 토큰씩 답을 생성한다. **이미 주어진 문장의 여러 위치를 함께 계산하는 것과 아직 정해지지 않은 다음 토큰을 예측하는 것은 다른 문제다.**

- **학습**에서는 정답 문장을 한 칸 밀어 디코더에 입력한다. 미래 토큰만 가리면 각 위치의 다음 토큰을 병렬로 예측할 수 있다.
- **Prefill**에서는 입력 프롬프트를 한꺼번에 처리하고 각 층의 Key와 Value를 캐시에 저장할 수 있다.
- **Decode**에서는 방금 선택한 토큰을 다음 단계의 입력으로 사용한다. 이전 K와 V를 재사용해도 다음 입력이 정해져야 이어서 계산할 수 있다.

### 1.1 Query, Key, Value

“로봇이 장애물을 감지하고 **그것을** 피했다”에서 ‘그것’이 가리키는 대상을 찾는 상황을 생각해 볼 수 있다.

| 구분 | 역할 | 예문에서의 의미 |
|---|---|---|
| Query | 현재 위치에서 찾는 정보 | ‘그것’과 관련 있는 앞말을 찾는 기준 |
| Key | 각 위치가 비교에 제공하는 특징 | ‘로봇’, ‘장애물’ 등이 가진 비교용 특징 |
| Value | 관련도에 따라 가져올 정보 | 각 위치에서 현재 표현에 반영할 내용 |

실제로는 토큰의 입력 벡터에 학습된 서로 다른 행렬을 곱해 Q, K, V를 만든다. 어느 단어를 얼마나 참고할지는 계산 결과로 정해진다.

```math
Q = XW_Q, \qquad K = XW_K, \qquad V = XW_V
```

```math
\mathrm{Attention}(Q,K,V) = \mathrm{softmax}\left(\frac{QK^{\top}}{\sqrt{d_k}} + M\right)V
```

1. Query와 모든 Key를 내적해 위치별 관련도 점수를 계산한다.
2. 각 점수를 Key 벡터 차원의 제곱근으로 나눈다. 차원이 커질수록 내적 값의 분산이 커져 softmax가 한쪽에 지나치게 집중되는 현상을 줄이기 위해서다.
3. 미래 토큰을 가릴 때는 마스크 M에서 미래 위치에 음의 무한대(−∞)를, 나머지 위치에 0을 넣는다. 이 마스크를 점수에 더하면 softmax를 거친 미래 위치의 가중치는 0이 된다.
4. 각 행에 softmax를 적용해 가중치를 구하고, 이 가중치로 Value 벡터를 가중합한다.

예를 들어 한 행의 가중치가 0.2, 0.7, 0.1이면 해당 위치의 출력은 다음과 같다.

```math
O_i = 0.2V_1 + 0.7V_2 + 0.1V_3
```

### 1.2 인코더와 디코더에서 Q, K, V가 오는 곳

| Attention | Q | K와 V | 참조 범위 |
|---|---|---|---|
| 인코더 Self-Attention | 원문 표현 | 같은 원문 표현 | 원문 전체 |
| 디코더 Masked Self-Attention | 생성 중인 문장 표현 | 같은 문장 표현 | 현재와 이전 위치 |
| 디코더 Cross-Attention | 디코더의 중간 표현 | 인코더의 최종 출력에서 각각 변환 | 원문 전체 |

번역할 때 디코더는 앞서 생성한 단어를 보고 다음에 필요한 정보를 정한 뒤, Cross-Attention으로 원문의 관련 부분을 참고한다. 이 구조는 논문의 인코더·디코더 번역 모델을 기준으로 한다. 디코더 전용 언어 모델에서는 프롬프트와 생성 토큰을 한 시퀀스에 놓고 Causal Self-Attention을 적용한다.

### 1.3 Multi-Head Attention과 메모리

논문의 base 모델은 인코더와 디코더에 각각 6개 블록을 쌓았다. 토큰 임베딩에 위치 정보를 더하고, 각 블록에서는 Attention과 위치별 Feed Forward 연산에 잔차 연결과 정규화를 적용한다.

| 토큰이 10개인 경우 | 행렬 크기 |
|---|---|
| 블록 입력 | 10 × 512 |
| 8개 헤드 중 한 헤드의 Q, K, V | 각각 10 × 64 |
| 한 헤드의 점수와 가중치 행렬 | 각각 10 × 10 |
| 가중합한 한 헤드의 출력 | 10 × 64 |
| 8개 출력을 이어 붙인 뒤 출력 투영 | 10 × 512 |

헤드마다 다른 가중치를 학습하므로 하나의 문장에서도 서로 다른 관계를 반영할 수 있다. 입력 길이가 10에서 20으로 늘면 헤드 하나의 점수 개수는 100개에서 400개로 증가한다. 전체 문맥의 점수 행렬을 그대로 저장할 경우 메모리 부담도 커진다. 반면 KV 캐시를 활용하는 한 토큰 생성 단계에서는 새 Query 하나를 기존 Key들과 비교하므로 점수는 한 행만 필요하다.

## 2. 논문의 성능 수치 읽기

강의자료 17\~21쪽에서 다룬 Vaswani 외, *Attention Is All You Need* (2017)의 결과를 네 가지 질문으로 정리했다.

| 질문 | 정리 |
|---|---|
| 기존 방법의 병목은 무엇인가? | 순환 구조에서는 이전 시점의 계산이 끝나야 다음 시점으로 넘어갈 수 있다. |
| 핵심 기여는 무엇인가? | 순환 연산 없이 Attention 중심으로 토큰 사이의 관계를 계산해 학습 시 위치별 병렬 처리가 가능해졌다. |
| 어떤 조건에서 평가했는가? | WMT14 번역 과제에서 big 모델은 영어→독일어 28.4 BLEU, 영어→프랑스어 41.8 BLEU를 기록했다. P100 GPU 8대에서 base는 약 12시간, big은 약 3.5일 학습했다. |
| 어디까지 해석할 수 있는가? | BLEU는 번역문과 참조 번역의 구문 일치도를 바탕으로 한 품질 지표다. 이 수치와 학습 시간만으로 RNGD의 생성 속도나 서비스 응답 지연을 판단할 수 없다. |

성능을 비교할 때는 기준 모델, 하드웨어와 정밀도, 시퀀스 길이와 배치 크기, 측정 구간을 확인한다. 특히 API 응답 시간에는 서버 대기와 네트워크 전송도 포함될 수 있다.

## 3. RNGD 서버 연결과 실행 환경

### 3.1 실습 환경 준비

저장소 최상위 폴더에서 PowerShell을 열고 다음 순서로 진행한다.

```powershell
cd .\20261222\practice
uv sync --locked
uv run python -c "import langchain_openai, langchain_core, dotenv, ipykernel; print('OK')"
if (!(Test-Path .env)) { Copy-Item .env_example .env }
code .
```

빈 프로젝트를 만드는 경우에는 `uv init --bare --python 3.12`와 `uv add`를 사용한다. 여기에는 [pyproject.toml](./practice/pyproject.toml)과 [uv.lock](./practice/uv.lock)이 있으므로 `uv sync`로 수업 환경을 복원한다. 강의 공통 환경에는 이후 수업용 패키지도 포함돼 있다.

[.env_example](./practice/.env_example)을 복사한 뒤 로컬의 `.env`에 발급받은 키를 입력한다.

| 변수 | 설정 |
|---|---|
| `RNGD_BASE_URL` | OpenAI 호환 API의 기본 주소. 마지막 경로는 `/v1` |
| `RNGD_API_KEY` | 수업용 인증 키. 저장소 업로드 대상에서 제외 |
| `RNGD_MODEL` | 실습에 사용한 `furiosa-ai/Qwen3-30B-A3B-FP8` |

VS Code에서 `practice`를 열고 노트북 커널로 `.venv`의 Python 3.12를 선택한다. 노트북에서 `../.env`를 읽으므로 작업 디렉터리는 `practice/1.langchain_basic`이어야 한다. 설정 변경 후에는 커널을 재시작하고 첫 셀부터 실행한다.

### 3.2 모델 목록과 호출 경로

강의자료의 SDK 예시에서는 `client.models.list()`로 모델 ID를 확인하고 `client.chat.completions.create()`로 답변을 요청한다. 실습 노트북에서는 같은 서버를 LangChain의 `ChatOpenAI`로 호출했다. 클래스 이름이 같아도 실제 요청 대상은 `base_url`과 `model`로 결정된다.

| API 경로 | 역할 |
|---|---|
| `GET /v1/models` | 사용 가능한 모델 ID 확인 |
| `POST /v1/chat/completions` | 역할별 메시지를 입력해 대화 응답 생성 |
| `POST /v1/embeddings` | 텍스트를 벡터로 변환하는 별도 요청 |

강의자료의 텍스트 생성 예시는 GPT-OSS 120B였고, 저장한 실행 결과에는 Qwen3-30B-A3B-FP8이 표시됐다. MoE(Mixture of Experts)는 라우터가 입력 토큰에 따라 일부 전문가를 선택하는 구조다. 모델명의 30B는 전체 파라미터 규모, A3B는 토큰당 활성화되는 약 30억 개의 파라미터를 뜻한다. 일부만 계산하더라도 나머지 전문가의 가중치를 저장할 공간은 필요하다.

## 4. LangChain 실습

### 4.1 [01 · RNGD 연결 확인](./practice/1.langchain_basic/01_openai_test.ipynb)

`load_dotenv(override=True, dotenv_path="../.env")`로 설정을 읽었다. `os.getenv()`로 빠진 변수를 먼저 찾고 세 값이 준비되면 `os.environ`에서 가져와 모델 객체를 초기화했다.

```python
llm = ChatOpenAI(
    base_url=base_url,
    api_key=api_key,
    model=model,
    temperature=0,
)
response = llm.invoke("안녕하세요. 한 문장으로 자기소개를 해주세요.")
print(response.content)
```

저장된 출력에서는 Qwen이 자신을 소개하고 질문 응답, 텍스트 생성, 다국어 대화가 가능하다고 답했다. 한 문장으로 요청했지만 실제 답은 두 문장이었다. 호출 성공 여부와 요청한 형식을 지켰는지는 따로 확인할 필요가 있다.

### 4.2 [02 · Chat Model과 응답 확인](./practice/1.langchain_basic/02_chat_model.ipynb)

| 호출 또는 속성 | 확인한 내용 |
|---|---|
| `llm.invoke(...)` | 완성된 응답을 `AIMessage`로 반환한다. |
| `response.content` | 응답에서 본문을 꺼낸다. Markdown 형식은 `display(Markdown(response.content))`로 표시할 수 있다. |
| `llm.stream(...)` | 응답 조각이 도착할 때마다 `chunk.content`를 출력한다. 한 조각이 항상 한 토큰인 것은 아니다. |
| `response.usage_metadata` | 입력과 출력에 사용된 토큰 수를 확인한다. |

“안녕”을 입력한 셀에서는 입력 73개, 출력 47개로 총 **120토큰**이 기록됐다. 화면에 보이는 두 글자만으로 API 사용량을 추정하기 어렵다. 모델이 처리하는 메시지 형식 등도 영향을 줄 수 있다.

스트리밍 예제에서는 최신 LangChain 버전을 물었는데 답변에 2024년 6월 기준이라고 표시됐다. 응답이 실시간으로 화면에 나타나더라도 정보가 최신이라는 보장은 없다.

### 4.3 [03 · 프롬프트와 대화 기록](./practice/1.langchain_basic/03_prompt_message.ipynb)

`PromptTemplate`은 변수를 채워 문자열 형태의 프롬프트를 만들고, `ChatPromptTemplate`은 역할을 구분한 메시지를 구성한다. 시스템 메시지에는 모델이 맡을 역할과 출력 규칙을, 사용자 메시지에는 실제 질문을 넣었다.

**이전 질문을 기억하는 과정**

1. 사용자가 고객 정보를 외부로 보낼 수 없어 로컬 LLM을 도입하려 한다고 말한다.
2. 이전 질문과 답변을 `HumanMessage`, `AIMessage`로 만들어 `history`에 저장한다.
3. `MessagesPlaceholder` 자리에 대화 목록을 넣고 도입 이유를 다시 묻는다.
4. 모델은 고객 정보 유출 방지와 데이터 보안을 이유로 답했다. 후속 질문과 답변도 목록에 추가했다.

이전 대화를 다시 입력에 포함했기 때문에 앞선 질문에 이어 답할 수 있었다. 대화가 길어지면 함께 전달하는 기록도 늘어 입력 토큰이 증가한다.

**번역 템플릿 실습**

```python
messages = template.invoke({
    "source_language": "한국어",
    "target_language": "영어",
    "text": "하이브리드 LLM은 민감한 데이터는 로컬 모델로, 복잡한 질문은 클라우드 모델로 처리합니다."
})
response = llm.invoke(messages)
```

출발 언어, 목표 언어, 번역할 문장을 키로 구분해 전달했다. 시스템 메시지에는 양자화 문장 한 쌍을 예시로 넣어 한국어 원문과 영어 번역을 구분하도록 했다. 예시 없이 지시하는 방식은 zero-shot, 한 쌍을 주면 one-shot, 여러 쌍을 주면 few-shot이다.

### 4.4 [04 · Output Parser로 응답 변환](./practice/1.langchain_basic/04_output_parser.ipynb)

사람이 읽을 때는 답변 본문만으로 충분하지만, 프로그램에서 추천 점수만 비교하려면 항목별로 값을 꺼낼 수 있어야 한다.

| 파서 | 노트북에서 확인한 결과 |
|---|---|
| `StrOutputParser` | 로컬 LLM 설명 본문을 추출했다. 저장된 출력의 타입 표시는 `TextAccessor`였다. |
| `JsonOutputParser` | Llama의 이름, 공개 연도, 개발사를 담은 Python 딕셔너리를 얻었다. |
| `PydanticOutputParser` | 추천 방식, 점수, 이유를 `LLMRecommendation` 객체로 받았다. |
| `CommaSeparatedListOutputParser` | 쉼표로 구분한 도구 이름을 Python 리스트로 변환했다. |

JSON은 데이터를 표현하는 텍스트 형식이다. 파싱을 거쳐 Python 딕셔너리가 되면 `result["creator"]`처럼 키로 접근할 수 있다.

Pydantic 실습에서는 `deployment`, `score`, `reason`의 타입을 선언하고 `parser.get_format_instructions()`로 만든 출력 지시문을 `.partial()`로 미리 채웠다. 고객 개인정보를 다루는 상황에 대해 **하이브리드, 9점**이 반환됐다. 이 점수는 모델의 추천 결과다. 코드에서 `score: int`는 정수 타입을 확인하며, 1\~10 범위까지 강제하려면 별도의 범위 조건이 필요하다.

### 4.5 [05 · Runnable과 LCEL](./practice/1.langchain_basic/05_runnable.ipynb)

앞 실습에서는 프롬프트, 모델, 파서를 각각 호출했다. 세 단계의 입력과 출력이 연결되므로 LCEL(LangChain Expression Language)의 `|` 연산자로 묶을 수 있다.

```python
# 각 단계의 반환값을 직접 전달
messages = prompt.invoke({"topic": "로컬 LLM"})
response = llm.invoke(messages)
result = parser.invoke(response)

# 같은 흐름을 하나의 체인으로 구성
chain = prompt | llm | parser
result = chain.invoke({"topic": "로컬 LLM"})
```

이 체인에서는 입력 딕셔너리가 메시지로 바뀌고, 모델이 반환한 `AIMessage`에서 파서가 본문을 꺼낸다. 출력이 예상과 다를 때는 각 단계의 반환값과 다음 단계가 요구하는 입력을 비교하면 된다.

| 구성 요소 | 실습 내용 |
|---|---|
| `RunnablePassthrough` | 입력 딕셔너리를 그대로 전달했다. |
| `RunnablePassthrough.assign()` | 원래 값 `word="gguf"`를 유지하면서 `upper="GGUF"`를 추가했다. |
| `RunnableLambda` | 일반 Python 함수를 체인에 연결해 접두어를 붙이거나 단어 수를 계산했다. |
| `RunnableParallel` | 같은 주제인 Speculative Decoding을 한국어와 영어로 각각 설명한 뒤 두 결과를 키로 구분해 받았다. |

`invoke`는 입력 하나, `batch`는 여러 입력을 처리한다. `stream`은 결과를 조각별로 받는다. 출력할 때 `flush=True`를 설정하면 Python 출력 버퍼를 즉시 비우므로 응답이 도착하는 과정을 보기 쉽다.

**마지막 실습에서는 하이브리드 LLM 설명과 단어 수를 함께 반환했다.**

```python
def count_words(text: str) -> dict:
    return {"text": text, "word_count": len(text.split())}

chain = prompt | llm | parser | RunnableLambda(count_words)
```

저장된 결과는 **390**이었다. `split()`이 공백을 기준으로 나눈 항목의 개수여서 02번의 API 토큰 사용량과는 단위가 다르다. 설명은 모델이 생성하고 개수는 Python 함수가 계산하므로 계산 기준을 코드에서 직접 확인할 수 있다.

## 5. 실행 중 확인할 사항

| 증상 | 확인 방법 |
|---|---|
| 패키지를 찾지 못함 | VS Code 커널이 `practice/.venv`인지 확인하고 `uv sync --locked` 재실행 |
| 환경 변수 누락 | `practice/.env` 위치와 변수 세 개를 확인한 뒤 커널 재시작 |
| 401 응답 | 발급받은 키가 설정됐는지 확인 |
| 404 응답 | 기본 주소의 `/v1`과 서버의 모델 ID 확인 |
| 템플릿 입력 오류 | 중괄호 안의 변수명과 `invoke`에 전달한 딕셔너리 키 비교 |
| 파싱 오류 | 모델의 원문 응답을 확인하고 필드 누락, 타입, 출력 지시문 점검 |

## 6. 같은 호출을 도구와 에이전트로 확장하기

당일 실습은 01\~05에 해당한다. [통합 실습 폴더](../20261224/practice/1.langchain_basic/)에는 06\~09와 해설도 있다. 06에서는 함수를 도구로 등록하고 07에서는 질문에 따라 모델이 선택한 도구와 인자를 확인한다. 08에서 출력 지시를 바꿔 본 뒤 09의 테스트 셀로 결과를 검증한다. 이어서 실행할 때는 [통합본의 환경 설정](../20261224/practice/README.md)을 사용한다.
