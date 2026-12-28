"""질문에 답한다. 질문이 들어올 때마다 실행하는 온라인 작업이다."""

import logging
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import requests
from langchain_core.prompts import ChatPromptTemplate
from openai import OpenAIError

import build_db
import local_models
import npu
import procedure
import roles
import terms

logger = logging.getLogger(__name__)

CANDIDATES = 20  # 검색으로 먼저 찾을 후보 수
TOP_K = 5        # 답변의 근거로 쓸 청크 수
STAGE_TOP_K = 3  # 전체 절차를 물을 때 검색어 하나마다 고를 청크 수

NOT_FOUND = "근거를 찾지 못했습니다"
ASK_SITUATION = "지금 상황을 알려 주시면 찾아볼게요"


# ===== 1. 질문에 상황 더하기 =====
# 같은 질문이라도 상황에 따라 필요한 절차가 다르다. 그래서 검색하기 전에 상황을 질문에 붙인다.
# 사용자가 넣지 않은 값(None)은 붙이지 않는다. "아니오"와 "모름"은 다르기 때문이다.
YES_NO_TEXT = {
    "notified_2months_before": (
        "만기 2개월 전까지 계약을 끝내겠다고 집주인에게 알렸다",
        "만기 2개월 전까지 계약을 끝내겠다고 집주인에게 알리지 않았다",
    ),
    "landlord_reachable": ("집주인과 연락이 된다", "집주인과 연락이 안 된다"),
    "still_living": ("아직 그 집에 살고 있다", "이미 그 집에서 이사했다"),
    "planning_to_move": ("곧 이사할 예정이다", "이사할 예정이 없다"),
}


def describe_end_date(end_date):
    """만기일이 오늘을 기준으로 지났는지 함께 적는다."""
    passed = date.fromisoformat(end_date) < date.today()
    return f"계약 만기일은 {end_date}이고 {'이미 지났다' if passed else '아직 지나지 않았다'}"


def describe_situation(situation):
    """상황을 문장으로 바꾼다. 비어 있는 값은 넣지 않는다."""
    situation = situation or {}
    sentences = []
    for name, (yes, no) in YES_NO_TEXT.items():
        if situation.get(name) is not None:
            sentences.append(yes if situation[name] else no)
    if situation.get("end_date"):
        sentences.append(describe_end_date(situation["end_date"]))
    if situation.get("deposit") is not None:
        sentences.append(f"보증금은 {situation['deposit']:,}원이다")
    if situation.get("rights"):
        sentences.append(f"등기부의 권리관계는 {situation['rights']}")
    return ". ".join(sentences)


# 생활 말과 법률 말이 너무 다르면 필요한 근거가 후보에 들지 못한다. 그런 말은 검색어에 법률 말을 덧붙인다.
LEGAL_WORDS = {
    r"(집주인|임대인|주인)[이은도]? ?(바뀌|바뀐|바뀔|바뀜|변경)|집[을이도]? ?(팔|넘[어겼기])": "임차주택의 양수인이 임대인의 지위를 승계",
    r"(전입|주민등록|주소)[^.]{0,8}(옮|이전|빼|바꾸|바꿔)": "임차권등기가 끝나기 전에 이사나 전출을 하면 대항력과 우선변제권을 상실",
    r"등기.*(허락|동의|승낙)|(허락|동의|승낙).*등기": "임차인은 임차주택의 소재지를 관할하는 법원에 임차권등기명령을 신청할 수 있다",
    r"(자동|저절로)[^.]{0,8}(갱신|연장)": "묵시적으로 갱신된 계약을 임차인이 해지",
}


# 만기 전에 서로 말이 없으면 계약이 저절로 이어진다. "아무 얘기를 안 했어요"에는 갱신이라는 말이 없어서 따로 알아본다.
SILENT = re.compile(r"(말|말씀|통지|통보|얘기|이야기|의사)[^.?]{0,8}(없|안 |않|못|깜빡|잊)|서로 연락[^.?]{0,8}(없|안|않|못)|아무 ?말|가만히|(자동|저절로|묵시)[^.?]{0,8}(갱신|연장|이어)")
ABOUT_TERM = re.compile(r"만기|계약|임대차|전세 ?기간|(달|개월) 전|갱신")
ENDING = re.compile(r"해지|끝내|끝낼|나가|나갈|이사|중간|보증금|돌려|채[우워]|2년|야 (하|되|돼)|밀[린렸려]|연체")  # 이어진 계약을 끝내는 일, 꼭 지켜야 하는지, 밀린 월세, 보증금을 물으면 해당하지 않는다
RENEWAL_WORDS = "묵시적 갱신의 경우 전 임대차와 동일한 조건으로 다시 임대차한 것으로 보고 존속기간은 2년으로 본다"


def asks_renewal(question):
    """만기 전에 서로 말이 없었거나 계약이 저절로 이어진 경우를 물으면 True."""
    return bool(SILENT.search(question) and ABOUT_TERM.search(question)) and not ENDING.search(question)


def add_legal_words(question):
    """질문에 생활 말이 있으면 같은 뜻의 법률 말을 뒤에 붙인다."""
    if asks_renewal(question):
        return f"{question} ({RENEWAL_WORDS})"
    words = [legal for plain, legal in LEGAL_WORDS.items() if re.search(plain, question)]
    return f"{question} ({', '.join(words)})" if words else question


def build_query(question, situation=None):
    """질문 뒤에 상황을 붙여 검색어를 만든다."""
    description = describe_situation(situation)
    return f"{question}\n상황: {description}" if description else question


# ===== 2. 질문의 종류 나누기 =====
# 전체 절차를 묻는 질문은 단계별로 찾아야 하고, 한 가지를 묻는 질문은 한 번만 찾으면 된다.
# 관계없는 질문은 상황을 붙이면 관련 있어 보이므로, 따로 골라 상황을 빼고 찾는다.
KIND_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """질문을 아래 네 종류 중 하나로 나누고, 종류의 이름만 한 단어로 답하세요.
먼저 질문이 [주제]에 드는지 보고, 들지 않으면 무관을 고르세요. 그다음 앞에 말한 사정이 아니라 **마지막에 무엇을 묻는지**를 보고 고르세요.

[주제] 보증금 반환, 임대차 계약의 기간·갱신·종료, 끝난 뒤의 월세, 세입자의 대항력과 우선변제권, 집주인이 바뀐 경우, 소송과 판결을 비롯한 법원 절차, 전세사기 피해 지원

- 전체: 보증금을 돌려받으려고 무엇을 해야 하는지, 어떤 순서로 하는지 묻는 경우. "보증금을 안 줘요"처럼 묻는 말 없이 못 받고 있다고만 말해도 전체
- 금액: 내가 보증금을 얼마나 돌려받을 수 있는지 묻는 경우. "얼마 받아요?"처럼 짧게 묻거나 앞에 어떤 경우인지 붙여도 금액 (보증금이 아닌 다른 돈은 아님)
- 하나: 사실이나 규정 한 가지를 묻는 경우. 계약이 끝났는지, 언제 끝나는지, 계약이나 권리가 어떤 상태인지, 해도 되는지, 누가 하는지, 어떤 효력이 있는지, 특정 절차의 방법, 서류, 비용, 기간을 묻는 것은 모두 하나. 보증금을 못 받은 사정을 함께 말했더라도 하나. 무엇에 관한 것인지 적지 않은 짧은 질문도 하나
- 무관: [주제] 중 어느 것과도 관계없는 경우. 집이나 임대차에 관한 질문이라도 [주제]가 아니면 무관"""),
    ("human", "{question}"),
])
KINDS = ["전체", "금액", "무관", "하나"]
MONEY_WORDS = re.compile(r"받|돌려|보증금|전세금")  # 돌려받을 돈을 묻는 질문에 있어야 하는 말


def classify(question):
    """질문의 종류를 돌려준다. 알 수 없으면 '하나'로 본다."""
    reply = npu.make_llm().invoke(KIND_PROMPT.format_messages(question=question)).content
    kind = next((kind for kind in KINDS if kind in reply), "하나")
    if procedure.asks_order(question) and (kind != "무관" or MONEY_WORDS.search(question)):
        return "전체"  # "뭐부터", "순서"를 물으면 앞에 어떤 말이 붙어도 전체 절차를 안내한다
    if kind == "금액" and not MONEY_WORDS.search(question):
        return "하나"  # 모델이 다른 돈(분담금 등)을 묻는 질문을 잘못 나눌 때가 있다
    return kind


# 이미 한 일을 알아야 그 일을 다시 시키지 않는다. 사용자가 직접 끝냈다고 말한 것만 찾는다.
DONE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """세입자의 말을 읽고, 세입자가 **이미 했다고 분명히 말한 일**을 [목록]에서 모두 골라 이름만 한 줄에 하나씩 쓰세요. 없으면 "없음"이라고만 쓰세요.
- "안 했다", "못 했다", "하려고 한다", "해야 하나요?", "하면"처럼 아직 하지 않은 일은 고르지 마세요.
- 집주인이 한 일은 고르지 마세요.
- 임차권등기는 신청만 했으면 "임차권등기 신청함", 등기가 끝났으면 "임차권등기 마침"입니다.
- 지급명령과 소송은 신청하거나 내기만 했으면 "신청함"과 "냄"이고, 확정됐거나 이겼으면 "지급명령 확정됨"과 "소송에서 이김"입니다.

[목록]
{names}"""),
    ("human", "{question}"),
])


def find_done(question):
    """질문에서 세입자가 이미 했다고 말한 일을 찾는다."""
    if not procedure.may_have_done(question):
        return []
    reply = npu.make_llm().invoke(DONE_PROMPT.format_messages(question=question, names="\n".join(procedure.DONE))).content
    names = []
    for name in procedure.DONE:
        statement = procedure.find_statement(name, question)  # 했다거나 안 했다고 분명히 말했으면 모델의 말보다 먼저 믿는다
        if statement or (statement is None and name in reply and procedure.is_done_by_tenant(name, question)):
            names.append(name)
    return procedure.keep_last(procedure.step_back(names, question))


# ===== 3. 후보 찾기 (Retrieve) =====
# 질문과 뜻이 비슷한 청크 20개를 벡터 DB에서 찾는다.
# 빠르지만 순서가 정교하지 않을 수 있어서, 넉넉히 찾은 뒤 다음 단계에서 다시 고른다.
db = build_db.open_db()


# 임베딩 서버에 연결되지 않으면 비상용 임베딩과 비상용 DB로 찾는다. 모델이 다르면 벡터를 비교할 수 없어서 DB도 함께 바꾼다.
def retrieve_from(query, k=CANDIDATES):
    """비슷한 청크를 (청크, 유사도) 목록으로, 비상용을 썼는지(True/False)와 함께 돌려준다."""
    results, local = local_models.call(
        "임베딩", lambda: db.similarity_search_with_score(query, k=k), lambda: local_models.search(query, k), OpenAIError)
    return [(doc, 1 - distance) for doc, distance in results], local


def retrieve(query, k=CANDIDATES):
    """비슷한 청크를 (청크, 유사도) 목록으로 돌려준다. 유사도는 클수록 비슷하다."""
    return retrieve_from(query, k)[0]


# ===== 4. 다시 고르기 (Rerank) =====
# Reranker는 질문과 청크를 함께 읽고 관련도 점수(0~1)를 매긴다. 점수가 높은 5개만 남긴다.
# Reranker 서버가 안 되면 비상용 Reranker를 쓰고, 그것도 안 되면 검색 순서의 상위 5개를 그대로 쓴다.
def rerank(query, candidates, k=TOP_K, scorer=npu):
    """후보를 관련도 순서로 다시 정렬해 (청크, 점수) k개를 돌려준다. scorer는 점수를 매길 곳(npu 또는 local_models)이다."""
    texts = [doc.page_content for doc, _ in candidates]
    return [(candidates[i][0], score) for i, score in scorer.rerank_scores(query, texts, k)]


# 전체 절차의 검색어는 procedure.py에 정해져 있고, 점수를 매길 때 상황을 뺀다. 그래서 같은 청크의 점수는 늘 같다.
# 가장 오래 걸리는 일이 Rerank라서, 정해진 검색어의 점수는 한 번만 매기고 서버가 켜져 있는 동안 기억한다.
# 사용자의 질문과 상황은 여기에 넣지 않는다.
# 비상용 Reranker는 점수의 크기가 달라서 따로 기억한다.
fixed_scores = {}  # (정해진 검색어, 청크 번호) → 점수
local_scores = local_models.read_fixed_scores()


