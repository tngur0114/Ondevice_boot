"""이어지는 질문을 이해한다. 앞 대화를 보고 완전한 질문으로 바꾸고, 지난 상담을 요약한다."""

import re

from langchain_core.prompts import ChatPromptTemplate

import npu
import procedure
import terms

# ===== 1. 앞 대화 고르기 =====
# 앞 대화는 질문을 이해하는 데만 쓴다. 답변의 근거로는 쓰지 않는다. 근거는 이번에 찾은 자료에서만 가져온다.
# 너무 오래된 대화까지 보면 다른 이야기와 섞이기 쉬워서, 최근 3번만 본다.
TURNS = 3
LAST_TIME = re.compile(r"지난 ?번|저번|지난 상담|전에 (상담|물어)|이어서")  # 지난 상담을 가리키는 말


def refers_to_past(question):
    """지난 상담에 이어서 묻는 질문이면 True. 이 말이 없으면 다른 상담의 내용을 쓰지 않는다."""
    return bool(LAST_TIME.search(question))


def clean(line):
    """근거 번호와 용어 풀이를 뺀다."""
    line = re.sub(r" ?\[\d+\]", "", line)
    for meaning in terms.TERMS.values():
        line = line.replace(f"({meaning})", "")
    return line


def describe_answer(reply):
    """답변에서 다음 질문이 가리킬 만한 것만 짧게 모은다."""
    answer = reply["answer"]
    if answer is None:
        return reply["message"]
    lines = [answer.get("summary", "")] + answer.get("todo", [])[:3]
    papers = answer.get("documents", []) + answer.get("documents_if", [])
    return clean(" / ".join(lines + ([f"서류: {', '.join(papers[:5])}"] if papers else [])))


def describe_history(messages):
    """최근 대화를 글로 바꾼다."""
    turns = [f"세입자: {m['understood_question'] or '(먼저 안내받음)'}\n안내: {describe_answer(m['reply'])}" for m in messages[-TURNS:]]
    return "\n".join(turns[:-1] + ["(가장 최근 대화)", turns[-1]])


# ===== 2. 완전한 질문으로 바꾸기 =====
# "그건 어디에 내요?"만으로는 무엇을 찾을지 알 수 없다. 검색하기 전에 "그것"이 무엇인지 넣어 준다.
# 무엇에 관한 것인지 스스로 말한 질문은 바꾸지 않는다. 바꾸면 앞 대화에 끌려가 다른 질문이 되기 때문이다.
POINTS_BACK = re.compile(r"(^|\s)(그럼|그러면|그건|그거|그것|그게|그걸|그때|그곳|거기|이건|이거|이것|여기|그 |그다음|방금|아까)|번째|\d ?단계")
TOPIC = re.compile(rf"얼마[^?]*(받|돌려)|부터|보증금|전세금|이사|월세|집주인|계약|돈|날씨|{procedure.PROCEDURE_WORDS.pattern}")


# "집주인 허락도 받아야 하나요?"에는 집주인이 있지만, 무엇에 대한 허락인지는 없다. 앞 대화의 절차를 넣어야 한다.
CONSENT = re.compile(r"허락|동의|승낙")
CONSENT_TO = re.compile(rf"계약|이사|전입|빌려|전대|세를|나가|보증금|{procedure.PROCEDURE_WORDS.pattern}")


def misses_subject(question):
    """무엇에 대한 허락인지 말하지 않은 질문이면 True."""
    return bool(CONSENT.search(question)) and not CONSENT_TO.search(question)


def find_topic(messages):
    """최근 대화에서 마지막으로 다룬 절차(또는 계약 해지)의 이름을 돌려준다. 한 가지로 정할 수 없으면 None."""
    for message in reversed(messages[-TURNS:]):
        answer = message["reply"]["answer"] or {}
        for text in (message["understood_question"] or message["question"] or "", "" if answer.get("steps") else clean(answer.get("summary", ""))):
            names = [choice["label"] for choice in procedure.DOCUMENT_CHOICES if re.search(choice["words"], text)]
            if len(names) == 1:
                return names[0]
            if not names and re.search(r"계약[^.]{0,8}해지", text):
                return "계약 해지"
    return None


def is_complete(question):
    """앞 대화 없이도 알아들을 수 있는 질문이면 True."""
    if misses_subject(question):
        return False
    return bool(TOPIC.search(question)) and not POINTS_BACK.search(question) and not refers_to_past(question)


REWRITE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """[앞 대화]를 보고, 세입자의 [새 질문]을 앞 대화 없이도 알아들을 수 있는 질문 한 문장으로 바꾸세요. 바꾼 질문만 쓰고 답하지 마세요.
- "그건", "거기", "그럼 비용은?"처럼 빠진 말이 있을 때만, 앞 대화에 나온 이름으로 채우세요. "그건", "거기"는 (가장 최근 대화)에서 다룬 절차를 가리킵니다. 서류를 어디에 내는지 물으면 그 서류를 쓰는 절차의 이름을 넣으세요.
- "비용은?", "서류는 뭐예요?", "얼마나 걸려요?"처럼 무엇에 관한 것인지 빠졌으면 (가장 최근 대화)의 절차 이름을 넣으세요.
- 인사나 감사의 말, 앞 대화와 상관없는 말은 그대로 옮기세요.
- 새 질문만 읽어도 뜻을 알 수 있거나 앞 대화와 다른 이야기면 글자 그대로 옮기세요.
- 새 질문에 없는 사정, 조건, 답을 더하지 마세요. 묻는 것(장소, 비용, 기간 등)을 바꾸지 마세요.
- "지난번에 이어서 다음에 뭘 해야 해?"처럼 이어서 할 일을 물으면, 앞 대화에서 다룬 절차 다음에 무엇을 해야 하는지 묻는 질문으로 바꾸세요."""),
    ("human", "[앞 대화]\n{history}\n\n[새 질문]\n{question}"),
])


def rewrite(question, messages):
    """앞 대화가 있으면 완전한 질문으로 바꾼다. 앞에 없던 절차가 끼어들면 원래 질문을 쓴다."""
    if not messages or is_complete(question):
        return question
    topic = find_topic(messages) if misses_subject(question) else None
    if topic:  # 넣을 말이 절차 이름 하나로 정해져 있어서 코드로 채운다
        when = "계약을 해지할" if topic == "계약 해지" else f"{topic}을 {'할' if topic.endswith('신청') else '신청할'}"
        return f"{when} 때 {question}"
    history = describe_history(messages)
    reply = npu.make_llm().invoke(REWRITE_PROMPT.format_messages(history=history, question=question)).content.strip()
    new = reply.splitlines()[0].strip('"“” ') if reply else ""
    known = f"{history} {question}"
    made_up = any(word not in known for word in procedure.PROCEDURE_WORDS.findall(new))
    return question if not new or made_up or len(new) > 300 else new


# ===== 3. 지난 상담 요약하기 =====
# 모델에게 요약을 맡기면 하지 않은 말이 섞일 수 있다. 그래서 물어본 것과 한 줄 답을 코드로 그대로 모은다.
# 필요할 때마다 저장된 대화에서 만들기 때문에, 종료하지 않고 떠난 상담도 요약된다.
SUMMARY_TURNS = 5


def summarize(session):
    """상담에서 최근에 물어본 것과 한 줄 답을 모아 돌려준다."""
    return [{"question": m["question"] or "먼저 안내받기",
             "answer": clean((m["reply"]["answer"] or {}).get("summary") or m["reply"]["message"])}
            for m in session["messages"][-SUMMARY_TURNS:]]
