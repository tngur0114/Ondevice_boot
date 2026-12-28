# API 안내 (팀원용)

> 2026-12-27 최종. 화면을 만드는 팀원이 이 문서만 보고 화면을 붙일 수 있게 적었다. 적힌 기능은 모두 지금 쓸 수 있다.
> 처음이면 1번 → 2번 → 4번 순서로 읽고, 나머지는 필요할 때 찾아본다. 주소 전체는 12번에 있다.

## 1. 화면은 이 순서로 부른다
이 서비스는 질문을 기다리는 챗봇이 아니다. **AI가 먼저 안내하고, 채팅은 그다음이다.**

| 순서 | 화면에서 하는 일 | 부르는 주소 |
|---|---|---|
| 1 | 계약서나 등기부 사진을 올린다 | `POST /documents/read` |
| 2 | 읽은 값을 입력칸에 채워 보여주고, 사용자가 확인하고 고친다. 직접 입력해도 된다 | 없음 (화면에서 한다) |
| 3 | 사용자가 "확인"을 누르면, 질문을 받지 않고 바로 전체 안내를 보여준다 | `POST /guide` |
| 4 | 채팅으로 더 묻는다. 3번에서 받은 `session_id`를 함께 보낸다 | `POST /chat` |
| 5 | "상담 끝내기"를 누르면 요약 PDF를 만들고 내려받게 한다 | `POST /sessions/{session_id}/end` → `GET /sessions/{session_id}/report` |
| 0 | 전에 상담한 사람이면, 맨 처음에 지난 요약과 상황을 보여주고 맞는지 확인받는다 | `GET /users/{user_id}/memory` |

- **2번(확인)은 건너뛸 수 없다.** `/guide`나 `/chat`에 `situation`을 보낼 때는 `"confirmed": true`를 꼭 함께 보낸다. 없으면 422 오류가 난다.
- `confirmed`는 사용자가 "확인" 버튼을 눌렀을 때만 `true`로 만든다. 사진을 읽은 뒤 화면이 자동으로 `true`를 보내면 안 된다. 서버는 버튼을 정말 눌렀는지 알 수 없다.
- 화면이 기억할 값은 `user_id`와 `session_id` 두 개다. 다른 값은 서버가 저장한다.
- **`/chat`을 부를 때마다 앞에서 받은 `session_id`를 보낸다.** 그러면 앞의 대화와 상황이 이어진다. 상황은 바뀐 값만 다시 보내면 된다. 자세한 것은 10번에 있다.

## 2. 시작하기
설치와 준비는 `README.md`를 따른다. 가상환경을 켜고 `jeonse_chatbot` 폴더에서 서버를 켠다. 끌 때는 `Ctrl + C`를 누른다.
```bash
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```
(이 서버를 만든 컴퓨터에서는 `python` 대신 `../ai_trend_chatbot/.venv/bin/python`을 쓴다.)
- 직접 눌러 보며 시험하는 곳: `http://127.0.0.1:8000/docs` (주소를 고르고 **Try it out → Execute**)
- 화면 파일은 `static/`에 넣는다. `static/index.html`은 `http://127.0.0.1:8000`에서 열리고, `static/style.css`는 `<link rel="stylesheet" href="style.css">`로 연결한다.
- 화면은 꼭 서버 주소로 연다. 파일을 더블클릭하거나 다른 프로그램의 주소로 열면 브라우저가 API 호출을 막는다.
- 서버를 켠 컴퓨터에서만 접속할 수 있다. 시험에는 가짜 정보만 쓴다.

```js
// 화면에서 부르는 예
const response = await fetch("/guide", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ situation: { end_date: "2026-11-30", deposit: 230000000 }, confirmed: true })
});
const data = await response.json();
if (!response.ok) alert(data.detail);   // 오류 문구를 그대로 보여주면 된다
```
답이 오기까지 `/guide`는 약 6~9초, `/chat`은 0.2~6초, `/documents/read`는 사진 한 장에 약 10초 걸린다. 서버를 막 켰을 때나 여러 요청이 겹치면 더 걸린다. 비상용 모델로 답할 때는 `/chat`이 6~16초 걸리고, 서버가 대답 없이 멈춘 경우에는 바꾸는 첫 질문이 약 50초 걸릴 수 있다. 기다리는 동안 "안내를 만들고 있어요" 같은 표시를 보여준다.

## 3. 함께 쓰는 값: `situation` (상황)
| 이름 | 뜻 | 보내는 값 |
|---|---|---|
| `end_date` | 계약 만기일 | `"2026-11-30"` 모양의 글자 |
| `deposit` | 보증금(원) | `230000000`. **쉼표와 따옴표가 없는 숫자** |
| `landlord_reachable` | 집주인과 연락이 되는지 | `true` / `false` / `null` |
| `still_living` | 아직 그 집에 사는지 | `true` / `false` / `null` |
| `planning_to_move` | 이사할 예정인지. `true`면 임차권등기명령을 맨 앞에 안내한다 | `true` / `false` / `null` |
| `notified_2months_before` | 만기 2개월 전까지 끝내겠다고 알렸는지 | `true` / `false` / `null` |
| `rights` | 등기부에 **지금 있는** 권리 | 500자 이내의 글자. 예: `"근저당권 채권최고액 120,000,000원"`. 확인해 보니 없으면 `"없음"`, 모르면 `null` |

