"""어려운 법률 용어를 답변에서 처음 나올 때 괄호로 짧게 풀어 준다."""

import re

# ===== 1. 용어 풀이 =====
# AI가 풀이하면 답할 때마다 뜻이 달라질 수 있어서, 정해 둔 풀이를 코드로 붙인다.
# 법의 정확한 정의가 아니라 이해를 돕는 짧은 설명이다. 위의 3개는 뒤의 주석에 적은 청크의 내용을 바탕으로 썼다.
TERMS = {
    "대항력": "집주인이 바뀌어도 세입자의 권리를 주장할 수 있는 힘",  # H3
    "우선변제권": "집이 경매될 때 순위가 뒤인 사람들보다 먼저 보증금을 받을 권리",  # H3_2
    "집행권원": "확정판결처럼 강제집행을 할 수 있게 해 주는 근거",  # EASY31, ENDH6
    # ----- 아래 9개는 자료(chunks.jsonl)에 뜻이 없다 -----
    # 자료를 근거로 한 풀이가 아니라 일반적인 뜻이다. 그대로 두기로 사용자가 정했다. (2026-12-27)
    # 법을 잘 아는 사람의 확인은 아직 받지 않았다. docs/API.md에도 같은 내용을 적어 두었다.
    "소명": "사실이 그렇다고 볼 만한 자료를 내는 것",
    "확정판결": "더 이상 다툴 수 없게 된 판결",
    "소장": "소송을 시작하려고 법원에 내는 서류",
    "송달": "법원이 서류를 보내 전달하는 것",
    "보정": "틀리거나 빠진 것을 고쳐 내는 것",
    "각하": "요건이 맞지 않아 내용을 따지지 않고 끝내는 것",
    "취하": "신청을 거두어들이는 것",
    "양수인": "집을 넘겨받은 사람",
    "환가대금": "집을 팔아 마련한 돈",
}
# 앞에 한글이 붙으면 다른 낱말(최우선변제권 등)일 수 있고, 뒤에 괄호가 있으면 이미 풀이가 있는 것이다.
PATTERN = re.compile(rf"(?<![가-힣])({'|'.join(TERMS)})(?!\()")


# ===== 2. 풀이 붙이기 =====
# 화면에 보이는 순서대로 읽으면서, 아직 풀이하지 않은 용어에만 붙인다.
ORDER = ["summary", "order_reasons", "steps", "when", "todo", "reasons", "caution", "tips", "documents", "documents_if"]


def explain(content, seen):
    """글, 목록, 답변 묶음을 차례로 읽어 처음 나온 용어에 풀이를 붙인다. seen에는 풀이한 용어가 쌓인다."""
    if isinstance(content, str) and "자료 원문: " in content:
        return content  # 그대로 옮긴 문장에는 풀이를 끼워 넣지 않는다
    if isinstance(content, str):
        return PATTERN.sub(lambda found: add_meaning(found.group(1), seen), content)
    if isinstance(content, list):
        return [explain(item, seen) for item in content]
    new = {name: explain(content[name], seen) for name in ORDER if name in content}
    return {**content, **new}


def add_meaning(term, seen):
    """처음 나온 용어면 풀이를 붙이고, 아니면 그대로 돌려준다."""
    if term in seen:
        return term
    seen.add(term)
    return f"{term}({TERMS[term]})"
