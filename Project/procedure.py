"""보증금을 돌려받는 전체 절차의 단계와 순서를 정한다. 검색과 답변은 rag.py가 한다."""

import re
from datetime import date

# ===== 1. 절차의 단계 =====
# 한 번에 5개만 찾으면 자료가 한두 단계에 몰려 나머지가 빠진다. 그래서 단계마다 따로 검색한다.
# 여기에는 무엇을 찾을지만 적는다. 안내할 내용은 검색한 자료에서만 가져온다.
# must는 자료에 꼭 있어야 하는 낱말이다. 다른 단계의 자료가 섞이는 것을 막는다.
# parts는 한 단계 안의 여러 방법이다. 함께 물으면 하나가 빠지기 쉬워서 따로 찾고 따로 답한다.
# guide는 앞 단계와 겹치지 않게 답변 모델에 더 알려 줄 말이고, todo_must는 할 일에 꼭 있어야 하는 말이다.
STAGES = [
    {"key": "notice", "title": "내용증명 보내기", "must": "내용증명", "queries": [
        "보증금 반환을 독촉하는 내용증명우편 발송과 적을 내용"]},
    {"key": "registration", "title": "임차권등기명령 신청하기", "must": "임차권등기", "queries": [
        "임차권등기명령 신청 요건과 임차권등기를 마쳤을 때의 효력",
        "임차권등기명령신청서를 내는 법원과 신청절차",
        "임차권등기명령신청서에 첨부하는 서류"]},
    {"key": "order", "title": "지급명령이나 민사조정 신청하기", "parts": [
        {"title": "지급명령", "must": "지급명령", "queries": [
            "지급명령 신청 방법과 신청하는 법원",
            "지급명령 절차를 이용하는 것이 편리한 경우",
            "지급명령에서 임대인의 주소를 보정하지 않은 경우"],
         "guide": "\"언제\"에는 신청하는 법원이 아니라, 임대인이 어떤 태도일 때 이 절차가 편리한지 [근거]에서 찾아 \"~할 때 이용하면 편리합니다\"로 쓰세요."},
        {"title": "민사조정", "must": "조정", "queries": [
            "민사조정제도를 이용할 수 있는 경우와 신청하는 법원",
            "민사조정 신청 방법과 조정이 성립했을 때의 효력"],
         "guide": "신청인(세입자)이 출석하지 않은 경우와 상대방이 출석하지 않은 경우를 바꿔 쓰지 마세요."}]},
    {"key": "lawsuit", "title": "보증금반환청구소송 하기", "must": "소송", "queries": [
        "보증금반환청구소송을 제기하는 방법과 특례",
        "보증금반환청구의 소를 제기하는 법원"]},
    {"key": "enforcement", "title": "강제집행(경매) 신청하기", "must": "경매|강제집행", "queries": [
        "확정판결이나 집행권원으로 임차주택 경매를 신청해 보증금을 회수하는 방법",
        "확정된 지급명령에 기한 강제집행 신청",
        "민사조정이 성립한 뒤 조정조서에 기하여 강제집행을 할 수 있는 경우"],
     "todo_must": r"(경매|강제집행)[^.]*신청하세요",
     "guide": "이 단계는 확정판결, 확정된 지급명령, 조정조서 중 하나를 이미 받은 뒤에 합니다. "
              "할 일에는 그것을 가지고 법원에 임차주택의 경매를 신청하라고 쓰세요. 소송을 내거나 판결을 받으라는 말은 앞 단계의 일이므로 쓰지 마세요. "
              "\"이에 준하는 집행권원\"이라고 쓰지 말고 [근거]에 있는 이름을 쓰세요. "
              "\"해당하면 내는 서류\"에는 확정판결, 확정된 지급명령, 조정조서를 한 줄에 하나씩, 이 이름 그대로 \"소송에서 이긴 경우: 확정판결\"처럼 쓰세요."},
]

# 계약이 끝나지 않았을 수 있을 때만 맨 앞에 넣는 단계
END_STAGE = {"key": "ended", "title": "계약이 끝났는지 확인하기", "must": "갱신|해지", "queries": [
    "묵시적 갱신이 된 경우 계약 해지 통지와 효력이 생기는 시기"]}


def get_parts(stage):
    """단계 안의 방법들을 돌려준다. 방법이 하나뿐이면 단계 자신을 돌려준다."""
    return stage.get("parts", [stage])