- 모르는 값은 빼거나 `null`로 보낸다. **`false`는 "아니오"이고 `null`은 "모름"이다.** 둘을 바꿔 보내면 안내가 달라진다.
- 이름을 잘못 적으면 오류가 난다. 값이 조용히 빠지는 것을 막기 위해서다.

`user_id`(사용자 이름표)와 `session_id`(상담 번호)도 함께 보낸다. `user_id`를 빼면 `demo_user`가 된다. `session_id`를 빼면 새 상담이 시작된다.

## 4. `POST /guide` - 먼저 안내하기
확인된 상황만 보내면 질문 없이 전체 안내를 돌려준다. 상황이 하나는 있어야 한다.

보내는 값:
<!-- 예시: /guide -->
```json
{
  "situation": {
    "landlord_reachable": false,
    "still_living": true,
    "end_date": "2026-11-30",
    "deposit": 230000000
  },
  "confirmed": true
}
```

받는 값 (실제 응답에서 단계는 5개 중 1개, 출처는 19개 중 2개만 남겼다):
```json
{
  "session_id": "3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10",
  "understood_question": null,
  "situation_to_confirm": null,
  "abstain": false,
  "case": [
    {
      "label": "돌려받을 보증금",
      "value": "230,000,000원"
    },
    {
      "label": "만기 후 지난 날짜",
      "value": "27일"
    }
  ],
  "answer": {
    "caution": [
      "임차권등기를 마치기 전에 이사하면 대항력과 우선변제권을 잃을 수 있으므로 이사하기 전에 반드시 임차권등기가 완료되었는지 확인하세요 [17][18]",
      "지급명령 정본이 송달(법원이 서류를 보내 전달하는 것)될 수 없는 경우, 법원은 임차인에게 일정 보정(틀리거나 빠진 것을 고쳐 내는 것)기간 내에 송달할 수 있는 임대인의 주소를 보정하도록 하거나, 주소 보정이 어려울 경우 소 제기 신청을 할 수 있습니다 [19]",
      "보정기한 내에 주소를 보정하지 않으면 지급명령 신청이 각하(요건이 맞지 않아 내용을 따지지 않고 끝내는 것)됩니다 [19]"
    ],
    "summary": "먼저 '내용증명 보내기'부터 하세요. 해결되지 않으면 임차권등기명령 신청하기 → 보증금반환청구소송 하기 → 지급명령이나 민사조정 신청하기 → 강제집행(경매) 신청하기 순서로 검토하세요 [1][5][13][9][12]",
    "order_reasons": [
      "집주인과 연락이 안 되므로 소송을 지급명령보다 앞에 두었습니다 [19]"
    ],
    "steps": [
      {
        "todo": [
          "임차권등기명령 신청서를 작성하고, 관련 서류를 첨부하여 임차주택의 소재지를 관할하는 지방법원·지방법원지원 또는 시·군 법원에 제출하세요 [5][6]"
        ],
        "caution": [
          "임차권등기가 완료되기 전에 이사하면 권리를 잃을 수 있으므로, 등기 완료를 확인하기 전에 이사하지 마세요 [3][4]"
        ],
        "tips": [
          "임차권등기를 마치면 대항력(집주인이 바뀌어도 세입자의 권리를 주장할 수 있는 힘)과 우선변제권(집이 경매될 때 순위가 뒤인 사람들보다 먼저 보증금을 받을 권리)을 유지할 수 있으며, 이사 후에도 보증금 반환 청구권을 보호받을 수 있습니다 [3][5][4]"
        ],
        "documents": [
          "임대차계약증서 [7]"
        ],
        "documents_if": [
          "임대인의 소유로 등기된 집인 경우: 등기사항증명서 [7]",
          "임대인의 소유로 등기되지 않은 주택 또는 건물인 경우: 즉시 임대인의 명의로 소유권보존등기를 할 수 있음을 증명할 서면 [7]",
          "대항력을 취득한 경우: 임차주택을 점유하기 시작한 날과 주민등록을 마친 날을 소명(사실이 그렇다고 볼 만한 자료를 내는 것)하는 서류 [7]",
          "우선변제권을 취득한 경우: 임차주택을 점유하기 시작한 날과 주민등록을 마친 날을 소명하는 서류 및 공정증서로 작성되거나 확정일자가 찍힌 임대차계약증서 [7]",
          "등기부상 용도가 주거시설이 아닌 경우: 임대차계약체결시부터 현재까지 주거용으로 사용하고 있음을 증명하는 서류 [7]"
        ],
        "key": "registration",
        "title": "임차권등기명령 신청하기",
        "when": "임대차가 끝난 후 보증금을 돌려받지 못한 경우, 임차권등기명령을 신청할 수 있습니다 [3][4]"
      }
    ]
  },
  "message": null,
  "choices": [],
  "hint": null,
  "sources": [
    {
      "number": 3,
      "id": "H3_3",
      "document": "주택임대차보호법",
      "section": "제3조의3(임차권등기명령)",
      "date": "2026-01-02",
      "date_type": "시행일",
      "url": "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=276291"
    },
    {
      "number": 4,
      "id": "F42_2",
      "document": "전세사기 피해자 지원",
      "section": "3.3.2. 보증금이 미반환 된 경우 · 42~43쪽 (2)",
      "date": "2026-11-15",
      "date_type": "작성 기준일",
      "url": "https://www.easylaw.go.kr/CSP/FileDownload.do?flType=pdf&onhunqnaYn=N&csmfldSeq=1972#page=42"
    }
  ],
  "fallback": [],
  "timing": {
    "classify": 0.0,
    "search": 0.2,
    "rerank": 2.75,
    "answer": 4.94,
    "ttft": 0.16,
    "total": 7.93,
    "tokens_per_second": 278.51
  }
}
```

