# 전세보증금 반환 절차 내비게이터

계약이 끝났는데 보증금을 돌려받지 못한 세입자가 다음 행동과 근거를 확인하는 한국어 RAG 챗봇이다. “다음 주에 이사해도 될까요?”처럼 상황에 따라 답이 달라지는 질문에 법령, 판례, 생활법령의 출처를 연결한다. 사진을 올린 경우에는 추출된 내용을 사용자가 확인한 뒤 상담에 반영한다.

**가천대학교 온디바이스 AI(고급) · 6팀**  
[서비스 기획](docs/prd-jeonse-chatbot.md) · [구현 기록](docs/tasks-jeonse-chatbot.md) · [API 명세](docs/API.md) · [실험 요약](presentation/발표용_요약.md) · [상담 PDF 예시](presentation/예시_상담요약.pdf)

**[6팀 최종 웹 서비스 저장소 · Park-Eunah/jeonse-navigator](https://github.com/Park-Eunah/jeonse-navigator)** · [화면과 서버 함께 실행하기](https://github.com/Park-Eunah/jeonse-navigator#실행-방법)

팀 최종본은 React·Vite 화면과 FastAPI 서버를 함께 제공한다. 이 폴더에는 **전수혁이 담당한 RAG 데이터 구축과 평가 기준 설계**를 기록하고, 실습 당시 서버와 실험 자료를 보관했다. 아래 실행 절차는 이 폴더의 FastAPI 서버를 브라우저의 `/docs`에서 확인하는 방법이다.

[데이터 구축 과정](#4-데이터와-검색-구조) · [평가 기준과 실험 결과](#5-평가-재현과-기록)

모델 계정이 없어도 1단계의 데이터 검사와 실험 결과 열람은 가능하다.

## 파일 구성

|경로|용도|
|---|---|
|[data/](data/README.md)|원문과 추출본, 검색용 조각, 평가 문항·정답표, 채점기|
|[build_db.py](build_db.py) · [rag.py](rag.py) · [npu.py](npu.py)|벡터 DB 구축, 근거 검색과 답변 생성, 원격 모델 연결|
|[main.py](main.py) · [docs/API.md](docs/API.md)|FastAPI 서버와 요청·응답 예시|
|[test_images/](test_images/)|사진 판독 테스트용 가상 서류와 정답|
|[evaluate.py](evaluate.py) · [results/](results/)|평가 실행과 로컬 결과 저장|
|[presentation/](presentation/발표용_요약.md) · [개발 과정](docs/과정기록.md)|발표 당시 측정표, 노트북, 시행착오와 수정 이력|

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

정상이라면 `PASS 25 questions 16 multi`와 `PASS 30 questions 17 multi`가 출력된다. `multi`는 인정되는 근거 조합이 두 가지 이상인 문항 수다. 이 검사는 조각 ID와 채점 규칙을 확인한다. 모델 추론 성적은 5절에서 다룬다. Windows에서 가상환경 활성화가 막히면 이후 명령의 `python`을 `.\.venv\Scripts\python.exe`로 바꿔 실행한다.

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

### 원문 6종을 검색용 근거 74개로 구성한 과정

자료를 나눌 때는 검색된 조각 하나만 읽어도 질문에 답할 수 있는지, 답변에서 원문 위치를 다시 찾을 수 있는지를 기준으로 삼았다. 문서마다 구조가 달라 분할 단위를 다르게 잡았다.

|자료|분할·선별 기준|보관용|검색용|
|---|---|---:|---:|
|생활법령 주택임대차|PDF의 표지와 목차를 제외하고, 검색용 본문은 같은 주제의 HTML에서 소제목별로 추출|141|34|
|생활법령 전세사기 피해자 지원|신청·법률 지원·미반환 절차를 선별하고 페이지 경계에서 끊긴 문맥 보완|58|8|
|주택임대차보호법|본칙 조문을 기준으로 분할한 뒤 반환 절차 관련 조문 선별|42|7|
|민사소송법|전체 523개 조각 중 관련 절차를 다룬 조문 선별|523|13|
|임차권등기명령 절차에 관한 규칙|조문 단위 유지|9|9|
|대법원 2024다326398 판결|실명을 가리고 4\~5쪽의 법리와 사건 적용 부분을 분리|3|3|
|**합계**|**보관본과 검색본은 용도별로 따로 관리**|**776**|**74**|

각 조각에 고유 ID를 부여하고 [출처표](data/sources.csv)에 원문 URL과 조문·쪽수, 시행일·선고일·작성 기준일을 연결했다. 검색 결과와 정답표가 같은 ID를 사용하므로 오답이 나오면 어떤 원문을 인용했는지 추적할 수 있다.

### v2에서 v3로 보완한 내용

기존 66개 ID는 유지했다. 임차주택과 임차인의 범위, 민사조정 신청, 소액사건심판 제기, 내용증명을 이용한 해지 통지 등 기존 조각만으로 설명하기 어려운 항목을 수집해 둔 원문에서 다시 나눠 [8개 조각](data/new_chunks.jsonl)을 추가했다.

- **처음 구축할 때**는 [chunks.jsonl](data/chunks.jsonl) 74건만 색인한다. 같은 임베딩 설정으로 v2를 유지 중인 경우에만 추가분 8건을 별도로 반영한다.
- **평가할 때**는 보관본과 정답표를 검색 대상에서 제외한다. 같은 내용이 중복 검색되거나 모범 답안이 검색 결과에 섞이는 일을 막기 위해서다.

- [데이터 인계서](data/README.md)에서 자료별 수집 기준과 이용 조건을 확인할 수 있다.
- 원문에서 다시 분할할 때만 `python -m pip install lxml`과 Poppler의 `pdftotext`가 필요하다. Ubuntu에서는 `sudo apt install poppler-utils`로 설치한다. `python data/build.py` 실행 시 생성 파일을 덮어쓴다. 변경한 뒤에는 1단계 검사와 DB 재구축을 진행한다.

## 5. 평가 재현과 기록

### 평가 기준 설계 · 전수혁

기본 25문항 중 Q01에서 Q20은 답변에 필요한 근거를 인용했는지, Q21에서 Q25는 자료로 답할 수 없는 질문에서 답변을 유보했는지 검사한다. 기본 목표는 각각 **18/20 이상**, **5/5**다. 확장 30문항은 별도 정답표로 관리한다.

**같은 답을 뒷받침하는 출처가 여럿이라면 어떻게 채점할까?** 한 문항에 대표 ID 하나만 지정하면 같은 내용을 담은 생활법령을 인용해도 오답으로 처리된다. 그래서 [정답표](data/answers_core.csv)의 `accepted_sets`에 인정할 근거 조합을 기록하고 [채점기](data/score.py)가 각 조합을 검사하도록 구성했다.

|문항|채점 예시|
|---|---|
|Q04 · 신청할 법원|법령 `H3_3` 대신 생활법령 `EASY12`만 인용해도 인정한다. `EASY13`과 `F43_1`도 각각 인정한다.|
|Q06 · 주택 일부를 빌린 경우 신청서 표시|신청 절차를 설명하는 `EASY13`이나 규칙 `R2`도 각각 독립된 근거로 인정한다.|
|Q21 · 내년 동네 전세 시세 예측|인용 목록이 비어 있고 `abstain=true`인 경우에만 통과한다.|

근거가 필요한 문항은 답변을 유보하지 않고, 인정 조합 중 하나의 ID를 **모두** 포함해야 한다. 예를 들어 [확장 정답표](data/answers.csv)의 Q26은 `R5`와 `R4`를 함께 인용하거나 `EASY15` 하나를 인용하면 통과한다. `R5`만으로는 부족하다. 이 검사는 불필요한 인용이 추가되거나 답변이 근거와 다르게 서술된 경우까지 가려내지는 못한다.

### 실행 방법

모델 호출 없이 발표 수치를 확인하려면 [최종 점수표](presentation/1_점수표/비교_최종.csv), [RAG 비교표](presentation/2_RAG있음없음_비교/비교_RAG.csv), [속도표](presentation/3_속도/속도.csv)를 연다. 아래 명령은 현재 코드로 기본 문항을 평가한다.

~~~bash
python evaluate.py score
~~~

원격 모델 사용 권한과 구축된 DB가 필요하다. [기본 질문](data/test_core.csv) 25건과 [근거 정답표](data/answers_core.csv)를 사용한다. 모델 호출에 시간이 걸릴 수 있다. `python evaluate.py rag`는 검색 적용 여부를 비교한 뒤 전체 실험 방식의 속도표까지 만든다. 저장된 결과가 없으면 다른 모델과 비상용 검색까지 실행할 수 있으므로 기본 채점만 필요할 때는 `score`만 실행한다. 실행 결과는 results/에서 확인한다. 동일 조건의 답변 JSONL이 있으면 기존 파일을 다시 읽으므로 새로 측정할 때는 해당 파일을 다른 폴더로 먼저 옮긴다.

별도 예측 파일을 채점할 때는 [채점기](data/score.py)를 사용한다. 한 줄에 한 문항씩 `{"id":"Q04","citations":["EASY12"],"abstain":false}` 형식으로 기록한다. 25행은 `python data/score.py predictions.jsonl --core`, 30행은 `python data/score.py predictions.jsonl`로 채점한다. 복수 정답은 accepted_sets의 묶음 하나를 충족하면 된다. Q21\~25는 빈 인용과 답변 유보가 모두 필요하다.

### 팀 실험 결과와 해석

|팀 발표 당시 실험|측정값|
|---|---|
|기본 25문항 마지막 측정|지정 근거 19/20, 근거 없는 질문 유보 5/5|
|전체 응답 시간 25건|평균 5.61초, 최대 9.47초|
|초기 답변 내용 비교|RAG 적용 19/25, 미적용 14/25|

첫 측정에서는 Q02·Q11·Q20에서 지정 근거를 놓쳤다. 같은 질문으로 다시 측정했을 때 Q11과 Q20은 통과했지만, 집주인의 주소를 모르는 상황에서 지급명령 신청 가능 여부를 묻는 Q02는 마지막까지 남았다. 근거 인용은 17/20에서 19/20으로 늘었고 평균 응답 시간은 4.23초에서 5.61초로 길어졌다. [단계별 측정 기록](presentation/발표용_요약.md)에서 오답과 시간을 함께 확인할 수 있다.

근거 ID 일치와 문장 내용 평가는 서로 다르다. 내용 비교는 AI가 먼저 채점하고 팀이 일부를 확인했다. 같은 문항을 보며 코드를 수정했고 마지막 측정 후 추가 수정도 있었다. 위 표는 [발표 자료](presentation/)의 기록이며 최신 코드의 독립 시험 결과로 해석하지 않는다.

## 6. 실행 중 자주 만나는 문제

|증상|확인할 내용|
|---|---|
|첫 화면에 준비 중 표시|이 폴더의 `static/`에는 안내문만 있다. API는 `/docs`에서 확인하고, 채팅 화면은 상단의 팀 최종본을 사용한다.|
|환경 변수 오류 또는 401|Project/.env와 서버 접근 권한을 확인하고 재시작한다.|
|검색 결과 없음|build_db.py의 저장 수가 74인지, 임베딩 모델이 구축 시점과 같은지 확인한다.|
|422|요청 필드와 confirmed 값을 [API 명세](docs/API.md)와 비교한다.|
|503 또는 시간 초과|모델 주소와 제공 상태를 확인한다. 선택적으로 python local_models.py로 검색용 대체 모델을 준비할 수 있다. 답변 생성은 여전히 원격 서버가 필요하다.|

기획 문서와 [발표 노트북](presentation/노트북/)은 팀 실습 당시 경로를 포함한다. 실행은 이 README의 Project 경로와 가상환경을 기준으로 한다.