# 이미 한 일마다 안내에서 뺄 단계. 사용자가 끝냈다고 말한 일을 다시 시키지 않고 그다음 단계부터 안내하기 위해서다.
# words는 사용자의 말에 꼭 있어야 하는 낱말이고, again은 그 일을 다시 하라는 문장이다.
DONE = {
    "내용증명 보냄": {"words": "내용증명|우편", "skip": ["notice"], "again": r"내용증명[^.]*(보내|발송|제출|작성)"},
    "임차권등기 신청함": {"words": "등기", "skip": ["notice", "registration"], "again": r"임차권등기(명령)?[^.]*신청하"},
    "임차권등기 마침": {"words": "등기", "skip": ["notice", "registration"], "again": r"임차권등기(명령)?[^.]*(신청|접수|제출)하"},
    "지급명령 신청함": {"words": "지급명령", "skip": ["notice", "order"], "again": r"지급명령[^.]*신청하"},
    "민사조정 신청함": {"words": "조정", "skip": ["notice", "order"], "again": r"조정[^.]*신청하"},
    "소송 냄": {"words": "소송|재판|소장", "skip": ["notice", "order", "lawsuit"], "again": r"소송[^.]*제기하|소를 제기하"},
    "지급명령 확정됨": {"words": "지급명령", "skip": ["notice", "order", "lawsuit"], "again": r"지급명령을 신청하", "title": True},
    "조정 성립함": {"words": "조정|합의", "skip": ["notice", "order", "lawsuit"], "again": r"조정을 신청하", "title": True},
    "소송에서 이김": {"words": "소송|재판|판결|승소", "skip": ["notice", "order", "lawsuit"], "again": r"소송[^.]*제기하|소를 제기하", "title": True},
}
LAST_STEP = {"지급명령 신청함": "지급명령 확정됨", "민사조정 신청함": "조정 성립함", "소송 냄": "소송에서 이김", "임차권등기 신청함": "임차권등기 마침"}
PAST = re.compile(r"[했났됐렸냈쳤겼았었렀뒀갔졌왔]|보낸|마친|끝낸|신청한|이긴|확정된")  # 이미 한 일을 말할 때 나오는 말
ASKS_NEXT = re.compile(r"다음|이제|남은|그 ?뒤|또 (뭐|무|할)|다른 방법")  # 이어서 할 일을 묻는 말


def may_have_done(question):
    """이미 한 절차를 말했을 수 있으면 True. 모델에게 물어볼 필요가 있는지 빨리 고른다."""
    return bool(PAST.search(question)) and any(re.search(d["words"], question) for d in DONE.values())


# "소송하라는데", "소송은 아직이에요", "소송은 안 했어요"는 한 일이 아니다. 모델이 한 일로 잘못 읽은 적이 있어 코드로 한 번 더 본다.
NOT_DONE = re.compile(r"아직|(^| )(안|못) |지 ?(않|못)|하라[는고]|하래|하려|할까|하자고|준비")
CLAUSE_END = re.compile(r"(?<=는데)|(?<=지만)|(?<=[았었했냈졌렸갔겼쳤]고)|[.,?!]")


def is_only_undone(words, question):
    """그 일의 낱말이 나온 토막마다 아직 하지 않았다는 말이 있으면 True."""
    parts = [part for part in CLAUSE_END.split(question) if part and re.search(words, part)]
    return bool(parts) and all(NOT_DONE.search(part) for part in parts)


