"""답에 적힌 권리와 할 일이 누구 것인지 근거 문장과 비교하고, 다르면 바로잡는다."""

import re

# ===== 1. 사람 이름 맞추기 =====
# 자료마다 같은 사람을 다르게 부른다. 지급명령에서는 세입자가 채권자이고 집주인이 채무자다. 한 이름으로 맞춰야 비교할 수 있다.
PEOPLE = {
    "임차인": "임차인|세입자|채권자|신청인",
    "임대인": "임대인|집주인|채무자|피신청인",
    "법원": "법원사무관|법원|조정담당판사|판사|등기관",
    "양수인": "양수인",
}
NAMES = "|".join(sorted("|".join(PEOPLE.values()).split("|"), key=len, reverse=True))
SUBJECT = re.compile(rf"(?<![가-힣])((?:{NAMES})(?:등| 등)?(?:과|와|이나|나| 또는| 및) ?)?({NAMES})(?:등| 등)?([은는도이가])(?=[ ,])")
RECEIVER = re.compile(rf"(?<![가-힣])({NAMES})(?:에게|한테|께)(?=[ ,])")


def who(name):
    """이름을 임차인, 임대인, 법원, 양수인 중 하나로 맞춘다."""
    return next(person for person, names in PEOPLE.items() if name in names.split("|"))


# ===== 2. "누가 무엇을 한다" 뽑기 =====
# "임차인은 주택의 인도를 거절할 수 있다" → (임차인, 인도, 거절)
# 낱말만 비교하면 "인도를 거절"과 "지급을 거절"을 구별하지 못해서, 목적어와 하는 일을 짝으로 본다.
OBJECT = re.compile(r"([가-힣]*[가-힣]{2})[을를] ((?:[가-힣]+(?:에게|한테|께|까지|으로|로|에|히|게) ,?)*)([가-힣]+)")
DOING = re.compile(r"(?<![가-힣])([가-힣]*[가-힣]{2})(?:하[여고며면는지거기]|한|할|합니다|해야|했)")
SAME = {"돌려받": "반환받", "돌려주": "반환하", "돌려줄": "반환하", "돌려준": "반환하", "넘겨주": "인도하", "넘겨줄": "인도하", "비워주": "인도하"}
INNER_END = re.compile(r"(?:때|경우|후|뒤|날|[가-힣]면|[가-힣]도|는데|지만|[으하되지이]며|[하있없되지]고)(?:부터|까지|에는|에도|에|는)?(?=[ ,])")
SENTENCE_END = re.compile(r"[다요음함]\.(?=\s|$)|\n| - |ㆍ")


DEPENDENT = re.compile(r"[가-힣]*\s?(?:날|때|경우|후|뒤|적|바|[가-힣]*면)")  # "통지를 받은 날부터"처럼 뒷말을 꾸미는 부분
TWO_SIDES = ("임차인", "임대인")  # 이 둘을 바꿔 쓴 것만 바로잡는다
NOT_ACTION = {"관할"}  # 사람이 하는 일이 아니다


def name_action(word):
    """하는 일을 짧은 이름으로 바꾼다. "반환받을"과 "반환할"은 서로 반대이므로 구별한다."""
    for easy, legal in SAME.items():
        if word.startswith(easy):
            word = legal
    if word[0] == "받":
        return "받"
    if word[0] in "하한할합해했":
        return "하"
    return word[:2] + ("받" if word[2:3] == "받" else "")


def name_thing(word):
    """목적어를 짧은 이름으로 바꾼다. "이의신청"은 집주인이 하는 일이라 다른 신청과 구별한다."""
    return "이의신청" if word.endswith("이의신청") else word[-2:]


def find_actions(text, source=False):
    """글에서 (하는 사람, 받는 사람, 무엇을, 한다, 위치) 목록을 뽑는다. 누구인지 모르면 None이다. 자료를 읽을 때는 source를 True로 한다."""
    events = [(m.start(), 1, m) for m in SUBJECT.finditer(text)] + [(m.end(), 0, None) for m in INNER_END.finditer(text)]
    events += [(m.end(), 2, None) for m in SENTENCE_END.finditer(text)]
    events += [(m.start(), 3, m) for m in OBJECT.finditer(text)] + [(m.start(), 4, m) for m in DOING.finditer(text)]
    topic = inner = None  # "~은"은 문장 끝까지, "~이"는 그 토막이 끝날 때까지 이어진다
    found = []
    for at, kind, m in sorted(events, key=lambda e: e[:2]):
        if kind == 2:
            topic = inner = None
        elif kind == 0:
            inner = None
        elif kind == 1:
            person = None if m.group(1) else who(m.group(2))  # "임대인과 임차인은"이면 한 사람으로 정할 수 없다
            if m.group(3) in "이가":
                inner = person
            else:
                topic, inner = person, None
        elif kind == 3:
            receiver = RECEIVER.search(m.group(2) or "")
            before = RECEIVER.search(text[max(0, at - 12):at]) if not receiver else None
            to = receiver or before
            # "임차인은 ..., 그 통지를 받은 날부터"에서 통지를 받은 사람은 임차인이 아닐 수 있다. 이런 부분은 "~이"로 밝힌 사람만 믿는다
            person = inner or (None if not source and DEPENDENT.match(text, m.end() - 1) else topic)
            if m.group(3)[:2] not in NOT_ACTION:
                found.append((person, who(to.group(1)) if to else None, name_thing(m.group(1)), name_action(m.group(3)), at))
        elif not re.search(r"[을를] $", text[max(0, m.start() - 2):m.start()]):
            found.append((inner or topic, None, name_thing(m.group(1)), "하", at))
    return found