## 5. `POST /chat` - 채팅으로 더 묻기
| 이름 | 꼭 필요한가 | 설명 |
|---|---|---|
| `question` | 예 | 질문. 1,000자까지 |
| `situation` | 아니오 | 사용자가 확인한 상황. 있으면 꼭 함께 보낸다 |
| `confirmed` | `situation`을 보낼 때는 예 | 사용자가 확인했으면 `true` |
| `session_id` | 이어 물을 때는 예 | 앞에서 받은 상담 번호. 빼면 새 상담이 된다 |
| `user_id` | 아니오 | 빼면 `demo_user` |

보내는 값:
<!-- 예시: /chat -->
```json
{
  "question": "먼저 이사 가도 되나요?",
  "situation": {
    "landlord_reachable": false,
    "still_living": true,
    "end_date": "2026-11-30",
    "deposit": 230000000
  },
  "confirmed": true
}
```

받는 값 (실제 응답):
```json
{
  "abstain": false,
  "case": [],
  "answer": {
    "todo": [
      "임차권등기명령을 신청하세요 [3]"
    ],
    "caution": [
      "보증금을 돌려받기 전에 이사를 가면 대항력과 우선변제권을 잃을 수 있습니다 [1]"
    ],
    "tips": [
      "임차권등기를 마치면 이사해도 대항력과 우선변제권을 유지할 수 있습니다 [2]"
    ],
    "summary": "조건에 따라 다릅니다. 보증금을 돌려받을 때까지 이사를 가지 않는 것이 좋으며, 이사를 가면 대항력(집주인이 바뀌어도 세입자의 권리를 주장할 수 있는 힘)과 우선변제권(집이 경매될 때 순위가 뒤인 사람들보다 먼저 보증금을 받을 권리)이 없어집니다. 다만, 임차권등기를 마치면 이사해도 권리를 유지할 수 있습니다 [1][2]"
  },
  "message": null,
  "choices": [],
  "hint": null,
  "sources": [
    {
      "number": 1,
      "id": "ENDH6",
      "document": "주택임대차 · 주택임대차계약의 종료",
      "section": "임차주택의 반환 및 임차보증금의 반환",
      "date": "2026-11-30",
      "date_type": "작성 기준일",
      "url": "https://www.easylaw.go.kr/CSP/csp1/lifeLawDetail/getLifeLawDetail.do?csmfldSeq=629&csmfldClsfSeq=3&itrfldNo=5&itritmNo=1&itrrlNo=1#div_lawContent"
    },
    {
      "number": 2,
      "id": "EASY11",
      "document": "주택임대차 · 임차권등기명령 신청",
      "section": "임차권등기명령제도의 개념",
      "date": "2026-11-30",
      "date_type": "작성 기준일",
      "url": "https://www.easylaw.go.kr/CSP/csp1/lifeLawDetail/getLifeLawDetail.do?csmfldSeq=629&csmfldClsfSeq=3&itrfldNo=5&itritmNo=2&itrrlNo=1#div_lawContent"
    },
    {
      "number": 3,
      "id": "ENDH7",
      "document": "주택임대차 · 주택임대차계약의 종료",
      "section": "임차권등기명령신청권의 취득",
      "date": "2026-11-30",
      "date_type": "작성 기준일",
      "url": "https://www.easylaw.go.kr/CSP/csp1/lifeLawDetail/getLifeLawDetail.do?csmfldSeq=629&csmfldClsfSeq=3&itrfldNo=5&itritmNo=1&itrrlNo=1#div_lawContent"
    }
  ],
  "session_id": "3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10",
  "understood_question": "먼저 이사 가도 되나요?",
  "situation_to_confirm": null,
  "fallback": [],
  "timing": {
    "classify": 0.26519233100043493,
    "search": 0.056893553999543656,
    "rerank": 1.9166487869988487,
    "answer": 4.290687697997782,
    "ttft": 0.14150538799731294,
    "total": 6.544202969998878,
    "tokens_per_second": 69.40728127365631
  }
}
```