# "집주인이 내용증명을 안 받았어요. 이미 두 번 보냈어요"처럼 한 일이 다른 문장에 나오면, 절차 이름과 "보냈어요"가 떨어져 있다.
# 그래서 문장을 토막으로 나누고, 절차 이름이 없는 토막은 바로 앞에서 말한 절차로 이어서 본다.
DID = {  # 세입자가 그 일을 했다는 말
    "내용증명 보냄": r"보냈|보낸 (?:지|적|뒤|후|상태|게)|보내 ?(?:놨|놓았|뒀|두었|봤)|발송했|부쳤|(?:보내|부치|발송하)고 (?:왔|나왔)",
    "임차권등기 신청함": r"신청(?!하(?:라|려|자|래|고 싶))[^.,]{0,12}(?:했|넣었|냈|해 ?(?:놨|놓았|뒀|두었))|신청한 (?:지|뒤|후|상태)|접수했|(?:신청하|접수하|넣|내)고 (?:왔|나왔)",
    "지급명령 신청함": r"신청(?!하(?:라|려|자|래|고 싶))[^.,]{0,12}(?:했|넣었|냈|해 ?(?:놨|놓았|뒀|두었))|신청한 (?:지|뒤|후|상태)|접수했|(?:신청하|접수하|넣|내)고 (?:왔|나왔)",
    "민사조정 신청함": r"신청(?!하(?:라|려|자|래|고 싶))[^.,]{0,12}(?:했|넣었|냈|해 ?(?:놨|놓았|뒀|두었))|신청한 (?:지|뒤|후|상태)|접수했|(?:신청하|접수하|넣|내)고 (?:왔|나왔)",
    "소송 냄": r"냈|걸었|걸어 ?(?:놨|놓았|뒀|두었)|제기했|시작했|접수했|(?:신청하|접수하|넣|내)고 (?:왔|나왔)",
}
DID_NOT = {  # 하지 않았다는 말
    "내용증명 보냄": r"(?:안|못) ?(?:보냈|보낸|보내|부쳤)|보내(?:지|진|지는|지도) ?(?:않|못|안)|보낸 적[이은도]? ?없|발송(?:은|을)? ?(?:안|못)",
    "소송 냄": r"(?:안|못) ?(?:냈|낸|내|걸었|했)|(?:내|걸|하)(?:지|진|지는|지도) ?(?:않|못|안)",
}
DID_NOT_APPLY = r"신청(?:은|을|도)? ?(?:안|못)|(?:안|못) ?신청|신청하(?:지|진|지는|지도) ?(?:않|못|안)|신청한 적[이은도]? ?없"
UNREAL = r"(?:어야|으면|더라면|다면|나요|는지|을까|다고 (?:치|하면|생각|착각|알))"  # "보냈어야 했는데", "보냈으면"은 한 일이 아니다
RETURNED = re.compile(r"반송|되돌아|돌아[왔온]|수령[^.]{0,6}(거부|거절)|(안|못) ?받(았|아|는다|고)|받지 ?(않|못)(았|아|고|는다)|받았|읽었|읽고")  # 보냈기 때문에 생기는 일
OTHERS = re.compile(r"(집주인|임대인|주인|상대방|친구|지인|이웃|옆집|동생|언니|다른 (?:세입자|사람))(?: ?(?:쪽|분|아저씨|아주머니))?(?:이|가|은|는|도|께서|에서)(?= )")
MYSELF = re.compile(r"(^| )(제가|저는|저도|저희|내가|나는|우리)")
OTHER_THING = re.compile(r"(문자|카톡|카카오톡|메일|메시지|편지|사진|월세|열쇠|계약서|전화|답장)[을를은는도]?( |$)")
SENTENCE_PART = re.compile(r"(?<=는데)|(?<=인데)|(?<=지만)|(?<=[았었했냈졌렸갔겼쳤]고)|(?<=[요다죠]) |[.,?!\n]")


def find_statement(name, question):
    """그 일을 했다고 했으면 True, 안 했다고 했으면 False, 분명한 말이 없으면 None. 여러 번 말했으면 마지막 말을 따른다."""
    if name not in DID:
        return None
    did, did_not = re.compile(rf"(?:{DID[name]})(?!{UNREAL})"), re.compile(DID_NOT.get(name, DID_NOT_APPLY))
    parts = [part.strip() for part in SENTENCE_PART.split(question) if part and part.strip()]
    topic, by_other, said, implied = None, False, None, None
    first = next((n for n, d in DONE.items() for part in parts if re.search(d["words"], part)), None)
    for part in parts:
        topics = [n for n in DID if re.search(DONE[n]["words"], part)]
        if topics:
            topic, by_other = topics, False
        elif OTHER_THING.search(part):
            continue  # "문자는 보냈어요"는 내용증명을 보낸 것이 아니다
        if name not in (topic or [first]):
            continue
        if MYSELF.search(part):
            by_other = False
        elif OTHERS.search(part) and did.search(part) and not did_not.search(part):
            by_other = True  # 집주인이나 친구가 한 일이다
        if did_not.search(part):
            said = said if by_other or OTHERS.search(part) else False
        elif did.search(part) and not by_other:
            said = True
        elif topics and name == "내용증명 보냄" and RETURNED.search(part) and not re.search(r"(에게서|한테서|한테|에게) ", part):
            implied = True  # 집주인이 받지 않았다면 세입자가 보낸 것이다
    return implied if said is None else said


