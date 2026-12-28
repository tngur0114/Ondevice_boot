# 전세보증금 반환 절차 내비게이터

계약이 끝났는데 보증금을 돌려받지 못한 세입자가 다음 행동과 근거를 확인하는 한국어 RAG 챗봇이다. “다음 주에 이사해도 될까요?”처럼 상황에 따라 답이 달라지는 질문에 법령, 판례, 생활법령의 출처를 연결한다. 사진을 올린 경우에는 추출된 내용을 사용자가 확인한 뒤 상담에 반영한다.

**가천대학교 온디바이스 AI(고급) · 6팀**  
[서비스 기획](docs/prd-jeonse-chatbot.md) · [구현 기록](docs/tasks-jeonse-chatbot.md) · [API 명세](docs/API.md) · [실험 요약](presentation/발표용_요약.md) · [상담 PDF 예시](presentation/예시_상담요약.pdf)

이 저장소의 실행 대상은 FastAPI 서버다. 별도 화면 없이 브라우저의 **/docs**에서 모든 API를 호출할 수 있다. 모델 계정이 없어도 1단계의 데이터 검사와 실험 결과 열람은 가능하다.

## 1. 저장소 받기와 데이터 검사

Python 3.12와 Git이 필요하다. 아래 명령은 저장소를 처음 받는 경우다. 이미 받았다면 Project 폴더로 이동한다.

~~~bash
git clone https://github.com/tngur0114/Ondevice_boot.git
cd Ondevice_boot/Project
~~~

Windows PowerShell에서는 다음 명령을 실행한다.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -X utf8 data/verify.py
~~~

Ubuntu 24.04에서는 다음 명령을 실행한다.

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python data/verify.py
~~~

정상이라면 `PASS 25 questions 16 multi`와 `PASS 30 questions 17 multi`가 출력된다. 이 검사는 조각 ID와 채점 규칙을 확인한다. 모델 추론 성적은 5절에서 다룬다. Windows에서 가상환경 활성화가 막히면 이후 명령의 `python`을 `.\.venv\Scripts\python.exe`로 바꿔 실행한다.

## 2. 서버 설치와 원격 모델 연결

~~~bash
python -m pip install -r requirements.txt
python -c "from pathlib import Path; p=Path('.env'); p.exists() or p.write_bytes(Path('.env.example').read_bytes())"
~~~

uv 사용자는 위 설치 명령 대신 활성화한 가상환경에서 `uv pip install -r requirements.txt`를 실행해도 된다.

Project 폴더의 `.env`를 열어 교육용 Furiosa RNGD 서버에서 발급받은 실제 값을 입력한다. 서버 주소와 키는 공개 저장소에 포함하지 않는다.

~~~dotenv
RNGD_BASE_URL=https://your-server.example/v1
RNGD_API_KEY=replace-with-your-key
~~~

예시 주소는 동작하지 않는다. 제공받은 API 기본 주소를 그대로 쓰고 `/chat/completions`를 붙이지 않는다. [npu.py](npu.py)는 이 주소 아래의 채팅, 임베딩, `/rerank`를 호출한다. 서버마다 모델 ID가 다르면 다음 환경 변수로 맞춘다.

|기능|환경 변수|기본 모델 (furiosa-ai/ 접두사)|
|---|---|---|
|답변 생성|ANSWER_MODEL|EXAONE-4.5-33B-FP8|
|질문과 문서 벡터화|EMBEDDING_MODEL|Qwen3-Embedding-8B|
|근거 재정렬|RERANKER_MODEL|Qwen3-Reranker-8B|
|서류 사진 읽기|VISION_MODEL|Qwen3-VL-32B-Instruct|
|비교 실험|COMPARE_MODEL|gpt-oss-120b|

## 3. 벡터 DB 구축과 서버 실행

~~~bash
python build_db.py
python -m uvicorn main:app --host 127.0.0.1 --port 8000
~~~

첫 명령은 원격 임베딩 모델을 사용한다. 불러온 청크와 저장된 청크가 각각 **74개**인지 확인한다. `chroma_db/`의 jeonse 컬렉션을 초기화하므로 첫 실행, 자료 변경, 임베딩 모델 교체 때만 서버를 끄고 실행한다. 다음부터는 가상환경을 켜고 두 번째 명령만 실행한다.