## 6. 받는 값 설명
`/guide`와 `/chat`은 같은 모양을 돌려준다. 칸이 오는 순서는 정해져 있지 않으니 이름으로 찾는다. **`answer` 안에서 내용이 없는 칸은 아예 오지 않는다.** 화면에서는 칸이 있는지 먼저 확인하고, 없으면 제목도 보여주지 않는다.

### 바깥 칸 (항상 온다)
| 칸 | 뜻 |
|---|---|
| `session_id` | 상담 번호. **화면이 기억해 두었다가 다음 질문에 그대로 보낸다.** 답을 만드는 사이에 상담을 지웠으면 `null` |
| `understood_question` | 앞 대화를 보고 이해한 질문. "그럼 그건 어디에 내요?"를 어떻게 알아들었는지 보여줄 수 있다. `/guide`면 `null` |
| `situation_to_confirm` | 다시 확인받을 지난 상황(`message`, `situation`). 없으면 `null`. 10번을 본다 |
| `case` | 맨 위에 보여줄 값. 돌려받을 보증금, 만기 후 지난 날짜(만기 전이면 "만기까지 남은 날짜"). 없으면 `[]` |
| `answer` | 안내 내용. 근거를 못 찾았거나 되묻는 중이면 `null` |
| `abstain` | 근거를 찾지 못했으면 `true` |
| `message` | `answer`가 `null`일 때 보여줄 문구. 그 밖에는 `null` |
| `choices` | 되물을 때 보여줄 버튼 목록. 없으면 `[]` |
| `hint` | 상황 없이 물어서 못 찾았을 때 함께 보여줄 문구. 없으면 `null` |
| `sources` | 출처 목록. `[1]` 같은 번호가 `number`와 이어진다. `url`은 원문 링크다 |
| `fallback` | 퓨리오사에 연결되지 않아 서버 컴퓨터의 **비상용 작은 모델**로 대신한 부분. `"검색"`과 `"다시 고르기"` 가운데 해당하는 것이 온다. 평소에는 `[]`. 답의 모양은 같으므로 화면에서 따로 할 일은 없다. 원하면 "지금은 비상용으로 안내하고 있어 조금 느릴 수 있어요"처럼 보여준다. 저장하지 않으므로 지난 상담에는 없다 |
| `timing` | 걸린 시간(초). 화면에 보여주지 않아도 된다. 답을 만들지 않았으면 `ttft`와 `tokens_per_second`는 `null` |

### `answer` 안의 칸
| 칸 | 화면 제목 | 뜻 |
|---|---|---|
| `summary` | 한 줄 답 | 맨 위에 크게 보여준다 |
| `order_reasons` | 순서를 바꾼 이유 | 상황 때문에 순서가 바뀌었거나, 이미 한 일(예: 내용증명)을 뺐을 때만 온다 |
| `steps` | 단계별 안내 | 전체 절차를 안내할 때 온다. **받은 순서대로** 보여준다. 단계마다 `key`, `title`, `when`(언제)과 아래의 칸이 들어 있다 |
| `todo` | 할 일 | 직접 해야 할 행동 |
| `caution` | 주의 | 하지 않으면 권리를 잃는 것처럼 **꼭 조심할 것**. 눈에 띄게 보여준다 |
| `tips` | 알아 두세요 | 조심할 것은 아니지만 **도움이 되는 정보** |
| `documents` | 모두 내는 서류 | 누구나 내야 하는 서류 |
| `documents_if` | 해당하는 경우만 내는 서류 | `"어떤 경우: 서류 이름"` 모양. **모두에게 필요한 것처럼 보여주면 안 된다** |
| `reasons` | 금액이 달라지는 이유 | "얼마 받을 수 있어요?"라고 물었을 때만 온다 |

`자료 원문: "..."`으로 시작하는 문장은 법령이나 안내문을 그대로 옮긴 것이다. 조건을 잘못 풀어 쓰지 않으려고 그대로 보여준다.

"되나요?", "할 수 있나요?"처럼 물으면 `summary`가 "네, 됩니다.", "아니요, 안 됩니다.", "조건에 따라 다릅니다." 가운데 하나로 시작한다. "꼭 해야 하나요?"처럼 물으면 "네, 해야 합니다.", "아니요, 하지 않아도 됩니다.", "조건에 따라 다릅니다." 가운데 하나다. 이때는 서류를 물어도 되는지를 먼저 말하고 서류 칸이 뒤따른다.