def tells_done(question):
    """이 질문에서 이미 한 일을 분명히 말했으면 True."""
    return any(find_statement(name, question) for name in DID)


def is_done_by_tenant(name, question):
    """그 일의 낱말이 질문에 있고, 집주인이 한 일이나 아직 하지 않은 일이 아니면 True."""
    words = DONE[name]["words"]
    by_landlord = rf"(집주인|임대인)[이은] (?:(?!서|데|고|면)[^.?,]){{0,12}}({words})"
    return bool(re.search(words, question)) and not re.search(by_landlord, question) and not is_only_undone(words, question)


# 결과가 나왔다는 낱말이 없으면 신청한 것까지만 인정한다. 신청만 했는데 결과가 나온 것으로 읽으면 필요한 단계를 건너뛴다.
RESULT_WORDS = {"지급명령 확정됨": "확정", "조정 성립함": "성립|합의|조서", "소송에서 이김": "이[기긴겼길]|승소|확정|판결"}


def step_back(names, question):
    """결과를 말하지 않았는데 결과가 나왔다고 읽은 것을, 신청한 것으로 되돌린다."""
    first_step = {last: first for first, last in LAST_STEP.items()}
    fixed = [first_step[n] if n in RESULT_WORDS and not re.search(RESULT_WORDS[n], question) else n for n in names]
    return list(dict.fromkeys(fixed))


def keep_last(names):
    """신청하고 결과까지 나온 절차는 결과만 남긴다."""
    return [name for name in names if LAST_STEP.get(name) not in names]


ASKS_ORDER = re.compile(r"(뭐|뭘|무엇|무얼|어디서|어느 것)(을|를)? ?(부터|먼저)|처음부터|순서")
OTHER_ORDER = re.compile(r"배당|순위|변제|나[눠누]|서류|준비물|이삿짐")  # 돈을 나눠 받는 순서나 서류의 순서는 전체 절차가 아니다


def asks_order(question):
    """무엇부터 할지, 어떤 순서로 할지 물으면 True. 앞에 어떤 사정이 붙어도 마지막에 묻는 말을 본다."""
    return bool(ASKS_ORDER.search(question)) and not OTHER_ORDER.search(question)


def asks_next(question):
    """어떤 일을 한 다음 무엇을 할지 물으면 True. 장소, 서류, 기간처럼 한 가지를 물으면 False."""
    return bool(ASKS_NEXT.search(question)) and not re.search(r"어디|서류|얼마|언제|며칠|기간|비용|되나요|효력", question)


def needs_next_step(question):
    """이미 한 일을 말하고 묻는 말이 없거나 "어떻게 해요?"처럼 두루 물으면 True. 그다음 할 일을 안내해야 한다."""
    if not tells_done(question):
        return False
    last = [part for part in re.split(r"(?<=[.?!])\s*|(?<=는데) |(?<=지만) ", question.strip()) if part.strip()][-1]
    about_one = PROCEDURE_WORDS.search(last) and not PAST.search(last)
    asks = re.search(r"\?|나요|까요|(뭐|무엇|언제|어디|누구|누가|얼마|어떤|왜)", last)
    return not asks or bool(re.search(r"어떻게 (해|하[면나지])|어떡|어쩌|어쩔|방법이? ?(없|있)", last) and not about_one)


def asks_again(line, situation):
    """이미 한 일을 다시 하라는 문장이면 True. 받아 둔 지급명령이나 조정조서로 경매를 신청하라는 말은 다음 할 일이다."""
    if re.search(r"(경매|강제집행)[^.]*신청하", line):
        return False
    return any(re.search(DONE[name]["again"], line) for name in (situation or {}).get("done", []))


def explain_skipped(situation):
    """이미 한 일이라서 뺀 단계가 있으면 그 이유를 한 문장으로 돌려준다."""
    done = (situation or {}).get("done", [])
    return [f"이미 하신 일({', '.join(done)})은 빼고 그다음 할 일부터 안내합니다"] if done else []