1. [Swagger UI](http://127.0.0.1:8000/docs)에서 **POST /chat → Try it out**을 선택한다.
2. 예시 본문 전체를 다음 JSON으로 바꾸고 **Execute**를 누른다.

~~~json
{
  "user_id": "demo_01",
  "question": "계약이 끝났는데 보증금을 못 받았습니다. 임차권등기명령은 어느 법원에 신청하나요?"
}
~~~

3. 응답 코드 200과 `answer`, `sources`, `session_id`를 확인한다. 후속 질문에는 같은 user_id와 받은 session_id를 보낸다.
4. 사진 기능은 **POST /documents/read**에 [모의 계약서](test_images/A1_contract_clean.jpg)를 올려 확인한다. 추출값을 검토한 뒤 [API 예시](docs/API.md)에 따라 situation과 confirmed를 전송한다.
5. 상담을 마치면 **POST /sessions/{session_id}/end**를 호출하고 **GET /sessions/{session_id}/report**로 PDF를 받는다. 두 요청 모두 같은 user_id를 사용한다.

> 실습용 참고 서비스다. 로그인 기능이 없으므로 외부에 포트를 공개하지 않는다. 사진과 질문은 원격 모델에 전달될 수 있다. 가상 서류만 사용하고 상담 기록이 담긴 storage/는 공유하지 않는다.

## 4. 데이터와 검색 구조

[build_db.py](build_db.py)가 [검색용 JSONL](data/chunks.jsonl)을 읽어 Chroma에 저장한다. [rag.py](rag.py)는 일반 질의에서 후보 20개를 검색한 뒤 재정렬한 상위 5개를 사용한다. 절차형 질문은 단계별 검색어마다 상위 3개를 고른다. [procedure.py](procedure.py)는 단계 구성을, [followup.py](followup.py)는 이어지는 질문 처리를 맡는다.

**전수혁 담당 · 데이터 확보와 전처리**  
법령 3종, 생활법령 2종, 대법원 판결 1건을 조문·소제목·판시 내용 단위로 나눴다. 보관용 776개에서 주제에 맞는 내용을 선별하고 생활법령 HTML로 보완했다. v2의 66개 ID를 유지하면서 임차주택과 임차인 범위, 민사조정, 소액사건심판, 해지 통지에 관한 8개를 추가했다.

- [출처표](data/sources.csv)에서 ID별 원문 URL과 시행일·선고일·작성 기준일을 확인한다.
- [데이터 인계서](data/README.md)에 수집 기준과 이용 조건을 정리했다. 새 DB에는 74개만 넣는다. 보관본, 추가분, 정답표를 함께 색인하면 중복이나 평가 데이터 유출이 발생한다.
- 원문에서 다시 분할할 때만 `python -m pip install lxml`과 Poppler의 `pdftotext`가 필요하다. Ubuntu에서는 `sudo apt install poppler-utils`로 설치한다. `python data/build.py` 실행 시 생성 파일을 덮어쓴다. 변경한 뒤에는 1단계 검사와 DB 재구축을 진행한다.

## 5. 평가 재현과 기록

~~~bash
python evaluate.py score
~~~

원격 모델 사용 권한과 구축된 DB가 필요하다. [기본 질문](data/test_core.csv) 25건과 [근거 정답표](data/answers_core.csv)를 사용한다. 모델 호출에 시간이 걸릴 수 있다. `python evaluate.py rag`로 검색 사용 여부에 따른 비교 자료를 만든다. 실행 결과는 results/에서 확인한다. 동일 조건의 답변 JSONL이 있으면 기존 파일을 다시 읽으므로 새로 측정할 때는 해당 파일을 다른 폴더로 먼저 옮긴다.

별도 예측 파일을 채점할 때는 [채점기](data/score.py)를 사용한다. 한 줄에 한 문항씩 `{"id":"Q04","citations":["EASY12"],"abstain":false}` 형식으로 기록한다. 25행은 `python data/score.py predictions.jsonl --core`, 30행은 `python data/score.py predictions.jsonl`로 채점한다. 복수 정답은 accepted_sets의 묶음 하나를 충족하면 된다. Q21~25는 빈 인용과 답변 유보가 모두 필요하다.

|팀 발표 당시 실험|측정값|
|---|---|
|기본 25문항 마지막 측정|지정 근거 19/20, 근거 없는 질문 유보 5/5|
|전체 응답 시간 25건|평균 5.61초, 최대 9.47초|
|초기 답변 내용 비교|RAG 적용 19/25, 미적용 14/25|

근거 ID 일치와 문장 내용 평가는 서로 다르다. 내용 비교는 AI가 먼저 채점하고 팀이 일부를 확인했다. 같은 문항을 보며 코드를 수정했고 마지막 측정 후 추가 수정도 있었다. 위 표는 [발표 자료](presentation/)의 기록이며 최신 코드의 독립 시험 결과로 해석하지 않는다.

## 6. 실행 중 자주 만나는 문제

|증상|확인할 내용|
|---|---|
|첫 화면에 준비 중 표시|첨부본의 static/에는 화면 파일이 없다. /docs를 연다.|
|환경 변수 오류 또는 401|Project/.env와 서버 접근 권한을 확인하고 재시작한다.|
|검색 결과 없음|build_db.py의 저장 수가 74인지, 임베딩 모델이 구축 시점과 같은지 확인한다.|
|422|요청 필드와 confirmed 값을 [API 명세](docs/API.md)와 비교한다.|
|503 또는 시간 초과|모델 주소와 제공 상태를 확인한다. 선택적으로 python local_models.py로 검색용 대체 모델을 준비할 수 있다. 답변 생성은 여전히 원격 서버가 필요하다.|

기획 문서와 [발표 노트북](presentation/노트북/)은 팀 실습 당시 경로를 포함한다. 실행은 이 README의 Project 경로와 가상환경을 기준으로 한다.