`caution`과 `tips`는 단계 안에도, `answer` 바로 아래에도 올 수 있다. 바로 아래에 있는 것은 전체에 관한 내용이다.

### `choices` - 되묻기
"서류는 뭐가 필요해요?"처럼 어떤 절차인지 알 수 없으면 짐작하지 않고 되묻는다. `label`을 버튼으로 보여주고, 누르면 그 버튼의 `question`을 `/chat`에 그대로 다시 보낸다. `situation`도 함께 보낸다.
<!-- 예시: /chat -->
```json
{
  "question": "서류는 뭐가 필요해요?"
}
```
받는 값 (실제로는 `choices`가 6개다):
```json
{
  "session_id": "3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10",
  "understood_question": "서류는 뭐가 필요해요?",
  "situation_to_confirm": null,
  "abstain": false,
  "case": [],
  "answer": null,
  "message": "어떤 절차에 필요한 서류인지 알려 주세요",
  "choices": [
    {
      "label": "임차권등기명령",
      "question": "임차권등기명령을 신청할 때 어떤 서류가 필요해요?"
    },
    {
      "label": "지급명령",
      "question": "지급명령을 신청할 때 어떤 서류가 필요해요?"
    }
  ],
  "hint": null,
  "sources": [],
  "fallback": [],
  "timing": {
    "classify": 0.16,
    "search": 0.0,
    "rerank": 0.0,
    "answer": 0.0,
    "ttft": null,
    "total": 0.16,
    "tokens_per_second": null
  }
}
```

### 근거를 찾지 못했을 때
오류가 아니다. `message`를 보여주고, `hint`가 있으면 함께 보여준다.
<!-- 예시: /chat -->
```json
{
  "question": "내일 서울 날씨는 어때?"
}
```
받는 값:
```json
{
  "session_id": "3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10",
  "understood_question": "내일 서울 날씨는 어때?",
  "situation_to_confirm": null,
  "abstain": true,
  "case": [],
  "answer": null,
  "message": "근거를 찾지 못했습니다",
  "choices": [],
  "hint": null,
  "sources": [],
  "fallback": [],
  "timing": {
    "classify": 0.22,
    "search": 0.05,
    "rerank": 0.87,
    "answer": 0.0,
    "ttft": null,
    "total": 1.14,
    "tokens_per_second": null
  }
}
```

## 7. `POST /documents/read` - 사진 읽기
사진 **한 장**을 보내면 AI가 읽은 **확인 전 값**을 돌려준다. 계약서와 등기부는 따로 한 번씩 보낸다. 어떤 서류인지는 AI가 알아낸다.

- JPG나 PNG, 10MB까지. JSON이 아니라 파일로 보내고, 이름은 `photo`다. 아이폰 사진(HEIC)은 JPG로 바꿔서 보낸다.
- 사진과 읽은 값은 서버에 저장하지 않는다. 사진은 AI 모델 서버로 보내지므로 시험에는 가짜 서류만 쓴다.

```js
const form = new FormData();
form.append("photo", fileInput.files[0]);
const response = await fetch("/documents/read", { method: "POST", body: form });  // headers는 쓰지 않는다
```

받는 값 (잘린 계약서 `A3_contract_cropped.jpg`의 실제 응답):
```json
{
  "confirmed": false,
  "document": "계약서",
  "fields": [
    {
      "name": "end_date",
      "label": "만기일",
      "value": null,
      "status": "확인 필요",
      "reason": "글자가 사진 끝에 걸려 잘렸을 수 있어요. 서류를 보고 입력해 주세요."
    },
    {
      "name": "deposit",
      "label": "보증금",
      "value": 230000000,
      "status": "읽음",
      "reason": null
    },
    {
      "name": "landlord_name",
      "label": "집주인 이름",
      "value": "김가상",
      "status": "읽음",
      "reason": null
    }
  ],
  "special_terms": [
    {
      "text": "임대인은 만기일에 보증금 전액을 임차인에게 바로 돌려준다.",
      "about_deposit": true,
      "status": "읽음",
      "reason": null
    },
    {
      "text": "임대인은 계약 기간에 근저당을 새로 설정하지 않는다.",
      "about_deposit": true,
      "status": "읽음",
      "reason": null
    },
    {
      "text": "보일러와 수도가 고장 나면 임대인이 수리비를 낸다.",
      "about_deposit": false,
      "status": "읽음",
      "reason": null
    },
    {
      "text": "임차인은 반려동물을 키우지 않는다.",
      "about_deposit": false,
      "status": "읽음",
      "reason": null
    }
  ],
  "special_terms_status": "읽음",
  "current_rights": [],
  "erased_rights": [],
  "notices": [
    "AI가 읽은 값이라 틀릴 수 있어요. 서류와 비교해 확인하고 고쳐 주세요. 확인하기 전에는 안내에 쓰지 않아요.",
    "보증금 반환과 관련된 말이 있는 특약을 따로 표시했어요. 법적 효력이 있는지는 판단하지 않아요."
  ],
  "total_time": 15.44
}
```