def rerank_fixed(query, candidates, k, scorer=npu):
    """정해진 검색어로 점수를 매긴다. 기억한 점수가 있으면 쓰고, 없는 청크만 새로 매긴다."""
    fixed_scores = local_scores if scorer is local_models else globals()["fixed_scores"]
    new = [(doc, score) for doc, score in candidates if (query, doc.metadata["id"]) not in fixed_scores]
    if new:
        for doc, score in rerank(query, new, len(new), scorer):
            fixed_scores[query, doc.metadata["id"]] = score
    scored = [(doc, fixed_scores[query, doc.metadata["id"]]) for doc, _ in candidates]
    return sorted(scored, key=lambda pair: pair[1], reverse=True)[:k]


RERANK_ERRORS = (requests.RequestException, KeyError, IndexError, ValueError)


def select_chunks(query, candidates, k=TOP_K, fixed=False):
    """근거로 쓸 k개와, 무엇으로 골랐는지("퓨리오사", "비상용", "" = 벡터 검색 순서)를 돌려준다. fixed는 정해진 검색어인지를 뜻한다."""
    choose = rerank_fixed if fixed else rerank
    try:
        chunks, local = local_models.call(
            "Reranker", lambda: choose(query, candidates, k), lambda: choose(query, candidates, k, local_models), RERANK_ERRORS)
        return chunks, "비상용" if local else "퓨리오사"
    except RERANK_ERRORS as error:
        # 오류 내용에는 서버 주소가 들어갈 수 있어 종류만 남긴다.
        logger.warning("Rerank 실패, 벡터 검색 사용: %s", type(error).__name__)
        return candidates[:k], ""


# ===== 5. 관련도가 낮은지 보기 =====
# 가장 관련 있는 청크의 점수도 낮으면 자료에 답이 없다고 보고, 답변을 만들지 않는다.
# 상황을 붙이면 점수가 전체적으로 올라가서 기준을 따로 둔다. (results/관련도점수.csv를 보고 정함)
MIN_SCORE = 0.01
MIN_SCORE_WITH_SITUATION = 0.3
MIN_SCORE_STRICT = 0.3  # 관계없어 보이는 질문과, 단계별 검색에서 청크를 하나씩 고를 때 쓰는 기준


# 비상용 Reranker는 점수의 크기가 달라서 기준도 따로 쓴다.
LOCAL_MIN_SCORES = {
    MIN_SCORE: local_models.MIN_SCORE, MIN_SCORE_WITH_SITUATION: local_models.MIN_SCORE_WITH_SITUATION,
}


def is_high(score, reranked, min_score):
    """점수가 기준을 넘는지 본다. Reranker를 못 썼으면 점수가 없으므로 답변 모델이 판단하게 둔다."""
    return not reranked or score >= (LOCAL_MIN_SCORES[min_score] if reranked == "비상용" else min_score)


def is_related(selected, reranked, min_score):
    """1위 점수가 기준을 넘는지 본다."""
    return is_high(selected[0][1], reranked, min_score)


# ===== 6. 답변 만들기 (Generate) =====
# 고른 청크를 프롬프트에 넣고, 그 내용만 근거로 답하게 한다. 지어내는 것을 막기 위해서다.
# JSON으로 답하게 하면 같은 말을 끝없이 되풀이할 때가 있어서, 제목을 붙인 글로 답하게 한다.
RULES = """규칙
- [근거]에 있는 내용만 쉬운 한국어로 쓰세요. 알고 있는 내용이나 서류, [근거]에 없는 조건, 금지, 이유, 효력을 더하지 마세요.
- 모든 문장은 "~습니다"나 "~하세요"로 끝내세요.
- 모든 항목의 끝에 사용한 근거 번호를 [1] 또는 [1][2]처럼 붙이세요. 문장 중간에는 번호를 쓰지 마세요.
- 기간, 금액, 횟수는 [근거]에 적힌 것만 쓰세요. 기간은 언제부터 세는지도 [근거]와 똑같이 쓰세요. "통지를 받은 날부터"를 "통지한 날부터"로 바꾸지 마세요.
- [상황]에 없는 사정은 추측하지 말고 확인이 필요하다고 쓰세요. 지원 대상인지, 소송에서 이길지, 얼마를 받을지는 쓰지 마세요.
- "할 일"에는 세입자가 직접 해야 할 행동만 "~하세요"로 쓰세요. 설명이나 규정은 쓰지 마세요. 임대인, 법원, 등기관이 하는 일은 "할 일"이 아닙니다. 필요하면 "알아 두세요"에 "임대인은", "법원은"처럼 누가 하는지 밝혀 쓰세요. 세입자가 할 일이 없으면 "할 일" 칸을 빼세요.
- "주의"에는 권리를 잃거나 신청이 각하·취하된다고 [근거]에 적힌 것만 쓰세요. 그런 내용이 없으면 "주의" 칸을 빼세요. "하지 않으면 어려울 수 있다"처럼 [근거]에 없는 걱정을 만들지 마세요.
- "알아 두세요"에는 도움이 되는 정보를 쓰세요. [근거]에 조건이 있으면 조건도 함께 쓰세요.
- 서류 칸에는 [근거]의 본문에 준비하라고 적힌 서류 이름만 한 줄에 하나씩 쓰고, 이름마다 근거 번호를 붙이세요. 신청서에 적을 내용은 서류가 아닙니다. 서류를 설명하는 말은 줄이거나 바꾸지 말고 [근거]에 적힌 그대로 옮기세요.
- [근거]에서 "~인 경우", "~에 대하여는", "~한 임차인은", "~가 있는 경우"처럼 조건이 붙은 서류는 "해당하면 내는 서류"에 "~인 경우: 서류 이름" 모양으로 쓰세요. "임대인 소유로 등기된 집"도 조건입니다.
- 주택만 안내합니다. 상가건물이나 사업자등록에 관한 내용은 쓰지 마세요.
- 쓸 내용이 없는 제목은 통째로 빼세요.
- 모양에 있는 칸을 다 쓰면 바로 끝내세요."""

# 신청만 하고 이사하면 권리를 잃을 수 있다. 임차권등기나 이사가 나오는 답에는 이 규칙을 더한다.
# 이미 이사한 사람에게는 "이사하지 마세요"가 맞지 않으므로 상황에 따라 코드가 골라 넣는다.
REGISTRATION_RULE = """
- 임차권등기명령은 신청 → 법원의 결정 → 등기 완료로 진행됩니다. 임차권등기나 이사를 안내할 때, 등기가 끝나기 전에 이사하면 권리를 잃을 수 있고 등기가 끝난 뒤에는 이사해도 권리가 유지된다고 쓰세요. 신청만 하면 된다고 쓰지 말고, 등기 완료를 확인하기 전에 이사하지 말라는 주의를 꼭 쓰세요."""
MOVED_RULE = """
- 세입자는 이미 이사했습니다. 이사하지 말라는 말은 쓰지 마세요. 임차권등기명령은 신청 → 법원의 결정 → 등기 완료로 진행되고, 효력은 신청한 때가 아니라 등기가 끝난 때부터 생긴다고 쓰세요.
- 등기가 끝나기 전에 이사했다면 원래의 대항력은 이사한 때 사라지고, 등기가 끝난 때부터 새로운 대항력이 생깁니다. 원래 권리가 유지되거나 회복된다고 쓰지 마세요."""


# 이사 규칙은 이사나 임차권등기와 관계있을 때만 넣는다. 늘 넣으면 다른 질문에도 "이사하면 권리를 잃는다"는 말이 붙는다.
ABOUT_MOVE = re.compile(r"이사|전출|전입|짐을|비[우워]|나가|임차권|등기|대항력|우선변제")


def choose_move_rule(question, situation):
    """질문과 상황에 맞는 이사 규칙을 고른다. 관계없으면 넣지 않는다."""
    if not ABOUT_MOVE.search(question):
        return ""
    return MOVED_RULE if (situation or {}).get("still_living") is False else REGISTRATION_RULE


def make_prompt(task, shape, about_move=False):
    """할 일(task)과 답변 모양(shape)을 바꿔 프롬프트를 만든다. 이사와 관련 있으면 이사 규칙을 넣을 자리를 둔다."""
    move_rule = "{move_rule}" if about_move else ""
    return ChatPromptTemplate.from_messages([
        ("system", "당신은 임대차가 끝났지만 보증금을 돌려받지 못한 세입자에게 절차를 안내합니다.\n\n"
                   f"{task}\n\n{RULES}{move_rule}\n\n모양\n{shape}"),
        ("human", "[근거]\n{context}\n\n[상황]\n{situation}\n\n[질문]\n{question}"),
    ])


CHECK_FIRST = f'먼저 [근거]에 [질문]의 답이 있는지 판단하세요. 물어본 것(기간, 금액, 방법 등)이 [근거]에 직접 적혀 있지 않으면 답이 없는 것입니다. 답이 없으면 "{NOT_FOUND}"라고만 쓰고 끝내세요.\n'

# 답부터 쓰게 하면 기간의 시작이나 "다만 ~" 조건을 빠뜨리고, 근거와 반대로 말할 때도 있다.
# 그래서 답이 되는 문장을 먼저 그대로 옮기고, 그 문장만 보고 답하게 한다. 옮긴 문장은 화면에 보여주지 않는다.
QUOTE_FIRST = (
    '답이 있으면 먼저 "근거 문장"에 [질문]의 답이 되는 문장을 [근거]에서 1~3개 골라 글자 그대로 옮기세요. 문장이 길면 답에 필요한 부분만 옮기고, 문장 끝에 근거 번호를 꼭 붙이세요. '
    '그 답에 붙은 조건이나 예외("다만", "~한 경우에 한한다", "~할 수 없다")가 다른 근거에 있으면 그 문장도 옮기세요.\n'
    '그다음 옮긴 문장과 뜻이 같게 나머지 칸을 짧게 쓰세요. 한 줄 답을 비롯한 모든 항목의 끝에 [1]처럼 번호를 붙이세요. 누가 하는지, 언제부터인지, 어떤 조건인지를 바꾸거나 빠뜨리지 마세요.\n')

# 한 가지를 묻는 질문
def make_one_prompt(extra="", check=CHECK_FIRST):
    """한 가지를 묻는 질문의 프롬프트. extra에는 질문의 모양에 맞는 규칙을 더한다."""
    return make_prompt(
        check + "[질문]이 묻는 일을 [근거]가 다루지 않는데 비슷한 규정으로 짐작하지 마세요.\n" + QUOTE_FIRST +
        extra + "[상황]은 참고만 하고, 묻지 않은 절차를 늘어놓지 마세요. 서류 칸은 [질문]이 서류나 신청하는 방법을 물었을 때만 쓰세요.",
        """## 근거 문장
- ([근거]에서 그대로 옮긴 문장) [1]
## 한 줄 답
- (질문에 바로 답하는 한 문장. 답이 달라지는 조건이 있으면 함께) [1]
## 할 일
- ([근거]에 세입자가 한다고 적힌 행동 1~3개. 사실만 물었으면 이 칸을 빼기) [2]
## 주의
- (꼭 조심할 점 1~3개) [1]
## 알아 두세요
- (도움이 되는 정보 1~2개) [1]
## 모두 내는 서류
- (누구나 내야 하는 서류 이름) [2]
## 해당하면 내는 서류
- (어떤 경우: 서류 이름) [2]""", about_move=True)


# "되나요?"처럼 묻는 질문. 되는지 안 되는지를 먼저 고르게 하고, 첫마디는 코드가 붙인다.
def make_verdict_prompt(extra="", check=CHECK_FIRST):
    """되는지, 해야 하는지 묻는 질문의 프롬프트."""
    return make_prompt(
        check + "[질문]이 묻는 일을 [근거]가 다루지 않는데 비슷한 규정으로 짐작하지 마세요.\n" + QUOTE_FIRST +
        '"판정"에는 옮긴 문장만 보고 {guide} 중 하나만 쓰세요. [질문]에 적힌 사정이 [근거]의 조건에 맞는지 알 수 없으면 "조건에 따라 다르다"를 고르세요. '
        "판정은 [질문]이 물은 그 일, 그때만 보고 고르세요. 나중에 따로 할 일이 있으면 판정을 바꾸지 말고 한 줄 답에 덧붙이세요. "
        '[근거]가 "필요가 있다"나 "좋다"고만 하면 꼭 해야 하는 것은 아닙니다.\n'
        '"한 줄 답"에는 [질문]이 물은 것에 바로 답하고, [근거]에 있는 조건을 함께 쓰세요. ' +
        extra + "[상황]은 참고만 하고, 묻지 않은 절차를 늘어놓지 마세요. 서류 칸에는 [질문]의 일을 하는 데 내는 서류가 [근거]에 있을 때만 쓰세요.",
        """## 근거 문장
- ([근거]에서 그대로 옮긴 문장) [1]
## 판정
- ({guide} 중 하나)
## 한 줄 답
- (물은 것에 바로 답하는 한 문장. 조건도 함께) [1]
## 할 일
- ([근거]에 세입자가 한다고 적힌 행동 1~3개. 사실만 물었으면 이 칸을 빼기) [2]
## 주의
- (꼭 조심할 점 1~2개) [1]
## 알아 두세요
- (도움이 되는 정보 1~2개) [1]
## 모두 내는 서류
- (누구나 내야 하는 서류 이름) [2]
## 해당하면 내는 서류
- (어떤 경우: 서류 이름) [2]""", about_move=True)


