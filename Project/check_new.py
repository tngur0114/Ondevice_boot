"""25문제에 없는 새 질문으로 답변을 시험한다. new_questions.csv(답변)와 kind_questions.csv(질문 나누기)를 쓴다."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import evaluate
import rag

BASE_DIR = Path(__file__).resolve().parent


# ===== 1. 질문 나누기 시험 =====
# 전체 절차를 묻는지, 한 가지를 묻는지 바르게 나누는지 코드로 센다.
def check_kinds():
    """질문마다 나눈 종류가 정답과 같은지 보고, 틀린 것만 보여준다."""
    rows = evaluate.read_csv(BASE_DIR / "kind_questions.csv")
    with ThreadPoolExecutor(6) as pool:
        kinds = list(pool.map(lambda row: rag.classify(row["질문"]), rows))
    wrong = [f"{row['질문']} (정답 {row['종류']}, 나눈 종류 {kind})" for row, kind in zip(rows, kinds) if kind != row["종류"]]
    print(f"질문 나누기 {len(rows) - len(wrong)}/{len(rows)}")
    print("\n".join(f"  틀림: {line}" for line in wrong))


# ===== 2. 답변 시험 =====
# 문장이 맞는지는 사람이 정답과 비교해야 하므로, 질문과 정답과 답을 나란히 보여준다.
def solve(row):
    """질문 하나에 답한다. 정답은 답하는 함수에 넘기지 않는다."""
    result = rag.ask(row["질문"])
    return {**row, "종류": result["steps"]["kind"], "답": evaluate.to_text(result), "시간(초)": round(result["timing"]["total"], 1),
            "근거": " ".join(source["id"] for source in result["sources"])}


def check_answers(group):
    """묶음(가, 나) 하나를 모두 풀고 결과를 돌려준다."""
    rows = [row for row in evaluate.read_csv(BASE_DIR / "new_questions.csv") if row["번호"].startswith(group)]
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(solve, rows))


def main():
    """kinds, 가, 나 중 고른 시험을 실행한다."""
    for name in sys.argv[1:] or ["kinds"]:
        if name == "kinds":
            check_kinds()
            continue
        for row in check_answers(name):
            print(f"\n## {row['번호']} [{row['보는 것']}] {row['질문']}\n정답: {row['정답']}\n종류: {row['종류']} · {row['시간(초)']}초 · {row['근거']}\n{row['답']}")


if __name__ == "__main__":
    main()