| 칸 | 뜻 |
|---|---|
| `confirmed` | 항상 `false`. 아직 확인하지 않은 값이라는 뜻이다 |
| `document` | `계약서` 또는 `등기부` |
| `fields` | 입력칸 목록. `label`은 칸 이름, `value`는 읽은 값, `status`는 `읽음` 또는 `확인 필요` |
| `special_terms` | 특약사항 목록. `about_deposit`이 `true`면 보증금 반환과 관련된 말이 있는 특약이므로 따로 모아 보여준다. **법적 효력이 있다는 뜻이 아니다** |
| `special_terms_status` | 특약을 빠짐없이 읽었는지. `확인 필요`면 못 읽은 특약이 있을 수 있다. 등기부면 `null` |
| `current_rights` | 등기부에 **지금 있는** 권리. 종류, 금액, 권리자, 접수일 |
| `erased_rights` | 줄이 그어져 **지워진** 권리. 지금 있는 것처럼 보여주면 안 된다. `erased_date`는 지워진 날 |
| `notices` | 화면에 그대로 보여줄 안내 문구 |
| `total_time` | 걸린 시간(초) |

- **`확인 필요`면 `value`(특약은 `text`)가 `null`이다.** 잘 안 보이거나 잘린 값을 짐작하지 않기 때문이다. `reason`을 함께 보여주고 사용자가 직접 입력하게 한다.
- `읽음`이어도 틀릴 수 있다. 모든 값을 고칠 수 있는 입력칸으로 보여준다.

등기부의 `fields`, `current_rights`, `erased_rights` (줄이 그어진 `B3_registry_clean.jpg`의 실제 응답):
```json
{
  "fields": [
    {
      "name": "landlord_name",
      "label": "집주인 이름",
      "value": "최모의",
      "status": "읽음",
      "reason": null
    },
    {
      "name": "rights",
      "label": "권리관계",
      "value": "없음",
      "status": "읽음",
      "reason": null
    }
  ],
  "current_rights": [],
  "erased_rights": [
    {
      "kind": "근저당권",
      "amount_label": "채권최고액",
      "amount": 96000000,
      "holder": "모의은행(없는 은행)",
      "date": "2018-04-17",
      "status": "읽음",
      "reason": null,
      "erased_date": "2023-02-10"
    }
  ]
}
```

### 확인한 값을 `/guide`로 보내기
응답을 그대로 `/guide`에 보내면 오류가 난다. 사용자가 확인하고 고친 값으로 `situation`을 새로 만든다.

| `fields`의 `name` | `situation`에 넣는 이름 |
|---|---|
| `end_date` | `end_date` |
| `deposit` | `deposit` (숫자로) |
| `rights` | `rights` |
| `landlord_name` | **넣지 않는다.** 계약서와 등기부의 집주인이 같은지 사용자가 비교할 때만 보여준다 |

특약사항도 보여주기만 하고 `situation`에 넣지 않는다. 사진에 없는 네 가지(`landlord_reachable`, `still_living`, `planning_to_move`, `notified_2months_before`)는 확인 화면에서 물어본다.
<!-- 예시: /guide -->
```json
{
  "situation": {
    "end_date": "2026-11-14",
    "deposit": 230000000,
    "rights": "근저당권 채권최고액 120,000,000원",
    "still_living": true,
    "planning_to_move": true
  },
  "confirmed": true
}
```
받는 값은 4번과 같다. 이사할 예정이므로 첫 단계가 임차권등기명령이다. (만기 전이거나 만기 2개월 전에 알리지 않았으면 "계약이 끝났는지 확인하기"가 먼저 온다)