ONE_PROMPT = make_one_prompt()
VERDICT_PROMPT = make_verdict_prompt()

# "~하면 어떻게 되나요?"는 결과를 물은 것이다. 결과를 첫 줄에 말하게 한다.
RESULT_PROMPT = make_one_prompt(
    '[질문]은 그렇게 하면 생기는 결과를 묻습니다. "한 줄 답"에는 [근거]에 적힌 결과(권리를 잃음, 신청이 각하·취하됨, 확정됨, 소송으로 넘어감 등)를 먼저 쓰고, '
    "그 때문에 다음 절차가 어떻게 되는지도 이어서 쓰세요. 결과가 여러 가지면 함께 쓰세요. ")

# "꼭 해야 하나요?"는 하지 않아도 되는 근거가 있는지 먼저 찾게 한다. 찾지 않으면 나중에 할 일과 섞어 답한다.
MUST_RULE = (
    '[질문]은 그 일을 꼭 해야 하는지 묻습니다. "근거 문장"에는 해야 한다는 문장뿐 아니라, 하지 않아도 된다는 문장(요건으로 하지 않는다, 불문한다, 언제든지 다르게 할 수 있다, 없이도 할 수 있다)도 찾아 옮기세요. '
    '[질문]의 일을 하지 않아도 된다는 문장이 있으면 "안 해도 된다"를 고르고, "한 줄 답"은 그 문장의 내용으로 시작하세요. 다른 때에 필요한 일은 그 뒤에 쓰세요. ')
MUST_PROMPT = make_verdict_prompt(MUST_RULE)

# "집주인 허락이 필요한가요?"의 답은 자료에 "필요 없다"고 직접 적혀 있지 않다. 누가 어떤 조건으로 신청하는지를 보고 답하게 한다.
CHECK_CONSENT = f'먼저 [근거]에 [질문]의 절차를 누가, 어떤 경우에 신청할 수 있는지 적혀 있는지 보세요. 적혀 있으면 그 문장이 답의 근거입니다. 전혀 없으면 "{NOT_FOUND}"라고만 쓰고 끝내세요.\n'
CONSENT_RULE = (
    '[질문]은 그 절차를 신청할 때 집주인의 허락이 필요한지 묻습니다. "근거 문장"에는 누가 신청할 수 있는지 적힌 문장을 옮기세요. [근거]의 신청 조건에 임대인의 허락이나 동의가 없으면, '
    '"한 줄 답"에 "OO는 임차인이 신청할 수 있고, 자료에 적힌 신청 조건에 집주인의 허락은 없습니다"처럼 쓰세요. 계약을 해지하는 방법은 쓰지 마세요. ')
CONSENT_PROMPT = make_one_prompt(CONSENT_RULE, CHECK_CONSENT)
CONSENT_MUST_PROMPT = make_verdict_prompt(CONSENT_RULE + '판정은 "안 해도 된다"를 고르세요. 신청 조건에 허락이 필요하다고 적혀 있을 때만 "해야 한다"를 고르세요. ', CHECK_CONSENT)

# 비용. 금액이 있는지는 코드가 확인하고, 모델은 비용에 관한 내용만 옮긴다.
COST_PROMPT = make_prompt(
    f'[질문]은 비용을 묻습니다. [근거]에서 [질문]에 적힌 절차의 비용에 관한 내용만 찾아 쓰세요: 얼마인지, 누가 부담하는지, 누구에게 청구할 수 있는지, 언제 더 내야 하는지. 금액은 [근거]에 적힌 것만 쓰세요. 그런 내용이 전혀 없으면 "{NOT_FOUND}"라고만 쓰세요.',
    """## 알아 두세요
- (비용에 관한 내용 1~3개) [1]""")

# 전체 절차의 단계 하나
STAGE_TASK = (
    f'[질문]에 적힌 절차 하나만 안내하세요. 다른 절차는 쓰지 마세요. [상황]에 맞는 내용을 고르세요. {{guide}}\n'
    f'[근거]에 이 절차를 신청하거나 이용할 수 있다는 내용이 있으면 그 내용만으로 안내하세요. 전혀 없을 때만 "{NOT_FOUND}"라고 쓰세요.')
STAGE_SHAPE = """## 언제
- (이 단계를 언제 하는지 한 문장) [1]
## 할 일
- (해야 할 행동 1~3개) [2]
## 주의
- (이 절차에서 꼭 조심할 점 1~2개) [1]
## 알아 두세요
- (이 절차에서 도움이 되는 정보 1~2개) [1]
## 모두 내는 서류
- (누구나 내야 하는 서류 이름) [2]
## 해당하면 내는 서류
- (어떤 경우: 서류 이름) [2]"""
STAGE_PROMPT = make_prompt(STAGE_TASK, STAGE_SHAPE)
REGISTRATION_PROMPT = make_prompt(STAGE_TASK, STAGE_SHAPE, about_move=True)

# 상황에 따라 주의할 점
CHECK_TASK = f'[근거]에서 [질문]과 관련된 내용을 찾아 [상황]에 있는 세입자가 주의할 점만 쓰세요. 관련된 내용이 전혀 없을 때만 "{NOT_FOUND}"라고 쓰세요.'
CHECK_SHAPE = """## 주의
- (주의할 점 1~2개를 각각 한 문장으로) [1]"""
CHECK_PROMPT = make_prompt(CHECK_TASK, CHECK_SHAPE)
MOVE_CHECK_PROMPT = make_prompt(CHECK_TASK, CHECK_SHAPE, about_move=True)

# 어떤 절차의 서류를 묻는 질문. 한 줄 답은 코드로 만들고, 모델은 서류를 나누는 일만 한다.
DOCUMENT_PROMPT = make_prompt(
    CHECK_FIRST + "답이 있으면 [질문]에 적힌 절차에서 내는 서류를 빠짐없이 쓰세요. 다른 절차의 서류와 상가건물에 관한 서류는 쓰지 마세요.",
    "## 할 일\n- (서류를 어디에 어떻게 내는지 1~2개) [1]\n" + """## 모두 내는 서류
- (누구나 내야 하는 서류 이름) [2]
## 해당하면 내는 서류
- (어떤 경우: 서류 이름) [2]""")

# 돌려받을 금액이 달라지는 이유
MONEY_PROMPT = make_prompt(
    CHECK_FIRST + "답이 있으면 이유만 쓰세요. [근거]의 문장을 하나씩 골라 뜻을 바꾸지 말고 짧게 옮기세요. 서로 다른 문장의 조건을 섞지 마세요. 소액임차인의 조건은 [근거]에 없으므로 쓰지 마세요. 받을 금액이나 비율을 예측하지 마세요.",
    """## 이유
- (달라지는 이유 1~3개를 각각 한 문장으로) [1]""")


def format_chunks(chunks):
    """청크들을 번호와 출처가 붙은 하나의 글로 합친다."""
    return "\n\n".join(
        f"[{i}] ({doc.metadata['source']}, {doc.metadata['section']})\n{doc.page_content}"
        for i, (doc, _) in enumerate(chunks, start=1)
    )


def generate(question, situation, chunks, llm=None, prompt=ONE_PROMPT, guide=""):
    """청크를 근거로 답을 만들고, (답변 글, 속도)를 돌려준다."""
    known = describe_situation(situation)
    done = ", ".join((situation or {}).get("done", []))
    known += f"\n이미 한 일: {done} (다시 하라고 쓰지 마세요)" if done else ""
    messages = prompt.format_messages(
        context=format_chunks(chunks),
        question=question,
        situation=known.strip() or "알려 주지 않음",
        move_rule=choose_move_rule(question, situation),
        guide=guide,
    )
    llm = llm or npu.make_llm()
    try:
        speed = npu.generate_with_timing(llm, messages)
    except ValueError:  # 답이 끝없이 길어지는 일은 가끔만 생겨서 한 번 더 해 본다
        speed = npu.generate_with_timing(llm, messages)
    return speed["answer"], speed


# ===== 7. 출처 정리하기 =====
# 모두 보여주면 어떤 것이 진짜 근거인지 알 수 없다. 그래서 답변에 쓰인 청크만 출처로 남긴다.
# 근거 번호가 없는 항목, 근거 본문에 없는 서류와 숫자는 지어낸 내용일 수 있어서 뺀다.
CITATION = re.compile(r"[\[【]+\s*(\d(?:\s*,\s*\d)*)\s*(?:†[^\]】]*)?[\]】]+")  # [1], [1, 2], 【1】
TITLES = {
    "한 줄 답": "summary", "언제": "when", "이유": "reasons",
    "할 일": "todo", "주의": "caution", "알아 두세요": "tips",
    "모두 내는 서류": "documents", "해당하면 내는 서류": "documents_if", "서류": "documents",
}
NO_ANSWER = re.compile(r"\[근거\]|정확한 .*(다릅니다|다를 수|달라)|(내용|정보|기간)[이은는]? 없|(기간|금액|비용|날짜)[은는이을를]? 알 수 없")  # 답이 없다는 뜻의 말
# 임차권등기를 신청만 하면 이사해도 된다고 읽힐 수 있는 위험한 말. 등기가 끝나야 권리가 유지된다.
UNSAFE = re.compile(r"신청(하기)? ?전에[^.]*이사하지|신청(만 )?하면[^.]*(유지|이사해도|이사할 수)|신청(한)? 후[^.]*(이사해도 됩|이사할 수 있|이사하세요)")
# 등기 전에 이사해도 원래 권리가 남는다는 틀린 말. 자료(대법원 판결)는 그때 사라지고 새로운 대항력이 생긴다고 한다.
WRONG = re.compile(r"전에?[^.]{0,10}이사(?![를는]? ?(?:가지|하지))[^.]*(경우에도|해도|했어도|하더라도|했더라도)[^.]*(유지|회복)(?!되지)|이전에는 대항력이 없")
BUSINESS = re.compile(r"상가|사업자등록|영업용")  # 주택이 아닌 상가의 서류
KEEPS = re.compile(r"(대항력|우선변제권|권리)[^.]*(유지|보호)(?!되지)")  # 이미 이사한 사람에게는 맞지 않는 말
SAFE = re.compile(r"등기[^.]*(완료|마[친치]|끝)")
ONE_LINE = ["summary", "when"]  # 목록이 아니라 한 문장으로 보여줄 칸
DOCUMENT_ENDINGS = ("서", "서류", "서면", "증", "본", "문", "장", "표", "도면", "인지", "판결", "지급명령")  # 서류 이름의 끝
COMMON_ENDINGS = ("서류", "서면", "신청서")  # 아무 말에나 붙일 수 있어서, 앞말과 이어진 채로 자료에 있어야 한다
ACTION = re.compile(r"세요$")  # 할 일은 "~하세요"로 끝나는 행동이어야 한다
WORRY = re.compile(r"불리|어려[울워]|어렵|위험|손해|불이익|늦어|지연|기각|(?<!기)각하|취하")  # 자료에 없는데 겁을 주는 말
LOSS = re.compile(r"잃|상실|소멸|사라[지집진]|없어[지집진]")  # 권리를 잃는다는 말
CANNOT = re.compile(r"수 없")  # 할 수 없다는 말
NEGATIVE = re.compile(r"없|않|아니|못")  # 자료에서 할 수 없다고 적을 때 쓰는 말
OTHERS = re.compile(r"(임대인|채무자|법원|법원사무관등|판사|등기관|장관)([은는이가]) ")  # 세입자가 아닌 사람이 하는 일
OTHERS_FIRST = re.compile(r"(집주인|임대인|법원|판사|등기관)([은이]) ")  # 다른 사람을 주어로 쓴 할 일
TENANT = re.compile(r"(임차인|채권자|신청인|당사자)[은는이가도]")  # 세입자가 하는 일
ORDERED = re.compile(r"(임차인|채권자|신청인)에게.*(하도록|명하)")  # 법원이 세입자에게 하라고 시키는 일
CLAUSE_END = re.compile(r"(때|경우|후|뒤|[가-힣]면)(부터|에는|에|,| )")  # "~한 때에는"처럼 앞부분이 끝나는 곳
METHOD = re.compile(r"(서면|등기우편|전화|문자|이메일|인터넷|온라인)(으로|로) ")  # 자료에 없으면 지우는 방법
IF = re.compile(r"경우|[가-힣]면|때|만 |까지|전에|이후")  # 조건이 들어 있는 문장
ONLY = re.compile(r"(경우|때|뒤|후)에만|해야만|만 가능")  # "~할 때만"이라는 강한 조건
# 뜻을 거꾸로 옮기기 쉬운 조건. 이런 문장은 풀어 쓰지 않고 그대로 보여준다.
TRICKY = re.compile(r"(아니하고|않고)는[^.]*없|외의 (방법|경우)|에 한한다|에 한하여|경우에만|(?<!그럼에도 )불구하고")
ORIGINAL = "자료 원문: "
DOCUMENT_BOXES = ["documents", "documents_if"]
CONDITION = re.compile(r"경우|임차인은|해당|[가-힣]면[:,( ]")  # 조건이 붙은 서류
FRAGMENT = re.compile(r"준하는|^그 ?밖에|기재한|기재된|적은 ")  # 조각난 말이나, 신청서에 적을 내용
REGISTERED_HOUSE = re.compile(r"소유로 등기된 (주택|건물)[^.ㆍ]*등기사항증명서")  # 이 서류에 조건이 있다는 자료의 문장
PROOFS = ["확정판결", "확정된 지급명령", "조정조서"]  # 이 이름을 쓰면 그 이름이 있는 자료를 근거로 달아야 한다
WHERE = re.compile(r"관할하는 법원|법원에 가서|제출해야")  # '언제'가 아니라 장소를 말하는 글
NO_CONDITION = re.compile(r"우선.{0,6}변제")  # 이 말에는 아래 조건이 함께 있어야 한다
PRIORITY_CONDITION = re.compile(r"확정일자|대항요건|우선변제권|양수인|인도")
GOOD_NEWS = re.compile(r"(수 있습니다|가능합니다|됩니다)$")  # 정보로 볼 수 있는 끝말
RISK = re.compile(r"잃|없|못|각하|취하|어려|마세요|전에|상실|소멸|틀리|잘못")  # 조심해야 한다는 말
MAX_ITEMS = 3  # 서류를 뺀 나머지 칸에 넣을 항목 수