def is_end_uncertain(situation):
    """갱신 거절을 알리지 않았거나 만기가 지나지 않았으면 True."""
    end_date = situation.get("end_date")
    not_yet = bool(end_date) and date.fromisoformat(end_date) >= date.today()
    return situation.get("notified_2months_before") is False or not_yet


def choose_stages(situation):
    """상황에 맞는 단계 목록을 돌려준다."""
    situation = situation or {}
    done = [DONE[name] for name in situation.get("done", [])]
    skip = {key for d in done for key in d["skip"]}
    # 임차권등기는 다른 절차를 먼저 했어도 아직 필요할 수 있어서, 직접 했다고 말했을 때만 뺀다
    stages = [s for s in STAGES if s["key"] not in skip]
    if any(d.get("title") for d in done):  # 판결처럼 강제집행을 할 근거가 있으면 강제집행부터 안내한다
        stages = sorted(stages, key=lambda s: s["key"] != "enforcement")
    return ([END_STAGE] if is_end_uncertain(situation) and not done else []) + stages


# ===== 2. 상황에 따라 확인할 점 =====
# 상황마다 주의할 점을 자료에서 따로 찾는다. 자료에서 근거를 찾았을 때만 순서도 바꾼다.
# move는 (옮길 단계, 그 앞에 둘 단계)이고, reason은 순서를 바꾼 이유다.
MOVING = re.compile(r"이사|전출|짐을|집을 비[우워]|(전입|주민등록|주소)[^.]{0,8}(옮|이전|빼|바꾸|바꿔)")


def has_rights(situation):
    """등기부에 지금 있는 권리를 적었으면 True. 사용자가 '없음'이라고 확인했으면 False."""
    return (situation.get("rights") or "없음").strip(" .") not in ("없음", "권리 없음", "없다")


def choose_checks(question, situation):
    """상황에 맞는 확인할 점 목록을 돌려준다."""
    situation = situation or {}
    moved_out = situation.get("still_living") is False
    planning = situation.get("planning_to_move") is True  # 이사할 예정인지
    checks = []  # about_move는 이사에 관한 주의인지를 뜻한다
    if "임차권등기 마침" in situation.get("done", []):
        pass  # 등기가 끝났으므로 "등기 전에 이사하지 말라"는 주의는 필요 없다
    elif moved_out:
        checks.append({
            "about_move": True,
            "query": "점유를 잃어 대항력이 사라진 뒤 임차권등기를 마치면 대항력이 회복되는지",
            "move": ("registration", "notice"),
            "reason": "이미 이사했으므로 임차권등기명령을 앞에 두었습니다"})
    else:
        checks.append({
            "about_move": True,
            "query": "보증금을 받기 전에, 임차권등기를 마치기 전에 이사하면 생기는 일",
            "move": ("registration", "notice") if planning or MOVING.search(question) else None,
            "reason": "이사할 예정이라고 하셔서 임차권등기명령을 앞에 두었습니다"})
    if situation.get("landlord_reachable") is False:
        checks.append({
            "about_move": False,
            "query": "집주인의 주소를 몰라 지급명령을 송달할 수 없는 경우",
            "move": ("lawsuit", "order"),
            "reason": "집주인과 연락이 안 되므로 소송을 지급명령보다 앞에 두었습니다"})
    if has_rights(situation):
        checks.append({
            "about_move": False,
            "query": "대항요건과 확정일자를 갖춘 임차인이 경매에서 보증금을 우선하여 변제받는 순위",
            "move": None, "reason": None})
    return checks


def list_fixed_queries():
    """이 파일에 정해 둔 검색어를 모두 돌려준다. 서버를 켤 때 점수를 미리 매기는 데 쓴다."""
    queries = [q for stage in [END_STAGE] + STAGES for part in get_parts(stage) for q in part["queries"]]
    every_check = {"still_living": False, "landlord_reachable": False, "rights": "있음"}
    checks = choose_checks("", None) + choose_checks("", every_check)
    return queries + [check["query"] for check in checks]


def move_before(stages, move):
    """단계 하나를 다른 단계 바로 앞으로 옮긴다. 둘 중 하나라도 없으면 그대로 둔다."""
    keys = [s["key"] for s in stages]
    if move[0] == "registration" and move[0] in keys and move[1] not in keys:
        return sorted(stages, key=lambda s: s["key"] != move[0])  # 앞에 둘 단계를 이미 했으면 맨 앞으로 옮긴다
    if move[0] not in keys or move[1] not in keys or keys.index(move[0]) < keys.index(move[1]):
        return stages
    moving = stages[keys.index(move[0])]
    rest = [s for s in stages if s is not moving]
    place = [s["key"] for s in rest].index(move[1])
    return rest[:place] + [moving] + rest[place:]


