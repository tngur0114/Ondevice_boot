"""같은 질문을 여러 번 풀어 몇 번 성공하는지 센다. AI의 답은 물을 때마다 조금씩 달라서 한 번만 보면 알 수 없다."""

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build_db
import evaluate
import rag

BASE_DIR = Path(__file__).resolve().parent
TIMES = 5  # 질문 하나를 푸는 횟수
VERDICT = re.compile(r"네, |아니요, |조건에 따라 다릅니다")
CHUNKS = [doc.page_content.replace('"', "“") for doc in build_db.load_chunks()]


# ===== 1. 답 하나 검사하기 =====
# 정답은 여기서만 쓴다. 답하는 함수에는 질문만 넘긴다.
def find_quotes(result):
    """답변에 그대로 보여준 자료 원문을 모두 꺼낸다."""
    text = json.dumps(result["answer"], ensure_ascii=False).replace('\\"', "“")
    return re.findall(r"자료 원문: “(.*?)“ ?\[", text)


def is_whole_sentence(quote):
    """원문이 자료에 글자 그대로 있고, 문장 처음부터 끝까지면 True."""
    for text in CHUNKS:
        at = text.find(quote)
        if at < 0:
            continue
        before, after = text[:at].rstrip(" "), text[at + len(quote):]
        starts = re.search(r"(^|\n|[.)>]|[①-⑳ㆍ√※○□-]|\d\.)$", before) is not None
        ends = re.search(r"다(\([^()]*(\([^()]*\))?[^()]*\))?\.?$", quote)
        return starts and bool(ends) and re.match(r"\.|\s|$|<|\[", after) is not None and quote.count("(") == quote.count(")")
    return False


def check(row, text, first, quotes):
    """답 하나를 정답의 말과 비교해 검사 이름마다 True/False를 돌려준다."""
    found = {"첫 줄": bool(re.search(row["첫 줄에 있어야 할 말"], first)), "내용": bool(re.search(row["답 어딘가에 있어야 할 말"], text))}
    if row["보는 것"] in ("되는지", "꼭"):
        found["된다/안 된다 먼저"] = bool(VERDICT.match(first))
    if quotes:
        found["원문"] = all(map(is_whole_sentence, quotes))
    return found


# ===== 2. 여러 번 풀기 =====
def solve(row):
    """질문 하나를 한 번 풀고 검사한다."""
    result = rag.ask(row["질문"])
    answer = result["answer"] or {}
    boxes = [answer] + answer.get("steps", [])
    return {"번호": row["번호"], "종류": result["steps"]["kind"], "시간": result["timing"]["total"],
            "첫 줄": answer.get("summary", result["message"]), "주의": [line for box in boxes for line in box.get("caution", [])],
            "원문": find_quotes(result), "글": evaluate.to_text(result)}


def main():
    """묶음(마, 바, 사, 아, 자)을 TIMES번씩 풀어 성공 횟수를 보여주고, 모든 답을 파일에 남긴다. 파일이 있으면 풀지 않고 다시 세기만 한다."""
    group, path = sys.argv[1], Path(sys.argv[2])
    rows = [row for row in evaluate.read_csv(BASE_DIR / "repeat_questions.csv") if re.match(group, row["번호"])]
    if not path.exists():
        with ThreadPoolExecutor(6) as pool:
            solved = list(pool.map(solve, [row for row in rows for _ in range(TIMES)]))
        path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in solved), encoding="utf-8")
    solved = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        mine = [check(row, item["글"], item["첫 줄"], item["원문"]) for item in solved if item["번호"] == row["번호"]]
        names = dict.fromkeys(name for item in mine for name in item)
        counts = [f"{name} {sum(m[name] for m in mine if name in m)}/{sum(name in m for m in mine)}" for name in names]
        print(row["번호"], row["질문"], "|", " · ".join(counts))


if __name__ == "__main__":
    main()