def make_source(number, doc):
    """청크의 출처 정보를 화면에 보여줄 모양으로 바꾼다."""
    m = doc.metadata
    return {
        "number": number, "id": m["id"], "document": m["source"], "section": m["section"],
        "date": m["date"], "date_type": m["date_type"], "url": m["url"],
    }


def split_sections(text):
    """답변 글을 제목별 항목 목록으로 나눈다."""
    items = {title: [] for title in TITLES}
    title = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[근거]") or line.startswith("규칙"):
            break  # 답을 다 쓴 뒤 지시문을 따라 쓴 부분은 버린다
        if line.startswith("#"):
            title = line.strip("#: ")
        elif title in items and line:
            only_number = not CITATION.sub("", line).strip(" .,-")
            if only_number and items[title] and TITLES[title] not in DOCUMENT_BOXES:
                items[title][-1] += f" {line}"  # 근거 번호를 다음 줄에 따로 쓴 것은 앞 문장에 붙인다
            else:
                items[title].append(line.lstrip("-* "))
    return items


def split_citations(item, chunk_count):
    """항목을 (본문, 근거 번호 목록)으로 나눈다. 없는 번호는 버린다."""
    numbers = [int(n) for found in CITATION.findall(item) for n in found.split(",")]
    body = CITATION.sub("", item).rstrip(" .,")
    return body, [n for n in dict.fromkeys(numbers) if 1 <= n <= chunk_count]


def cut_words(text):
    """글을 두 글자씩 자른다. 조사가 달라도 같은 말인지 비교하기 위해서다."""
    return {word[i:i + 2] for word in re.findall(r"[가-힣]+", text) for i in range(len(word) - 1)}


def split_sentences(text):
    """자료 본문을 문장으로 나눈다."""
    return [s for s in re.split(r"(?<=[다요음함]\.)\s|(?<=\))\.\s| - |[ㆍ√①-⑳]", text) if s and s.strip()]


def overlap(body, sentence):
    """문장의 낱말이 근거 문장 하나에 얼마나 있는지(0~1) 돌려준다."""
    pieces = cut_words(body)
    return len(pieces & cut_words(sentence)) / len(pieces) if pieces else 0.0


def use_legal_names(text):
    """쉬운 말로 바꿔 쓴 답을 자료와 비교하려고, 같은 뜻의 낱말을 하나로 맞춘다."""
    return text.replace("세입자", "임차인").replace("집주인", "임대인").replace("돌려받", "반환받")


def support(body, docs):
    """문장의 낱말이 자료 본문에 얼마나 있는지(0~1) 돌려준다."""
    pieces = cut_words(use_legal_names(body))
    source = cut_words(use_legal_names(" ".join(doc.page_content for doc in docs)))
    return len(pieces & source) / len(pieces) if pieces else 0.0


def fix_citation(body, cited, docs):
    """인용한 자료에 없는 말이 많으면, 그 말이 있는 자료로 근거를 바로잡는다."""
    fixed = list(cited)
    while support(body, fixed) < 0.75 and len(fixed) < 4:
        best = max(docs, key=lambda doc: support(body, fixed + [doc]))
        if support(body, fixed + [best]) - support(body, fixed) < 0.15:
            break
        fixed.append(best)
    if len(fixed) == len(cited):
        return cited
    for doc in list(fixed):  # 없어도 되는 근거는 뺀다
        rest = [d for d in fixed if d is not doc]
        if rest and support(body, fixed) - support(body, rest) < 0.05:
            fixed = rest
    return fixed


def cite_proofs(body, cited, docs):
    """확정판결 같은 이름마다, 그 이름이 실제로 적힌 자료를 근거로 단다."""
    names = [name for name in PROOFS if name in body]
    if not names:
        return cited
    for name in names:
        if not any(name in doc.page_content for doc in cited):
            cited = cited + [doc for doc in docs if name in doc.page_content][:1]
    return [doc for doc in cited if any(name in doc.page_content for name in names)] or cited


def tidy_document(name, docs):
    """서류의 조건을 '~인 경우: 서류 이름' 모양으로 맞춘다."""
    name = re.sub(r"^조건: *", "", name)
    name = re.sub(r"에 대하여는 *", "인 경우: ", name)
    name = re.sub(r"경우(에는|,) ", "경우: ", name, count=1)
    case, _, paper = name.partition(": ")
    name = paper if case == paper else name  # "합의서: 합의서"처럼 같은 말이 두 번 나온 것
    if name == "등기사항증명서" and any(REGISTERED_HOUSE.search(doc.page_content) for doc in docs):
        return "임대인의 소유로 등기된 집인 경우: 등기사항증명서"
    if any(re.search(rf"{re.escape(name)}[가이] 있는 (경우|때)", doc.page_content) for doc in docs):
        return f"{name}가 있는 경우: {name}"
    return name


def is_weak(name, body, docs):
    """근거가 약하거나 조건이 빠진 주의와 정보면 True. 등기 완료 전에 이사하지 말라는 주의는 남긴다."""
    if name not in ("caution", "tips"):
        return False
    if NO_CONDITION.search(body) and not PRIORITY_CONDITION.search(body):
        return True
    if "각하" in body and re.search(r"송달|주소", body) and "보정" not in body:
        return True  # 바로 각하되는 것이 아니라, 주소를 고칠 기회를 준 뒤에 각하된다
    return support(body, docs) < 0.65 and not (SAFE.search(body) and "이사" in body)


def share_last_citation(items):
    """서류 목록 끝에 번호만 따로 있으면, 번호가 없는 서류들에 붙인다. 진짜 있는 서류인지는 뒤에서 검사한다."""
    if not items or CITATION.sub("", items[-1]).strip(" .,"):
        return items
    return [item if CITATION.search(item) else f"{item} {items[-1]}" for item in items[:-1]]


def is_in_sources(name, docs):
    """서류 이름이 근거 본문에 나오는지 본다. 마지막 낱말(신청서, 등본 등)이 그대로 있고, 두 글자씩 잘라 80% 이상 있어야 한다."""
    name = re.sub(r"\(.*?\)", "", name).split(":")[-1]  # "~인 경우: 서류 이름"에서 이름만 본다
    words = re.findall(r"[가-힣]+", name)
    pieces = [w[i:i + 2] for w in words for i in range(len(w) - 1)]
    text = " ".join(doc.page_content for doc in docs)
    last_word = next((w for w in reversed(words) if len(w) > 1), "")
    if not last_word.endswith(DOCUMENT_ENDINGS) or last_word not in text:
        return False
    if last_word.endswith(COMMON_ENDINGS) and "".join(words[-2:]) not in re.sub(r"\s", "", text):
        return False
    return sum(p in text for p in pieces) / len(pieces) >= 0.8


NUMBER = re.compile(r"\d[\d,.]*(?:\s*[~∼-]\s*\d+)?\s*(?:[천백십]*[만억]\s*)*(?:원|%|퍼센트|일|주|개월|달|년|회|번|통|배)")


MONTHS = {"한": 1, "두": 2, "석": 3, "세": 3, "넉": 4, "네": 4, "다섯": 5, "여섯": 6}


def write_months(text):
    """"석 달"처럼 쓴 기간 뒤에 "3개월"을 붙인다. 같은 기간을 다른 숫자로 잘못 보지 않게 하기 위해서다."""
    return re.sub(rf"({'|'.join(MONTHS)}) ?달", lambda m: f"{m.group()}({MONTHS[m.group(1)]}개월)", text)


def has_made_up_number(body, docs, given):
    """금액, 기간, 횟수가 근거 본문에도 사용자가 알려 준 내용(given)에도 없으면 True."""
    text = re.sub(r"\s", "", write_months(given) + " ".join(doc.page_content for doc in docs))
    return any(re.sub(r"\s", "", number) not in text for number in NUMBER.findall(body))


def choose_box(name, body):
    """항목이 들어갈 칸을 고른다. 모델이 칸을 잘못 골랐을 때 바로잡는다."""
    if name == "documents" and CONDITION.search(body):
        return "documents_if"
    if name == "caution" and GOOD_NEWS.search(body) and not RISK.search(body):
        return "tips"
    if name == "tips" and re.search(r"마세요|잃|각하|취하", body):
        return "caution"
    return name


def is_repeated(body, lines):
    """이미 있는 문장과 거의 같은 말이면 True. 두 글자씩 잘라 60% 이상 겹치는지 본다."""
    pieces = cut_words(body)
    return any(len(pieces & cut_words(line)) >= 0.6 * min(len(pieces), len(cut_words(line))) for line in lines)


def is_unsafe(body, given=""):
    """신청만 하면 된다고 읽히거나, 등기 전에 이사해도 권리가 남는다고 말하면 True."""
    if WRONG.search(body):
        return True
    if YES_NO_TEXT["still_living"][1] in given and KEEPS.search(body) and "새로운" not in body:
        return True
    return bool(UNSAFE.search(body)) and not SAFE.search(body)


def has_made_up_effect(body, docs):
    """근거 본문에 없는데 '법적 효력'이 있다고 말하면 True."""
    return "법적 효력" in body and not any("법적 효력" in doc.page_content for doc in docs)


def has_made_up_worry(body, docs):
    """근거 본문에 없는데 불리하다거나 어렵다고 겁을 주면 True."""
    for word in WORRY.findall(body):
        same = [s for doc in docs for s in split_sentences(doc.page_content) if word[:2] in s]
        if not any(overlap(body, sentence) >= 0.4 for sentence in same):
            return True  # 그 말이 아예 없거나, 다른 일을 말하는 문장에만 있다
    return False