# ===== 3. 근거와 비교하기 =====
def cut_words(text):
    """글을 두 글자씩 자른다. 조사가 달라도 같은 말인지 비교하기 위해서다."""
    return {word[i:i + 2] for word in re.findall(r"[가-힣]+", text) for i in range(len(word) - 1)}


def find_owners(action, docs, role):
    """근거에서 같은 일을 하는(role 0) 사람이나 받는(role 1) 사람을 모두 찾아 {사람: 그 문장}으로 돌려준다."""
    owners = {}
    for doc in docs:
        text = doc.page_content
        for item in find_actions(text, source=True):
            if item[2:4] == action:
                start = max((m.end() for m in SENTENCE_END.finditer(text, 0, item[4])), default=0)
                end = SENTENCE_END.search(text, item[4])
                owners.setdefault(item[role], text[start:end.start() + 1 if end else len(text)].strip())
    return owners


def find_mistakes(body, docs):
    """임차인과 임대인을 근거와 반대로 적은 곳을 (틀린 사람, 맞는 사람, 무엇을, 한다, 위치, 근거 문장)으로 돌려준다."""
    mistakes = []
    for item in find_actions(body):
        for role in (0, 1):
            person = item[role]
            if person not in TWO_SIDES:
                continue
            other = TWO_SIDES[person == "임차인"]
            owners = find_owners(item[2:4], docs, role)
            # 근거에 그 사람도 나오면 틀렸다고 하지 않는다. 받는 사람은 적지 않을 때가 많아서, 적히지 않은 문장이 있어도 넘어간다
            if person in owners or other not in owners or set(owners) - {other, None} or (role == 1 and None in owners):
                continue
            words = cut_words(body[max(0, item[4] - 25):item[4] + 15])
            if len(words & cut_words(owners[other])) / len(words) >= 0.4:  # 같은 일을 말하는 문장이어야 한다
                mistakes.append((person, other, *item[2:], owners[other]))
    return mistakes


# ===== 4. 바로잡기 =====
# 이름만 바꾼 문장이 같은 답에 이미 있으면 그 토막을 지운다. 바꿔도 근거와 맞지 않으면 빈 글자를 돌려주고, 부르는 쪽에서 원문을 쓴다.
JOIN = re.compile(r"(?<=[고며]), |(?<=지만), |(?<=[다요]\.) ")
FINISH = [(r"있(고|으며|지만)$", "있습니다"), (r"없(고|으며|지만)$", "없습니다"), (r"하(고|며|지만)$", "합니다"), (r"되(고|며|지만)$", "됩니다"), (r"지(고|며|지만)$", "집니다")]


def finish(text):
    """"~할 수 있고"로 끝난 토막을 "~할 수 있습니다"로 맺는다. 맺을 수 없으면 빈 글자."""
    text = text.rstrip(" ,.")
    if re.search(r"[다요]$", text):
        return text
    return next((re.sub(end, new, text) for end, new in FINISH if re.search(end, text)), "")


def swap(text):
    """임차인과 임대인을 서로 바꾼다. 바꾼 이름은 받침이 있어서 "채무자가"의 "가"는 "이"로 고친다."""
    names = {name: TWO_SIDES[who(name) == "임차인"] for name in NAMES.split("|") if who(name) in TWO_SIDES}
    pattern = "|".join(sorted(names, key=len, reverse=True))
    particles = {"가": "이", "는": "은", "를": "을", "와": "과"}
    return re.sub(rf"(?<![가-힣])({pattern})([가-힣]{{0,3}})(?=[ ,])", lambda m: names[m.group(1)] + particles.get(m.group(2), m.group(2)), text)


def correct(body, docs):
    """(바로잡은 글, 근거 문장)을 돌려준다. 틀린 곳이 없으면 글을 그대로, 바로잡지 못하면 빈 글자와 근거 문장을 돌려준다."""
    plain = re.sub(r"\([^()]*\)", lambda m: " " * len(m.group()), body)  # 괄호 안의 용어 풀이는 보지 않는다
    mistakes = find_mistakes(plain, docs)
    if not mistakes:
        return body, ""
    cuts = [0] + [m.end() for m in JOIN.finditer(body)] + [len(body)]
    parts = [body[a:b] for a, b in zip(cuts, cuts[1:])]
    wrong = {next(i for i, end in enumerate(cuts[1:]) if at < end) for *_, at, _ in mistakes}
    said = {item[:1] + item[2:4] for i, part in enumerate(parts) if i not in wrong for item in find_actions(part)}
    kept = []
    for i, part in enumerate(parts):
        if i in wrong:
            part = swap(part)
            if any(item[0] and item[:1] + item[2:4] in said for item in find_actions(part)):
                continue  # 이미 맞게 적은 말이 있다
        kept.append(part)
    fixed = "".join(kept)
    fixed = finish(fixed) if len(kept) < len(parts) else fixed
    if not fixed or find_mistakes(fixed, docs):
        return "", mistakes[0][-1]
    return fixed, mistakes[0][-1]