# ===== 3. 보증금과 날짜 계산 =====
# AI는 계산을 틀릴 수 있어서 금액과 날짜는 코드로 계산한다.
def make_facts(situation, today=None):
    """돌려받을 보증금과 만기 후 지난 날짜를 돌려준다. 받지 않은 값은 넣지 않는다."""
    situation = situation or {}
    facts = []
    if situation.get("deposit") is not None:
        facts.append({"label": "돌려받을 보증금", "value": f"{situation['deposit']:,}원"})
    if situation.get("end_date"):
        days = ((today or date.today()) - date.fromisoformat(situation["end_date"])).days
        label = "만기 후 지난 날짜" if days >= 0 else "만기까지 남은 날짜"
        facts.append({"label": label, "value": f"{abs(days)}일"})
    return facts


# ===== 4. 어떤 절차의 서류인지 되묻기 =====
# "서류는 뭐가 필요해요?"만으로는 어떤 절차인지 알 수 없다. 짐작해서 답하면 엉뚱한 서류를 알려 줄 수 있다.
ASKS_DOCUMENTS = re.compile(r"서류|준비물|준비할 것")
PROCEDURE_WORDS = re.compile(
    r"내용증명|임차권|등기|지급명령|조정|소송|재판|소액|소장|경매|강제집행|가압류|배당|항고|이의|"
    r"보증보험|반환보증|보증이행|이행청구|HUG|전세사기|피해자|피해 ?지원|해지|갱신|확정일자|전입|세액공제|대출|청약")
ASK_WHICH = "어떤 절차에 필요한 서류인지 알려 주세요"
# words는 질문이 어떤 절차인지 알아보는 말이고, must는 그 절차의 자료에 꼭 있어야 하는 말이다.
# 다른 절차의 서류가 섞이지 않게 한다. (소송 서류를 물었는데 보증보험 서류가 나온 적이 있다.)
DOCUMENT_CHOICES = [
    {"label": "임차권등기명령", "words": "임차권등기", "must": "임차권등기명령",
     "question": "임차권등기명령을 신청할 때 어떤 서류가 필요해요?"},
    {"label": "지급명령", "words": "지급명령", "must": "지급명령",
     "question": "지급명령을 신청할 때 어떤 서류가 필요해요?"},
    {"label": "민사조정", "words": "조정", "must": "조정",
     "question": "민사조정을 신청할 때 어떤 서류가 필요해요?"},
    {"label": "보증금반환청구소송", "words": "소송|소장|재판", "must": "반환청구의 소|반환청구소송",
     "question": "보증금반환청구소송을 하려면 어떤 서류를 어느 법원에 내야 해요?"},
    {"label": "전세보증금반환보증 이행청구", "words": "반환보증|보증보험|이행청구|HUG", "must": "이행청구|보증이행",
     "question": "전세보증금반환보증 이행청구를 할 때 어떤 서류가 필요해요?"},
    {"label": "전세사기피해자 결정 신청", "words": "전세사기|피해자", "must": "전세사기피해자",
     "question": "전세사기피해자 결정을 신청할 때 어떤 서류가 필요해요?"},
]


# ===== 5. 비용과 집주인의 허락을 묻는 질문 알아보기 =====
ASKS_COST = re.compile(r"(비용|수수료|인지대|인지액|송달료)(?:[은이도]|이나)? ?(?:요)?\??$|(비용|수수료|인지대|인지액|송달료).*(얼마|어느 정도|드[나는]|들어|들까|알려)|얼마[^?]*(비용|수수료|들어|드나|들까)")
OTHER_COST = re.compile(r"누가|누구|청구|부담|보증금을|월세|돌려")  # 금액이 아니라 누가 내는지 등을 묻는 말
COURT = re.compile(r"등기|지급명령|조정|소송|재판|경매")  # 세입자가 법원에 신청하는 일
CONSENT = re.compile(r"허락|동의|승낙")