def has_made_up_loss(body, docs):
    """권리를 잃거나 무엇을 할 수 없다고 하는데, 같은 내용으로 그렇게 적은 근거 문장이 없으면 True."""
    if SAFE.search(body):
        return False
    sentences = [s for doc in docs for s in split_sentences(doc.page_content)]
    for said, written in ((LOSS, LOSS), (CANNOT, NEGATIVE)):
        if said.search(body) and not any(written.search(s) and match(body, s) >= 0.5 for s in sentences):
            return True
    return False


def match(body, sentence):
    """같은 뜻의 낱말을 맞춘 뒤, 문장의 낱말이 근거 문장 하나에 얼마나 있는지(0~1) 돌려준다."""
    return overlap(use_legal_names(body), use_legal_names(sentence))


def find_best(body, docs):
    """가장 비슷한 근거 문장을 돌려준다."""
    return max((s.strip() for doc in docs for s in split_sentences(doc.page_content)), key=lambda s: match(body, s), default="")


def get_action(body):
    """할 일의 끝에서 무엇을 하는지 나타내는 말을 꺼낸다. "이의신청을 하세요" → 이의신청"""
    words = re.sub(r"(하|으)?세요$", "", body).split()
    word = words[-1] if words and len(words[-1]) > 1 else words[-2] if len(words) > 1 else ""
    return re.sub(r"[을를]$", "", word)


def is_tenants_job(action, sentence):
    """근거 문장에서 세입자를 주어로 한 부분에 그 일이 나오면 True."""
    return any(action in OTHERS.split(sentence[found.end():])[0] for found in TENANT.finditer(sentence))


def is_others_job(body, docs):
    """할 일이 근거 문장에서 임대인이나 법원이 하는 일이면 True. "임대인이 통지를 받은 날부터"처럼 때를 말하는 부분은 빼고 본다."""
    first = OTHERS_FIRST.match(body)
    if first and (first.group(2) == "은" or not CLAUSE_END.search(body)):
        return True
    best, action = find_best(body, docs), get_action(body)
    sentences = [s for doc in docs for s in split_sentences(doc.page_content)]
    if ORDERED.search(best) or any(is_tenants_job(action, s) and match(body, s) >= 0.45 for s in sentences):
        return False  # 세입자가 한다고 적힌 문장이 있다
    for found in OTHERS.finditer(best):
        rest = best[found.end():]
        end = CLAUSE_END.search(rest) if found.group(2) in "이가" else None
        if action and action in (rest[:end.end()] if end else rest) and not TENANT.search(rest):
            return True
        if found.group(2) in "은는" and not TENANT.search(best):
            return True
    return False


# 자료 원문은 글자를 고치지 않고, 문장의 처음부터 끝까지 잘라 온다.
# 괄호 안의 "이하 같다."처럼 문장 중간에 있는 마침표에서 자르지 않도록 괄호의 짝을 센다.
SENTENCE_END = re.compile(r"[다요음함]\.|\)\.|[다요]\)(?=\s|$)")
BULLET = re.compile(r"\s[-ㆍ]\s|[√※○□]")  # 항목이 새로 시작하는 표시
LEADING = re.compile(r"(?:\s|[-ㆍ√※○□]|[①-⑳]|\d{1,2}\. |<[^>]*>|\[[^\]]*\])+")  # 문장 앞에 붙은 번호와 고친 날
BROKEN = re.compile(r"\s\d\. .*\s\d\. ")  # 번호 붙은 목록이 한 덩어리로 이어진 것
MAX_ORIGINAL = 500


def find_whole_sentences(text):
    """자료 본문에서 온전한 문장의 (시작, 끝) 자리를 모두 찾는다. "다."로 끝나지 않는 조각은 넣지 않는다."""
    start = text.find("\n") + 1  # 첫 줄은 제목이다
    spans, depth = [], 0
    for i in range(start, len(text)):
        depth += (text[i] in "([") - (text[i] in ")]")
        end = SENTENCE_END.match(text, i - 1) if depth <= 0 and i > start else None
        if end and (end.end() == len(text) or text[end.end()] in " \n<[①②③④⑤⑥⑦⑧⑨⑩"):
            lead = LEADING.match(text, start)
            first = lead.end() if lead else start
            if first < end.end():
                spans.append((first, end.end()))
            start = end.end()
        elif depth <= 0 and BULLET.match(text, i):
            start = i
    return [(a, b) for a, b in spans if is_whole(text[a:b])]


def is_whole(sentence):
    """괄호의 짝이 맞고, 괄호를 빼도 "~다", "~요"로 끝나는 온전한 문장이면 True. 서류 이름만 적힌 항목은 False."""
    bare = re.sub(r"\([^()]*\)", "", re.sub(r"\([^()]*\)", "", sentence)).rstrip(". ")
    return bare.endswith(("다", "요")) and not BROKEN.search(sentence) and sentence.count("(") == sentence.count(")")


def quote_source(piece, docs):
    """근거 조각이 들어 있는 문장을 자료에서 그대로 옮긴다. "다만"으로 시작하면 무엇의 조건인지 알 수 있게 앞 문장도 붙인다."""
    piece = piece.split("\n")[-1].strip()
    for doc in docs:
        text = doc.page_content
        at, spans = text.find(piece), find_whole_sentences(text)
        for i, (start, end) in enumerate(spans):
            middle = at + len(piece) // 2
            if at < 0 or not start <= middle < end:
                continue
            if i and re.match(r"다만|이 경우|그러나|따라서", text[start:end]):
                start = spans[i - 1][0]
            return f'{ORIGINAL}"{text[start:end]}"' if end - start <= MAX_ORIGINAL else ""
    return ""


# 주의는 근거보다 세게 쓰기 쉽다. 아래 말이 답에만 있고 근거에 없으면 더 센 것으로 본다.
EMPHASIS = re.compile(r"(반드시|꼭|절대로?|무조건) ")
STRONGER = [
    (re.compile(r"(때|경우|뒤|후|에|해야|받아야)만 |오직"), re.compile(r"만 |한하|한한다|외의")),  # ~할 때만
    (re.compile(r"해야 |하여야 |마세요|필수|야 합니다"), re.compile(r"야 |의무|요건|필요|좋습니다|적어야")),  # 해야 한다
    (re.compile(r"없|않|못|아니|무효"), re.compile(r"없|않|못|아니|불복|상실|소멸|취하|각하|배제")),  # ~하지 않으면 안 된다
]
SURE = ["각하", "취하", "취소", "기각", "철회"]  # 근거가 "~할 수 있다"인데 "~된다"고 쓰기 쉬운 일


DENIED = re.compile(r"없|않|못|아니|안 [되됩]|무효")
RESULT = re.compile(r".*(?:[가-힣]면|경우(?:에는|에)?|때(?:에는|에)?|채|없이)[ ,]")  # 조건이 끝나고 결과가 시작하는 곳


def get_result(sentence):
    """문장에서 조건을 뺀 결과 부분만 꺼낸다. "허가가 없으면 출석할 수 없다" → 출석할 수 없다"""
    return RESULT.sub("", re.sub(r"\([^()]*\)", "", sentence).strip())


def is_stronger(body, sentence):
    """답의 주의가 근거 문장보다 세게 말하면 True."""
    if DENIED.search(get_result(body)) and not re.search(DENIED.pattern + "|" + LOSS.pattern, get_result(sentence)):
        return True  # 근거는 "~하면 할 수 있다"인데 "~하지 않으면 할 수 없다"로 뒤집어 썼다
    if any(said.search(body) and not written.search(sentence) for said, written in STRONGER):
        return True
    return any(word in body and "수 있" not in body and re.search(rf"{word}[^.]{{0,12}}수 있", sentence) for word in SURE)


def soften(body, docs):
    """주의를 근거와 비교한다. 더 세면 근거 문장으로 바꾸고, 근거가 없으면 빈 글자를 돌려준다."""
    if SAFE.search(body) and re.search(r"이사|전출|점유", body) or body.startswith(ORIGINAL):
        return body  # 등기가 끝나기 전에 이사하지 말라는 주의는 꼭 필요하므로 그대로 둔다
    sentences = [s for doc in docs for s in split_sentences(doc.page_content) if match(body, s) >= 0.4]
    if not sentences:
        return ""
    text = " ".join(sentences)
    body = EMPHASIS.sub(lambda found: found.group() if found.group(1) in text else "", body)
    best = max(match(body, s) for s in sentences)
    if any(not is_stronger(body, s) for s in sentences if match(body, s) >= best * 0.95):
        return body  # 가장 비슷한 문장하고만 비교한다
    return quote_source(max(sentences, key=lambda s: match(body, s)), docs)


def keep_condition(name, body, docs):
    """조건을 바꿔 썼을 수 있으면 근거 문장으로 바꾼다. 비슷한 근거 문장이 없는 조건이면 빈 글자를 돌려준다."""
    sentence = find_best(body, docs)
    if not IF.search(body):
        return body
    made_up_only = ONLY.search(body) and not ONLY.search(sentence)
    if name == "summary" and match(body, sentence) < 0.4:
        return body  # 비슷한 문장이 없는데 원문을 붙이면 엉뚱한 글이 나온다
    if TRICKY.search(sentence) or made_up_only:
        return quote_source(sentence, docs) or (body if name == "summary" else "")
    if name != "summary" and match(body, sentence) < 0.4 and not SAFE.search(body):
        return ""  # 자료의 여러 곳에서 낱말만 가져와 새로 만든 조건이다
    return body


def tidy_action(body):
    """"~해야 합니다"로 쓴 할 일을 "~하세요"로 맞춘다."""
    return re.sub(r"해야 합니다$", "하세요", body)


def tidy_summary(body, docs):
    """한 줄 답의 말투를 맞추고, 근거가 "필요가 있다"인데 "해야 한다"고 쓴 것을 근거의 표현으로 바꾼다."""
    body = re.sub(r"^(네|아니요|아니오|조건에 따라 다릅니다)[,.] *", "", body.replace("()", ""))  # 첫마디는 코드가 붙인다
    body = re.sub(r"해야 한다$", "해야 합니다", re.sub(r"있다$", "있습니다", re.sub(r"없다$", "없습니다", body)))
    sentence = find_best(body, docs)
    if "필요가 있" in sentence and not re.search(r"야 ", sentence):
        body = re.sub(r"해야 합니다$", "할 필요가 있습니다", body)
    return body


def remove_made_up_method(body, docs):
    """자료에 없는 방법("서면으로" 등)을 지운다."""
    text = " ".join(doc.page_content for doc in docs)
    return METHOD.sub(lambda m: m.group() if m.group(1) in text else "", body)


def find_quoted(text, docs):
    """모델이 옮긴 "근거 문장"이 실제로 들어 있는 자료를 찾는다. 모델이 근거 번호를 빠뜨렸을 때 쓴다."""
    part = re.search(r"## *근거 문장(.*?)(?=\n## |$)", text, re.S)
    lines = [CITATION.sub("", line).strip("-* ") for line in part.group(1).splitlines()] if part else []
    found = {}
    for line in filter(None, lines):
        best = max(docs, key=lambda doc: support(line, [doc]))
        if support(line, [best]) >= 0.9:
            found[best.metadata["id"]] = best
    return list(found.values())


def make_marks(docs, used):
    """청크마다 출처 번호를 정해 [1][2] 모양으로 돌려준다. used에는 지금까지 쓴 청크가 쌓인다."""
    for doc in docs:
        used.setdefault(doc.metadata["id"], doc)
    order = list(used)
    return "".join(f"[{order.index(doc.metadata['id']) + 1}]" for doc in docs)


# 임대인은 "집을 넘겨받을 때까지"만 보증금 지급을 거절할 수 있다. 이 조건을 빼면 안 줘도 된다는 뜻이 된다.
WITHHOLD = re.compile(r"(집주인|임대인)[은이][^.]*(보증금|돈)을 (돌려)?주지 않아도")
UNTIL_HANDED = re.compile(r"(인도|넘겨|돌려|비워)[가-힣 ]*(받|줄|주)[가-힣 ]*(때|전)까지|비울 때까지")
REFUSAL = re.compile(r"임대인은[^.]*인도받을 때까지 보증금의 지급을 거절")


def fix_person(body, cited, docs):
    """임차인과 임대인을 근거와 반대로 썼으면 바로잡는다. 바로잡지 못하면 근거의 원문을 쓴다. (글, 근거)를 돌려준다."""
    if WITHHOLD.search(body) and not UNTIL_HANDED.search(WITHHOLD.search(body).group()):
        owner = [doc for doc in docs if REFUSAL.search(doc.page_content)][:1]
        return (quote_source(REFUSAL.search(owner[0].page_content).group(), owner), owner) if owner else ("", cited)
    fixed, sentence = roles.correct(body, docs)
    if fixed:
        return fixed, cited
    owner = [doc for doc in docs if sentence in doc.page_content][:1]
    return quote_source(sentence, owner), owner