## 8. 오류일 때
오류는 모두 `detail` 하나만 온다. 쉬운 문구이므로 그대로 보여주면 된다. (404와 405만 영어로 온다)
```json
{
  "detail": "질문을 입력해 주세요."
}
```
| 번호 | 언제 | 문구 예 |
|---|---|---|
| 422 | 보낸 값이 잘못됨 | `질문을 입력해 주세요.` / `만기일은 2026-11-30처럼 실제로 있는 날짜로 적어 주세요.` / `보증금은 원 단위의 숫자로 적어 주세요. 예: 230000000` / `확인한 상황을 하나 이상 넣어 주세요. 예: 만기일, 보증금` / `값을 서류와 비교해 확인한 뒤 확인 버튼을 눌러 주세요. 확인한 값만 안내에 쓸 수 있습니다.` |
| 422 | 사진이 아니거나 너무 큼, 계약서나 등기부가 아님 | `계약서나 등기부의 JPG, PNG 사진을 올려 주세요. 읽을 수 없으면 만기일, 보증금, 권리관계를 직접 입력해 주세요.` |
| 503 | 답변 모델이나 사진 모델에 연결되지 않음. 임베딩과 Reranker가 끊기면 비상용 모델로 바꿔 답하므로 보통 오류가 나지 않는다 | `지금은 답변을 만들 수 없습니다. 잠시 후 다시 시도해 주세요.` / 사진이면 `지금은 사진을 읽을 수 없습니다. 만기일, 보증금, 권리관계를 직접 입력해 주세요.` |
| 409 | 끝난 상담에 질문함 | `끝난 상담에는 더 질문할 수 없습니다. 새 상담을 시작해 주세요. 새 상담에서 "지난번에 이어서"라고 물으면 이 상담을 이어 갑니다.` |
| 409 | 끝나지 않은 상담의 PDF를 받으려 함 | `아직 끝나지 않은 상담입니다. 상담을 끝내면 요약 PDF를 받을 수 있습니다.` |
| 500 | 서버 문제 | `서버에 문제가 생겼습니다. 잠시 후 다시 시도해 주세요.` |
| 404 | 상담이 없거나 다른 사용자의 상담임 | `상담을 찾을 수 없습니다. 상담 번호를 확인하거나 새 상담을 시작해 주세요.` |
| 404 | 주소가 틀림 | `Not Found` |

## 9. 용어 풀이에 대해
어려운 말은 처음 나올 때 괄호로 풀어서 보낸다. 화면에서 따로 할 일은 없다.

| 구분 | 용어 |
|---|---|
| 자료의 내용을 바탕으로 쓴 풀이 | 대항력, 우선변제권, 집행권원 |
| **자료에 없는 일반적인 풀이** | 소명, 확정판결, 소장, 송달, 보정, 각하, 취하, 양수인, 환가대금 |

일반적인 풀이 9개는 법령이나 공식 안내에서 가져온 것이 아니고, 법률 전문가의 확인도 받지 않았다. 문장 끝의 근거 번호는 풀이가 아니라 문장에 대한 것이다. 화면에 "용어 풀이는 이해를 돕기 위한 설명입니다"라고 적어 두면 좋다.

## 10. 대화 저장과 이어 가기

### 이어서 묻기
`/guide`나 `/chat`의 답에 있는 `session_id`를 다음 질문에 보낸다.
```json
{
  "question": "그럼 그건 어디에 내요?",
  "session_id": "3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10"
}
```
- "그건", "비용은?"처럼 빠진 말은 같은 상담의 최근 대화 3번을 보고 채운다. 채운 질문은 `understood_question`에 온다.
- 앞 대화는 질문을 이해하는 데만 쓴다. 근거는 질문마다 자료에서 새로 찾는다.
- 다른 상담의 대화는 쓰지 않는다. 새 상담에서 "지난번에 이어서"라고 물을 때만 바로 앞 상담을 본다.

### 상황 이어 쓰기
| 보내는 값 | 서버가 하는 일 |
|---|---|
| `situation`을 빼거나 모두 비움 | 이 상담에서 확인한 값을 그대로 쓴다 |
| 바뀐 값만 보냄 (예: `end_date`) | 그 값만 바꾼다. 나머지는 그대로다 |
| 어떤 값을 `null`로 보냄 | 그 값을 "모름"으로 바꾼다. 화면이 모르는 칸을 늘 `null`로 보내면 앞의 값이 지워지니 조심한다 |

값을 보낼 때는 지금처럼 `"confirmed": true`가 꼭 있어야 한다.

### 지난 상황을 다시 확인받기
새 상담을 시작하거나, 상황을 쓴 지 **1시간이 지난** 상담을 이어 가면 서버는 지난 상황을 쓰지 않는다. 그 대신 `situation_to_confirm`을 보낸다. 이때의 답은 상황 없이 만든 일반적인 답이다.
```json
{
  "situation_to_confirm": {
    "message": "지난 상담에서 확인한 상황입니다. 지금도 맞나요? 바뀐 것은 고치고 확인을 눌러 주세요. 확인하기 전에는 안내에 쓰지 않습니다.",
    "situation": {
      "end_date": "2026-11-30",
      "deposit": 230000000
    }
  }
}
```
`message`와 값을 입력칸에 보여주고, 사용자가 고치고 "확인"을 누르면 **모든 값**을 `situation`에 담아 `"confirmed": true`와 함께 보낸다. 자동으로 보내면 안 된다.