def find_cost_choice(question):
    """어떤 절차의 비용이 얼마인지 물으면 그 절차를 돌려준다. 절차를 말하지 않았으면 None."""
    if not ASKS_COST.search(question.strip()) or OTHER_COST.search(question):
        return None
    return next((choice for choice in DOCUMENT_CHOICES if re.search(choice["words"], question)), None)


def asks_consent(question):
    """법원에 신청하는 일에 집주인의 허락이 필요한지 물으면 True."""
    return bool(CONSENT.search(question) and COURT.search(question))


def needs_choice(question):
    """서류를 묻는데 어떤 절차인지 말하지 않았으면 True."""
    return bool(ASKS_DOCUMENTS.search(question)) and not PROCEDURE_WORDS.search(question)


def make_choices():
    """고를 수 있는 절차와, 고르면 다시 보낼 질문을 돌려준다."""
    return [{"label": c["label"], "question": c["question"]} for c in DOCUMENT_CHOICES]


def wants_whole(question):
    """"절차랑 서류를 다 알려 주세요"처럼 서류와 함께 전체 순서를 물으면 True."""
    return needs_choice(question) and bool(re.search(r"절차(랑|와|하고|도|,)|순서", question))


def complete_question(question, choice):
    """"소송 서류 뭐예요?"처럼 짧게 물으면 완전한 질문으로 바꾼다. 날짜나 금액을 물으면 그대로 둔다."""
    if re.search(r"언제|며칠|기한|기간|얼마|비용|인지", question):
        return question
    return choice["question"]


def is_other_form(paper, choice):
    """다른 절차의 신청서면 True. 예: 소송 서류를 물었는데 나온 '지급명령신청서'"""
    others = [c["words"] for c in DOCUMENT_CHOICES if c is not choice]
    return bool(re.search(rf"({'|'.join(others)})[가-힣 ]*신청서", paper)) and not re.search(choice["words"], paper)


# "되나요?"라고 물으면 서류보다 되는지 안 되는지가 먼저 궁금한 것이다.
# "되는지"를 물을 때, "꼭 해야 하는지"를 물을 때, "그럴 수도 있는지"를 물을 때 첫마디가 다르다.
ASKS_WHAT = re.compile(r"얼마|어떻|무엇|뭐|뭘|어디|언제(?!든)|누가|누구(?!나)|며칠|몇|왜|어떤|어느|무슨")
VERDICTS = [
    (re.compile(r"야 ?(하나요|해요|돼요|되나요|할까요|하는가요)|야만? .*수 있(나요|어요|을까요)|필요가? 있나요|[아어해여]야(만)? .*(나요|까요)"),
     {"해야 한다": "네, 해야 합니다.", "안 해도 된다": "아니요, 하지 않아도 됩니다."}),
    (re.compile(r"(수도 있|될 수 있)(나요|어요|을까요)"), {"그럴 수 있다": "네, 그럴 수 있습니다.", "그렇지 않다": "아니요, 그렇지 않습니다."}),
    (re.compile(r"(되나요|돼요|될까요|괜찮나요|괜찮아요|괜찮을까요|가능한가요|가능해요|수 있(나요|어요|을까요|는지))"),
     {"된다": "네, 됩니다.", "안 된다": "아니요, 안 됩니다."}),
]
DEPENDS = {"조건에 따라 다르다": "조건에 따라 다릅니다."}


ASKS_RESULT = re.compile(r"어떻게 (되|돼)|무슨 일이|어떤 일이")


def asks_result(question):
    """"~하면 어떻게 되나요?"처럼 결과를 묻는 질문이면 True."""
    return bool(ASKS_RESULT.search(question))


def choose_verdicts(question):
    """"되나요?", "해야 하나요?"처럼 묻는 질문이면 고를 수 있는 판정과 첫마디를 돌려준다. 아니면 빈 묶음."""
    last = re.split(r"[.!?] +", question.strip())[-1]  # 앞의 사정이 아니라 마지막에 묻는 말을 본다
    if ASKS_WHAT.search(last):
        return {}
    return next(({**words, **DEPENDS} for pattern, words in VERDICTS if pattern.search(last)), {})


def find_document_choice(question):
    """서류를 묻는 질문이면 어떤 절차인지 찾아 돌려준다. 없으면 None."""
    if ASKS_DOCUMENTS.search(question):
        for choice in DOCUMENT_CHOICES:
            if re.search(choice["words"], question):
                return choice
    return None