def organize(text, chunks, used, given="", only=None):
    """답변 글을 칸별로 나누고 번호를 다시 매긴다. 내용이 없는 칸은 넣지 않는다. only를 주면 그 칸들만 쓴다."""
    # given은 사용자가 알려 준 질문과 상황이다. 숫자를 지어냈는지 검사할 때 쓴다.
    answer = {}
    docs = [doc for doc, _ in chunks]
    quoted = find_quoted(text, docs)
    for title, items in split_sections(text).items():
        name = TITLES[title]
        if only and name not in only:
            continue
        items = share_last_citation(items) if name in DOCUMENT_BOXES else items[:MAX_ITEMS]
        for item in items:
            body, numbers = split_citations(item, len(chunks))
            cited = [docs[n - 1] for n in numbers]
            if not cited and name not in DOCUMENT_BOXES and support(body, quoted) >= (0.5 if name == "summary" else 0.65):
                cited = quoted
            if not body or not cited or NO_ANSWER.search(body):
                continue
            if name in DOCUMENT_BOXES:
                body = tidy_document(body, cited)
            else:
                body, cited = fix_person(body, cited, docs)
                if not body:
                    continue
            cited = cite_proofs(body, fix_citation(body.split(":")[-1], cited, docs), docs)
            if name == "when" and WHERE.search(body):
                continue
            body = remove_made_up_method(body, cited)
            if name == "todo":
                body = tidy_action(body)
            if name == "summary":
                body = tidy_summary(body, cited)
            if name == "todo" and (not ACTION.search(body) or is_others_job(body, cited)):
                continue
            if is_weak(name, body, cited):
                continue
            if name in DOCUMENT_BOXES and (FRAGMENT.search(body) or BUSINESS.search(body) or not is_in_sources(body, cited)):
                continue
            if is_unsafe(body, given) or has_made_up_number(body, cited, given) or has_made_up_effect(body, cited):
                continue
            if name in ("caution", "tips") and (has_made_up_worry(body, cited) or has_made_up_loss(body, cited)):
                continue
            if name in ("summary", "caution", "tips"):
                body = keep_condition(name, body, cited)
                if not body:
                    continue
            box = choose_box(name, body)
            if box == "caution":
                body = soften(body, cited)
                if not body:
                    continue
            lines = answer.setdefault(box, [])
            same = any(CITATION.sub("", line).strip() == body for line in lines) if name in DOCUMENT_BOXES else is_repeated(body, lines)
            if not same:  # 넣을 문장에만 출처 번호를 붙인다
                lines.append(f"{body} {make_marks(cited, used)}")
    return {name: lines[0] if name in ONE_LINE else lines for name, lines in answer.items()}


# ===== 8. 한 가지를 묻는 질문에 답하기 =====
# 검색 20개 → Rerank 5개 → 답변을 한 번씩 한다. 금액을 묻는 질문도 검색어만 바꿔 같은 길로 간다.
def search_once(query, k=TOP_K, rerank_query=None):
    """검색과 Rerank를 한 번 하고, 중간 결과와 걸린 시간을 돌려준다. rerank_query를 주면 그 글로 점수를 매긴다."""
    start = time.perf_counter()
    candidates, local = retrieve_from(query)
    searched = time.perf_counter()
    selected, reranked = select_chunks(rerank_query or query, candidates, k, fixed=rerank_query is not None)
    return {
        "query": query, "candidates": candidates, "selected": selected, "reranked": reranked, "local_search": local,
        "search_time": searched - start, "rerank_time": time.perf_counter() - searched,
    }


DEPENDS_FIRST = procedure.DEPENDS["조건에 따라 다르다"]
NOT_NEEDED = re.compile(r"(지 않아도|지 않고도|(^| )안 [가-힣]+도) |필요(하지|는|가)? ?(않|없)|야 하는 것은 아니|없이도 ")
FREE = re.compile(r"요건으로 하지 (않|아니)|불문|하지 (않|아니하)고도|(없|않)아도")  # 자료에서 하지 않아도 된다고 적을 때 쓰는 말


def find_free_sentence(text, docs):
    """모델이 옮긴 근거 문장 가운데, 하지 않아도 된다고 적힌 문장을 자료에서 찾아 원문과 청크를 돌려준다."""
    part = re.search(r"## *근거 문장(.*?)(?=\n## |$)", text, re.S)
    for line in part.group(1).splitlines() if part else []:
        line = CITATION.sub("", line).strip("-* ")
        if FREE.search(line):
            doc = max(docs, key=lambda d: match(line, find_best(line, [d])))
            sentence = find_best(line, [doc])
            if FREE.search(sentence) and match(line, sentence) >= 0.9:
                return quote_source(sentence, [doc]), doc
    return "", None


def choose_verdict(text, verdicts, summary, docs):
    """모델이 고른 판정을 첫마디로 바꾼다. 판정이 한 줄 답이나 근거와 어긋나면 "조건에 따라 다릅니다"로 한다."""
    part = re.search(r"## *판정\s*(.*?)(?=\n## |$)", text, re.S)
    said = part.group(1) if part else ""
    name = next((v for v in sorted(verdicts, key=len, reverse=True) if v in said), None)
    if name is None:
        return ""
    denied = bool(re.search(r"(수 없|안 됩|않습|아닙)[가-힣]*( *\[\d+\])*$", summary))
    must_without_source = name == "해야 한다" and not re.search(r"야 ", find_best(summary, docs))
    if (name == "된다" and denied) or (name == "안 된다" and re.search(r"수 있습니다( *\[\d+\])*$", summary)) or must_without_source:
        name = "조건에 따라 다르다"
    if "안 해도 된다" in verdicts and NOT_NEEDED.search(summary):
        name = "안 해도 된다"  # 하지 않아도 된다고 써 놓고 다른 판정을 고른 때
    elif name == "해야 한다" and re.search(r"[가-힣]도 (되|됩)", summary):
        name = "조건에 따라 다르다"
    return verdicts[name]


def choose_verdict_prompt(question, verdicts):
    """묻는 말에 맞는 프롬프트를 고른다."""
    if "해야 한다" not in verdicts:
        return VERDICT_PROMPT
    return CONSENT_MUST_PROMPT if procedure.asks_consent(question) else MUST_PROMPT


def answer_verdict(question, verdicts, situation, used, llm=None):
    """"되나요?"처럼 묻는 질문에 답한다. 첫 줄에 되는지 안 되는지를 먼저 말한다."""
    found = search_once(build_query(add_legal_words(question), situation))
    min_score = MIN_SCORE_WITH_SITUATION if describe_situation(situation) else MIN_SCORE
    if not is_related(found["selected"], found["reranked"], min_score):
        return {}, [found], None
    guide = ", ".join(f'"{name}"' for name in verdicts)
    text, speed = generate(question, situation, found["selected"], llm, choose_verdict_prompt(question, verdicts), guide)
    answer = organize(text, found["selected"], used, found["query"])
    warning = next((line for line in answer.get("caution", []) if SAFE.search(line)), None)
    if "summary" not in answer and warning and procedure.MOVING.search(question):
        answer = {"summary": warning, **answer}  # 이사를 물었는데 첫 줄만 걸러졌으면, 꼭 필요한 이사 주의로 답한다
    if "summary" not in answer:
        return {}, [found], speed
    if answer.get("todo"):
        answer["todo"] = [line for line in answer["todo"] if not procedure.asks_again(line, situation)]
    first = choose_verdict(text, verdicts, answer["summary"], [doc for doc, _ in found["selected"]])
    if first == DEPENDS_FIRST and "안 해도 된다" in verdicts:
        original, doc = find_free_sentence(text, [doc for doc, _ in found["selected"]])
        if original:  # 하지 않아도 된다는 문장을 옮겨 놓고 답에는 쓰지 않았다. 그 문장을 그대로 보여준다
            first, answer["summary"] = verdicts["안 해도 된다"], f"{original} {make_marks([doc], used)}"
    answer["summary"] = f"{first} {answer['summary']}".strip()
    return {name: lines for name, lines in answer.items() if lines}, [found], speed


def add_documents(answer, used, papers, papers_used):
    """되는지 답한 뒤에 그 절차의 서류를 덧붙인다. 출처 번호는 앞의 답에 이어서 다시 매긴다."""
    docs = list(papers_used.values())
    for name in DOCUMENT_BOXES:
        lines = [re.sub(r"\[(\d+)\]", lambda n: make_marks([docs[int(n.group(1)) - 1]], used), line) for line in papers.get(name, [])]
        if lines:
            answer[name] = lines


def answer_verdict_and_documents(question, verdicts, choice, situation, used, llm=None):
    """되는지 묻는 말과 서류 이야기가 함께 있으면, 두 답을 동시에 만들어 되는지부터 보여준다."""
    papers_used = {}
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(answer_verdict, question, verdicts, situation, used, llm)
        second = pool.submit(answer_documents, choice, choice["question"], situation, papers_used, llm)
        (answer, searches, speed), (papers, more, paper_speed) = first.result(), second.result()
    if not answer:  # 되는지는 자료에서 찾지 못했다. 서류만 보여주면 되는 것으로 오해할 수 있어 답하지 않는다
        return {}, searches + more, speed
    add_documents(answer, used, papers, papers_used)
    speeds = [s for s in (speed, paper_speed) if s]
    return answer, searches + more, combine_speed(speeds, 0)


def answer_once(question, situation, used, llm=None, prompt=ONE_PROMPT, only=None, min_score=None):
    """질문 하나를 검색해 답한다. (답변, 검색 결과 목록, 속도)를 돌려준다."""
    found = search_once(build_query(add_legal_words(question), situation))
    if min_score is None:
        min_score = MIN_SCORE_WITH_SITUATION if describe_situation(situation) else MIN_SCORE
    if not is_related(found["selected"], found["reranked"], min_score):
        return {}, [found], None
    # 서로 말이 없었다는 질문은 모델이 갱신과 잇지 못할 때가 있어, 무엇을 묻는지 풀어서 건넨다
    asked = f"{question} (묵시적 갱신이 되는지, 되면 기간과 조건은 어떤지)" if asks_renewal(question) else question
    text, speed = generate(asked, situation, found["selected"], llm, prompt)
    answer = organize(text, found["selected"], used, found["query"], only)
    if answer.get("todo"):
        answer["todo"] = [line for line in answer["todo"] if not procedure.asks_again(line, situation)]
        answer = {name: lines for name, lines in answer.items() if lines}
    if not only and "summary" not in answer:
        return {}, [found], speed  # 질문에 바로 답할 근거가 없으면 답하지 않는다
    return answer, [found], speed


def answer_documents(choice, question, situation, used, llm=None):
    """절차 하나에 필요한 서류를 답한다. 그 절차의 이름이 있는 자료만 근거로 쓴다."""
    question = procedure.complete_question(question, choice)
    found = search_once(build_query(question, situation))
    chunks = [c for c in found["selected"] if re.search(choice["must"], c[0].page_content)]
    min_score = MIN_SCORE_WITH_SITUATION if describe_situation(situation) else MIN_SCORE
    if not chunks or not is_related(found["selected"], found["reranked"], min_score):
        return {}, [found], None
    for _ in range(2):  # 자료가 있는데도 가끔 "근거 없음"이라고 해서, 서류를 찾지 못하면 한 번 더 묻는다
        used.clear()
        text, speed = generate(question, situation, chunks, llm, DOCUMENT_PROMPT)
        answer = organize(text, chunks, used, found["query"])
        for name in DOCUMENT_BOXES:
            answer[name] = [line for line in answer.get(name, []) if not procedure.is_other_form(line, choice)]
        answer = {name: lines for name, lines in answer.items() if lines}
        if any(answer.get(name) for name in DOCUMENT_BOXES):
            break
    if not any(answer.get(name) for name in DOCUMENT_BOXES):
        return {}, [found], speed
    marks = make_marks(list(used.values()), used)
    return {"summary": f"{choice['label']}에 필요한 서류를 아래에 정리했습니다 {marks}", **answer}, [found], speed


# 비용을 물으면 금액이 자료에 있는지 코드가 확인한다. 없는 금액은 없다고 말하고, 자료에 있는 비용 내용을 알려 준다.
COST = re.compile(r"비용|(?<![가-힣])인지(?=[를가 ])|인지액|수수료|송달료")
PRICE = re.compile(r"(\d[\d,]*원)의 ([가-힣]+)[을를]")
CLAIM = re.compile(r"비용을 임대인에게 청구할 수 있")