### 보기와 지우기
| 주소 | 하는 일 | 받는 값 |
|---|---|---|
| `GET /users/{user_id}/memory` | 새 상담 전에 보여줄 가장 최근 상담 | `session_id`, `updated_at`, `summary`(물어본 것과 한 줄 답, 최근 5개), `situation_to_confirm` |
| `GET /sessions?user_id=...` | 내 상담 목록. 최근 것부터 | `session_id`, `title`(첫 질문), `started_at`, `updated_at`, `ended_at`(끝나지 않았으면 `null`), `message_count`의 목록 |
| `GET /sessions/{session_id}?user_id=...` | 상담 하나의 대화 | `session_id`, `started_at`, `updated_at`, `ended_at`, `situation`, `needs_confirm`, `messages` |
| `DELETE /sessions/{session_id}?user_id=...` | 상담 하나 지우기 (PDF도 함께) | `{"deleted": 1}` |
| `DELETE /users/{user_id}` | 내 기록 모두 지우기 | `{"deleted": 지운 상담 수}` |

- `user_id`를 빼면 `demo_user`로 본다. 다른 사용자의 상담 번호를 넣으면 404가 온다.
- `messages`의 한 칸에는 `question`, `understood_question`, `created_at`, `reply`가 있다. `reply`는 `/chat`의 답과 모양이 같아서 같은 코드로 보여줄 수 있다. (`timing`과 `fallback`은 저장하지 않는다)
- `needs_confirm`이 `true`면 상황을 보여주고 다시 확인받는다.
- 지우면 되돌릴 수 없다. 지우기 전에 한 번 더 묻는다.
- **로그인은 이미 됐다고 가정한다.** 서버는 `user_id`가 진짜 본인 것인지 알 수 없다. 이름표를 아는 사람은 그 기록을 볼 수 있으므로 실제 서비스에는 로그인이 필요하다.
- 사진과 사진에서 읽은 확인 전 값은 저장하지 않는다. 사용자가 확인한 상황과 대화만 저장한다.

## 11. 상담 끝내기와 요약 PDF

### 끝내기: `POST /sessions/{session_id}/end?user_id=...`
보낼 본문은 없다. 상담을 끝내고 1~2쪽짜리 요약 PDF를 만든다. 1초쯤 걸린다.
```json
{
  "session_id": "3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10",
  "ended_at": "2026-12-27T21:42:39",
  "report_url": "/sessions/3f0c1b2a-5d7e-4c1a-9b7e-2a6f4d8c9e10/report?user_id=demo_user"
}
```
- **끝내면 되돌릴 수 없다.** 누르기 전에 "끝낸 상담에는 더 질문할 수 없어요"라고 한 번 더 묻는다.
- 이미 끝난 상담에 다시 보내도 괜찮다. 처음 만든 PDF의 주소가 그대로 온다.

### PDF 받기: `GET /sessions/{session_id}/report?user_id=...`
`report_url`을 그대로 쓰면 된다. JSON이 아니라 PDF 파일이 온다. 파일 이름은 `전세보증금_상담요약_날짜.pdf`다.
```js
// "상담 끝내기" 버튼
const end = await fetch(`/sessions/${sessionId}/end?user_id=${encodeURIComponent(userId)}`, { method: "POST" });
const result = await end.json();
if (!end.ok) alert(result.detail);
else window.location.href = result.report_url;   // PDF 내려받기
```
PDF에는 내 상황, 할 일 순서, 주의, 필요한 서류, 물어본 것과 답, 출처(원문 링크)가 들어간다. 상담에서 나온 내용만 옮기고 AI를 다시 부르지 않는다. 돌려받을 금액은 예상하지 않는다. 내용이 두 쪽을 넘으면 일부를 빼고, 뺐다고 적는다. 예시는 `results/예시_상담요약.pdf`에 있다.

### 끝난 상담
- 대화는 `GET /sessions/{session_id}`로 계속 볼 수 있다. `ended_at`이 `null`이 아니면 끝난 상담이다. 입력칸을 감추고 PDF 버튼을 보여주면 좋다.
- 질문을 보내면 409와 새 상담을 시작하라는 문구가 온다. `session_id`를 빼고 새로 물으면 새 상담이 된다.
- 상담을 지우면 PDF도 함께 지워진다.

## 12. 모든 주소
| 주소 | 하는 일 | 설명 |
|---|---|---|
| `POST /documents/read` | 사진 읽기 | 7번 |
| `POST /guide` | 먼저 안내하기 | 4번 |
| `POST /chat` | 더 묻기 | 5번 |
| `GET /users/{user_id}/memory` | 지난 상담 요약 | 10번 |
| `GET /sessions` | 상담 목록 | 10번 |
| `GET /sessions/{session_id}` | 상담 하나 보기 | 10번 |
| `POST /sessions/{session_id}/end` | 상담 끝내기 | 11번 |
| `GET /sessions/{session_id}/report` | PDF 받기 | 11번 |
| `DELETE /sessions/{session_id}` | 상담 하나 지우기 | 10번 |
| `DELETE /users/{user_id}` | 내 기록 모두 지우기 | 10번 |
| `GET /` | 화면 파일 | 2번 |