def find_cost_sentences(choice, docs):
    """그 절차의 자료에서 비용을 말하는 (문장, 청크)를 모은다."""
    mine = [doc for doc in docs if re.search(choice["must"], doc.page_content)]
    return [(s.strip(), doc) for doc in mine for s in split_sentences(doc.page_content) if COST.search(s)]


def answer_cost(choice, question, used, llm=None):
    """비용이 얼마인지 묻는 질문에 답한다. 비용 이야기가 자료에 전혀 없으면 답하지 않는다."""
    found = search_once(f"{choice['label']} 신청 비용은 얼마이고 누구에게 청구할 수 있는지, 신청서에 붙이는 인지")
    sentences = find_cost_sentences(choice, [doc for doc, _ in found["candidates"]])
    if not sentences:
        return {}, [found], None
    docs = list({doc.metadata["id"]: doc for _, doc in sentences}.values())[:TOP_K]
    prices = [(price, doc) for s, doc in sentences for price in PRICE.findall(s) if doc in docs]
    claim = next((doc for s, doc in sentences if CLAIM.search(s) and doc in docs), None)
    if prices:
        listed = ", ".join(dict.fromkeys(f"{name} {amount}" for (amount, name), _ in prices))
        summary = f"자료에 적힌 금액은 신청서에 붙이는 {listed}입니다. 그 밖의 비용이 얼마인지는 자료에 없습니다"
    else:
        summary = "비용이 얼마인지는 자료에 없습니다"
    if claim:
        summary += f". {choice['label']}에 든 비용은 집주인에게 청구할 수 있습니다"
    proofs = [doc for _, doc in prices] + ([claim] if claim else [])
    summary += f" {make_marks(proofs or docs[:1], used)}"
    chunks = [(doc, 1.0) for doc in docs]
    text, speed = generate(question, None, chunks, llm, COST_PROMPT)
    tips = [line for line in organize(text, chunks, used, found["query"], ["tips", "caution"]).get("tips", []) if COST.search(line)]
    if not tips and not proofs:  # 모델이 옮기지 않았으면 자료의 문장을 그대로 보여준다
        quotes = [(quote_source(s, [doc]), doc) for s, doc in sorted(sentences, key=lambda item: len(item[0]))]
        tips = [f"{quote} {make_marks([doc], used)}" for quote, doc in quotes if quote][:2]
    if not tips and not proofs:
        return {}, [found], speed
    return {"summary": summary, **({"tips": tips} if tips else {})}, [found], speed


# 확정일자만으로는 먼저 받을 수 없다. 대항요건도 갖춰야 한다. 먼저 받는다고 말하면서 이 조건이 빠지면 근거를 달아 붙인다.
PRIORITY = re.compile(r"후순위|우선(하여|해|적으로)[^.]{0,12}(변제|받)|먼저[^.]{0,14}(변제|받)|(다른|그 ?밖의) 채권자[^.]{0,6}(보다|먼저|우선)")
NEEDS_BOTH = re.compile(r"대항요건[^.]*확정일자[^.]*갖춘 임차인[^.]*(우선|먼저)")
PRIORITY_QUERY = "대항요건과 확정일자를 갖춘 임차인은 후순위권리자보다 우선하여 보증금을 변제받을 권리가 있다"
BOTH = "확정일자와 함께 대항요건(집을 넘겨받고 전입신고를 한 것)도 갖춰야 합니다"


def add_priority_condition(answer, searches, question, used):
    """우선순위를 말하는 한 줄 답에 대항요건이나 확정일자가 빠졌으면 조건을 덧붙인다."""
    summary = answer.get("summary", "") if answer else ""
    about = PRIORITY.search(summary) or ("확정일자" in question and re.search(r"먼저|우선|순위|대항력", question + summary))
    if not summary or not about or re.search(r"소액|최우선", question) or "임차권등기" in question + summary:
        return
    if "대항요건" in summary and "확정일자" in summary:
        return
    docs = list(used.values()) + [doc for s in searches for doc, _ in s["candidates"]]
    doc = next((doc for doc in docs if NEEDS_BOTH.search(doc.page_content)), None)
    if doc is None:  # 이번 근거에 없으면 조건이 적힌 청크를 따로 찾는다
        doc = next((doc for doc, _ in retrieve(PRIORITY_QUERY) if NEEDS_BOTH.search(doc.page_content)), None)
    if doc:
        body, marks = re.match(r"(.*?)((?: ?\[\d+\])*)$", summary, re.S).groups()
        mine = make_marks([doc], used)
        answer["summary"] = f"{body.rstrip(' .')}. 다만 {BOTH} {marks.strip()}{'' if mine in marks else mine}"


# 서로 말이 없어 계약이 저절로 이어지면 기간은 2년으로 본다(제6조제2항). 이어진다고만 하고 기간이 빠지면 근거를 달아 붙인다.
RENEWED = re.compile(r"갱신|연장|다시 임대차|이어")
RENEWED_PERIOD = re.compile(r"제1항의 경우 임대차의 존속기간은 2년으로 본다")


def add_renewed_period(answer, searches, question, used):
    """저절로 이어진 계약의 결과를 답하면서 2년이 빠졌으면 한 줄 답에 붙인다."""
    summary = answer.get("summary", "") if answer else ""
    if not RENEWED.search(summary) or not asks_renewal(question):
        return
    if "2년" in " ".join([summary] + answer.get("tips", []) + answer.get("caution", [])):
        return
    docs = list(used.values()) + [doc for s in searches for doc, _ in s["candidates"]]
    doc = next((doc for doc in docs if RENEWED_PERIOD.search(doc.page_content)), None)
    if doc is None:
        doc = next((doc for doc, _ in retrieve(RENEWAL_WORDS) if RENEWED_PERIOD.search(doc.page_content)), None)
    if doc:
        body, marks = re.match(r"(.*?)((?: ?\[\d+\])*)$", summary, re.S).groups()
        mine = make_marks([doc], used)
        answer["summary"] = f"{body.rstrip(' .')}. 이때 이어지는 계약 기간은 2년으로 봅니다 {marks.strip()}{'' if mine in marks else mine}"


# 받을 금액은 예측하지 않는다. 받은 보증금만 알려 주고, 달라지는 이유를 자료에서 찾는다.
MONEY_QUESTION = "집이 경매되면 임차인이 보증금을 다 돌려받지 못할 수 있는 이유와 우선변제권의 순위"


def answer_money(situation, used, llm=None):
    """보증금과, 실제로 받을 금액이 달라지는 이유를 답한다."""
    answer, found, speed = answer_once(MONEY_QUESTION, None, used, llm, MONEY_PROMPT, ["reasons"])
    if answer.get("reasons"):
        deposit = (situation or {}).get("deposit")
        known = f"알려 주신 보증금은 {deposit:,}원입니다" if deposit is not None else "보증금이 얼마인지 알려 주세요"
        marks = make_marks(list(used.values()), used)
        answer = {"summary": f"{known}. 실제로 돌려받을 금액은 사정에 따라 달라져 예측하지 않습니다 {marks}", **answer}
    return answer, found, speed


# ===== 9. 전체 절차를 묻는 질문에 답하기 =====
# 단계마다 따로 검색하고 따로 답을 만든 뒤 순서대로 잇는다. 여러 단계를 동시에 처리해 시간을 줄인다.
# 근거를 찾지 못한 단계는 뺀다.
def search_stage(queries, situation):
    """단계 하나의 검색어들로 찾는다. 후보는 상황을 붙여 찾고, 점수는 그 단계와 맞는지만 보려고 상황을 빼고 매긴다."""
    with ThreadPoolExecutor(len(queries)) as pool:  # 검색어가 여러 개면 동시에 찾는다
        return list(pool.map(lambda q: search_once(build_query(q, situation), STAGE_TOP_K, rerank_query=q), queries))


def merge_chunks(searches, must=""):
    """검색 결과들에서 관련 있는 청크를 겹치지 않게 모은다. 점수가 낮거나 꼭 있어야 할 낱말(must)이 없으면 뺀다."""
    merged = {}
    for s in searches:
        for doc, score in s["selected"]:
            if is_high(score, s["reranked"], MIN_SCORE_STRICT) and re.search(must, doc.page_content):
                merged.setdefault(doc.metadata["id"], (doc, score))
    return list(merged.values())


def run_stage(title, queries, situation, llm, prompt, must="", guide=""):
    """단계 하나를 검색하고 답을 만든다."""
    searches = search_stage(queries, situation)
    chunks = merge_chunks(searches, must)
    text, speed = generate(title, situation, chunks, llm, prompt, guide) if chunks else ("", None)
    return {"searches": searches, "chunks": chunks, "text": text, "speed": speed}


def join_parts(parts, contents):
    """한 단계 안의 여러 방법(지급명령, 민사조정)을 하나로 합친다. 어떤 방법인지 앞에 이름을 붙인다."""
    if len(parts) == 1:
        return contents[0]
    joined = {}
    for part, content in zip(parts, contents):
        for name, lines in content.items():
            lines = [lines] if name in ONE_LINE else lines
            joined.setdefault(name, []).extend(f"{part['title']} - {line}" for line in lines)
    return {name: " / ".join(lines) if name in ONE_LINE else lines for name, lines in joined.items()}


def make_step(stage, results, used, given, situation=None):
    """단계 하나의 결과를 정리한다. 할 일의 근거를 찾지 못했으면 None."""
    contents = []
    for part, result in zip(procedure.get_parts(stage), results):
        content = organize(result["text"], result["chunks"], used, given)
        must = stage.get("todo_must", "")
        content["todo"] = [line for line in content.get("todo", []) if re.search(must, line) and not procedure.asks_again(line, situation)]
        contents.append(content if content["todo"] else {})
    content = join_parts(procedure.get_parts(stage), contents)
    return {"key": stage["key"], "title": stage["title"], **content} if content.get("todo") else None


def apply_checks(checks, results, stages, used, given):
    """상황별 주의를 모으고, 근거를 찾은 경우에만 단계의 순서를 바꾼다."""
    cautions, tips, reasons = [], [], []
    for check, result in zip(checks, results):
        found = organize(result["text"], result["chunks"], used, given, ["caution"])
        written = [line for s in stages for line in s.get("caution", [])] if not check["about_move"] else []
        lines = [line for line in found.get("caution", []) if not is_repeated(line, cautions + written)]
        cautions += lines[:1] if check["about_move"] else lines  # 이사 주의는 같은 말이 되풀이되기 쉬워 하나만 둔다
        tips += found.get("tips", [])
        found = found.get("caution", []) + found.get("tips", [])
        moved = procedure.move_before(stages, check["move"]) if found and check["move"] else stages
        if moved != stages:
            stages = moved
            marks = "".join(dict.fromkeys(re.findall(r"\[\d+\]", " ".join(found))))
            reasons.append(f"{check['reason']} {marks}")
    return stages, cautions, tips, reasons


def summarize_stages(stages):
    """단계의 순서를 한 줄로 요약하고, 단계마다 첫 근거 번호를 붙인다."""
    titles = [s["title"] for s in stages]
    marks = dict.fromkeys(re.search(r"\[\d+\]", s["todo"][0]).group() for s in stages)
    rest = f". 해결되지 않으면 {' → '.join(titles[1:])} 순서로 검토하세요" if titles[1:] else ""
    return f"먼저 '{titles[0]}'부터 하세요{rest} {''.join(marks)}"


def answer_procedure(question, situation, used, llm=None):
    """전체 절차를 단계별로 답한다. (답변, 단계별 검색 결과, 속도)를 돌려준다."""
    stages = procedure.choose_stages(situation)
    checks = procedure.choose_checks(question, situation)
    given = build_query(question, situation)
    jobs = [
        (f"{part['title']}에 대해 알려 주세요", part["queries"], situation, llm,
         REGISTRATION_PROMPT if s["key"] == "registration" else STAGE_PROMPT, part["must"], part.get("guide", ""))
        for s in stages for part in procedure.get_parts(s)
    ]
    stage_count = len(jobs)
    jobs += [(c["query"], [c["query"]], situation, llm, MOVE_CHECK_PROMPT if c["about_move"] else CHECK_PROMPT)
             for c in checks]
    start = time.perf_counter()
    with ThreadPoolExecutor(len(jobs)) as pool:
        results = list(pool.map(lambda job: run_stage(*job), jobs))
    wall = time.perf_counter() - start

    waiting = iter(results[:stage_count])
    steps = [make_step(s, [next(waiting) for _ in procedure.get_parts(s)], used, given, situation) for s in stages]
    steps = [step for step in steps if step]
    steps, cautions, tips, reasons = apply_checks(checks, results[stage_count:], steps, used, given)

    answer = {}
    if steps:
        answer = {"summary": summarize_stages(steps), "steps": steps}
        reasons = procedure.explain_skipped(situation) + reasons
        if reasons:
            answer["order_reasons"] = reasons
        if cautions:
            answer["caution"] = cautions
        if tips:
            answer["tips"] = tips
    names = [part["title"] for s in stages for part in procedure.get_parts(s)] + [f"확인: {c['query']}" for c in checks]
    searches = [{"stage": name, **s} for name, r in zip(names, results) for s in r["searches"]]
    return answer, searches, combine_speed([r["speed"] for r in results if r["speed"]], wall)


def combine_speed(speeds, wall):
    """동시에 만든 답변들의 속도를 하나로 합친다."""
    if not speeds:
        return None
    answer_time = max(s["answer_time"] for s in speeds)
    return {
        "ttft": min(s["ttft"] for s in speeds),
        "answer_time": answer_time,
        "tokens_per_second": sum(s["tokens"] for s in speeds) / answer_time,
    }


# ===== 10. 전체 과정 =====
# 질문의 종류에 맞는 길로 보낸다. 질문에 답할 때는 ask(), 질문 없이 먼저 안내할 때는 guide()를 부른다.
# 중간 결과(종류, 검색어, 후보, 고른 청크)도 함께 돌려줘서 과정을 볼 수 있게 한다.
def warns_about_moving(answer):
    """등기 완료 전에 이사하면 안 된다는 말이 답변에 있으면 True."""
    lines = [answer.get("summary", "")] + answer.get("todo", []) + answer.get("caution", [])
    return any("이사" in line and SAFE.search(line) for line in lines)


def add_move_warning(answer, searches, question, situation, used, llm):
    """이사를 묻는 질문인데 등기 완료 전 이사 주의가 빠졌으면, 자료에서 따로 찾아 넣는다."""
    moved_out = (situation or {}).get("still_living") is False
    if not answer or moved_out or not procedure.MOVING.search(question) or warns_about_moving(answer):
        return
    check = procedure.choose_checks(question, situation)[0]
    result = run_stage(check["query"], [check["query"]], situation, llm, MOVE_CHECK_PROMPT)
    found = organize(result["text"], result["chunks"], used, build_query(question, situation), ["caution"])
    if found.get("caution"):
        answer["caution"] = found["caution"][:1] + answer.get("caution", [])
    searches += [{"stage": f"확인: {check['query']}", **s} for s in result["searches"]]


def is_registered(question):
    """등기가 끝났다고 말한 질문이면 True. "등기가 끝나기 전에"처럼 아직 끝나지 않은 말은 False."""
    return bool(SAFE.search(question)) and not re.search(r"(끝나|마치|완료되|되)기 ?전|완료 ?전|아직|안 (끝|됐|된)", question)


def block_early_move(answer, question, situation):
    """등기 전에 이사하는 질문이면, 권리를 잃을 수 있다는 위험을 첫 줄에 말하게 한다."""
    asks_can = "된다" in procedure.choose_verdicts(question)
    asks = procedure.MOVING.search(question) and (asks_can or procedure.asks_result(question))
    if not answer or not asks or (situation or {}).get("still_living") is False or is_registered(question):
        return
    lines = [line for line in answer.get("caution", []) if SAFE.search(line)]
    warning = next((line for line in lines if LOSS.search(line)), lines[0] if lines else None)
    summary = answer["summary"]
    if warning and (not SAFE.search(summary) or not LOSS.search(summary) or summary.startswith("네")):
        answer["summary"] = f"조건에 따라 다릅니다. {warning}" if asks_can else warning


def answer_by_kind(kind, question, situation, used, llm):
    """질문의 종류에 맞는 방법으로 답한다."""
    if kind == "전체":
        return answer_procedure(question, situation, used, llm)
    if kind == "금액":
        return answer_money(situation, used, llm)
    if kind == "무관":
        return answer_once(question, None, used, llm, min_score=MIN_SCORE_STRICT)
    choice, verdicts = procedure.find_document_choice(question), procedure.choose_verdicts(question)
    cost = procedure.find_cost_choice(question)
    if choice and not verdicts:
        return answer_documents(choice, question, situation, used, llm)
    if choice:
        answer, searches, speed = answer_verdict_and_documents(question, verdicts, choice, situation, used, llm)
    elif cost:
        answer, searches, speed = answer_cost(cost, question, used, llm)
    elif verdicts:
        answer, searches, speed = answer_verdict(question, verdicts, situation, used, llm)
    else:
        prompt = RESULT_PROMPT if procedure.asks_result(question) else CONSENT_PROMPT if procedure.asks_consent(question) else ONE_PROMPT
        answer, searches, speed = answer_once(question, situation, used, llm, prompt)
    add_priority_condition(answer, searches, question, used)
    add_renewed_period(answer, searches, question, used)
    if answer.get("todo"):  # 이미 한 일을 다시 하라는 말은 뺀다
        answer["todo"] = [line for line in answer["todo"] if not procedure.asks_again(line, situation)]
        if not answer["todo"]:
            del answer["todo"]
    add_move_warning(answer, searches, question, situation, used, llm)
    block_early_move(answer, question, situation)
    return answer, searches, speed


def make_timing(start, classify_time, searches, speed):
    """걸린 시간을 모은다. 동시에 한 검색은 가장 오래 걸린 것을 적는다."""
    speed = speed or {"answer_time": 0.0, "ttft": None, "tokens_per_second": None}
    return {
        "classify": classify_time,
        "search": max((s["search_time"] for s in searches), default=0.0),
        "rerank": max((s["rerank_time"] for s in searches), default=0.0),
        "answer": speed["answer_time"],
        "ttft": speed["ttft"],
        "total": time.perf_counter() - start,
        "tokens_per_second": speed["tokens_per_second"],
    }


def find_fallback(searches):
    """퓨리오사 대신 비상용 모델을 쓴 부분의 이름을 모은다. 평소에는 빈 목록이다."""
    used = {"검색": any(s["local_search"] for s in searches), "다시 고르기": any(s["reranked"] == "비상용" for s in searches)}
    return [name for name, yes in used.items() if yes]


def make_result(start, kind, classify_time, answer, searches, speed, used, situation, ask_back=False):
    """답변, 출처, 중간 결과, 걸린 시간을 정해진 모양으로 묶는다."""
    found = bool(answer)
    need_situation = not found and not ask_back and kind != "무관" and not describe_situation(situation)
    return {
        "abstain": not found and not ask_back,
        "case": procedure.make_facts(situation) if found and kind in ("전체", "금액") else [],
        "answer": terms.explain(answer, set()) if found else None,
        "message": procedure.ASK_WHICH if ask_back else None if found else NOT_FOUND,
        "choices": procedure.make_choices() if ask_back else [],
        "hint": ASK_SITUATION if need_situation else None,
        "sources": [make_source(i, doc) for i, doc in enumerate(used.values(), start=1)] if found else [],
        "fallback": find_fallback(searches),
        "timing": make_timing(start, classify_time, searches, speed),
        "steps": {"kind": kind, "searches": searches},
    }


# 사용자가 묻기 전에 먼저 안내할 때 쓰는 질문. 종류가 정해져 있으므로 나누지 않는다.
GUIDE_QUESTION = "보증금을 돌려받으려면 무엇부터 해야 하나요?"


def guide(situation, llm=None):
    """질문 없이, 확인된 상황만으로 전체 절차를 안내한다."""
    start = time.perf_counter()
    used = {}
    answer, searches, speed = answer_procedure(GUIDE_QUESTION, situation, used, llm)
    return make_result(start, "전체", 0.0, answer, searches, speed, used, situation)


def ask(question, situation=None, llm=None, said=()):
    """질문 하나에 답하고, 답변과 출처, 중간 결과, 걸린 시간을 돌려준다. said는 이번 질문까지 사용자가 쓴 말 그대로다."""
    # 이미 한 일은 said에서만 찾는다. 완전한 문장으로 바꾼 question에는 사용자가 하지 않은 말이 들어 있을 수 있다.
    start = time.perf_counter()
    with ThreadPoolExecutor(2) as pool:  # 종류와 이미 한 일을 동시에 알아낸다
        kind, done = pool.submit(classify, question), pool.submit(find_done, "\n".join(said or [question]))
        kind, done = kind.result(), done.result()
    classify_time = time.perf_counter() - start
    if done:
        situation = {**(situation or {}), "done": done}
        next_step = procedure.asks_next(question) or procedure.needs_next_step(question)
        kind = "전체" if kind == "하나" and next_step else kind
    used = {}  # 답변에 쓴 청크. 쌓인 순서가 출처 번호가 된다
    if kind == "하나" and procedure.wants_whole(question):
        kind = "전체"
    ask_back = kind == "하나" and procedure.needs_choice(question)
    answer, searches, speed = ({}, [], None) if ask_back else answer_by_kind(kind, question, situation, used, llm)
    return make_result(start, kind, classify_time, answer, searches, speed, used, situation, ask_back)


def prepare():
    """정해진 검색어의 점수를 미리 매겨 둔다. 서버를 켠 뒤 첫 안내도 빨리 나오게 하기 위해서다."""
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda q: search_once(q, STAGE_TOP_K, rerank_query=q), procedure.list_fixed_queries()))


# ===== 11. 터미널에서 확인하기 =====
# 'python rag.py "질문"'으로 실행하면 단계마다 중간 결과를 보여준다.
CARDS = [("할 일", "todo"), ("달라지는 이유", "reasons"), ("주의", "caution"), ("알아 두세요", "tips"),
         ("모두 내는 서류", "documents"), ("해당하는 경우만 내는 서류", "documents_if")]


def print_chunks(title, chunks):
    """청크 목록을 순서, 점수, 출처와 함께 출력한다."""
    print(f"\n[{title}]")
    for i, (doc, score) in enumerate(chunks, start=1):
        m = doc.metadata
        print(f"{i:>2}위 {score:.4f} {m['id']:<11} {m['source']} | {m['section']}")


def print_search(search):
    """검색 하나의 후보와 고른 청크를 출력한다."""
    print("\n[검색어]", search.get("stage", ""), "\n" + search["query"])
    print_chunks("검색 20개 (유사도)", search["candidates"])
    count = len(search["selected"])
    if search["local_search"] or search["reranked"] == "비상용":
        print("대체 모델 사용:", ", ".join(find_fallback([search])))
    title = f"Rerank {count}개 (관련도)" if search["reranked"] else f"벡터 검색 사용 {count}개 (유사도)"
    print_chunks(title, search["selected"])


def print_cards(content, indent=""):
    """내용이 있는 칸만 제목과 함께 출력한다."""
    for title, name in CARDS:
        if content.get(name):
            print(f"{indent}<{title}>")
            for item in content[name]:
                print(f"{indent} - {item}")


def print_answer(result):
    """답변과 출처를 출력한다. 근거가 없으면 안내 문구만 나온다."""
    print("\n[답변]")
    for fact in result["case"]:
        print(f"{fact['label']}: {fact['value']}")
    if result["answer"] is None:
        print("\n".join(text for text in (result["message"], result["hint"]) if text))
        for choice in result["choices"]:
            print(f" - {choice['label']}: {choice['question']}")
    else:
        answer = result["answer"]
        print("한 줄 답:", answer.get("summary", ""))
        for reason in answer.get("order_reasons", []):
            print("순서를 바꾼 이유:", reason)
        for i, step in enumerate(answer.get("steps", []), start=1):
            print(f"\n{i}단계. {step['title']}")
            if step.get("when"):
                print("  언제:", step["when"])
            print_cards(step, "  ")
        print_cards(answer)
    print(f"\n[출처] {len(result['sources'])}개")
    for s in result["sources"]:
        print(f"[{s['number']}] {s['document']} | {s['section']} | {s['date']} ({s['date_type']})\n    {s['url']}")


def main():
    """질문 하나를 단계별로 처리하고 출력한다."""
    result = ask(sys.argv[1])
    print("[질문의 종류]", result["steps"]["kind"])
    for search in result["steps"]["searches"]:
        print_search(search)
    print_answer(result)


if __name__ == "__main__":
    main()
