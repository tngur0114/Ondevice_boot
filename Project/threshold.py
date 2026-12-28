"""'근거 없음'의 기준값을 정하기 위해 질문마다 관련도 점수를 잰다. 평가 25문제는 쓰지 않는다."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor

import build_db
import local_models
import rag

QUESTIONS_FILE = build_db.BASE_DIR / "threshold_questions.csv"
LOCAL_RESULT_FILE = build_db.BASE_DIR / "results" / "관련도점수_비상용.csv"
RESULT_FILE = build_db.BASE_DIR / "results" / "관련도점수.csv"

# 상황을 넣으면 점수가 달라지는지 보기 위한 가짜 상황이다.
SAMPLE_SITUATION = {
    "notified_2months_before": True, "landlord_reachable": False, "still_living": True,
    "end_date": "2026-11-30", "deposit": 230000000,
}


# ===== 1. 점수 재기 =====
# 가장 관련 있는 청크(1위)의 점수를 본다. 1위도 관련이 없다면 자료에 답이 없다고 볼 수 있다.
def top_score(question, situation, score_query):
    """검색은 질문과 상황으로 하고, score_query로 매긴 1위 점수를 돌려준다."""
    candidates = rag.retrieve(rag.build_query(question, situation))
    return rag.rerank(score_query, candidates)[0][1]


# ===== 2. 질문 하나 확인하기 =====
# 점수와 함께, 답변 모델이 스스로 '근거 없음'이라고 판단했는지도 본다.
def check_question(row):
    """질문 하나의 점수 3가지와 답변 모델의 판단 2가지를 잰다."""
    question = row["질문"]
    with_situation = rag.build_query(question, SAMPLE_SITUATION)
    return {
        **row,
        "점수_상황없음": round(top_score(question, None, question), 4),
        "점수_상황있음": round(top_score(question, SAMPLE_SITUATION, with_situation), 4),
        "점수_상황있음_질문만채점": round(top_score(question, SAMPLE_SITUATION, question), 4),
        "모델판단_상황없음": "근거 없음" if rag.ask(question)["abstain"] else "답함",
        "모델판단_상황있음": "근거 없음" if rag.ask(question, SAMPLE_SITUATION)["abstain"] else "답함",
    }


# 비상용 Reranker는 점수의 크기가 달라서 기준을 따로 정해야 한다. 기준을 0으로 두고 점수와 답변 모델의 판단을 함께 잰다.
def check_local(row):
    """질문 하나를 비상용 모델로만 답하고, 상황이 없을 때와 있을 때의 1위 점수와 판단을 잰다."""
    line = dict(row)
    for name, situation in (("상황없음", None), ("상황있음", SAMPLE_SITUATION)):
        result = rag.ask(row["질문"], situation)
        searches = result["steps"]["searches"]
        line[f"점수_{name}"] = round(max(s["selected"][0][1] for s in searches), 4) if searches else ""
        line[f"모델판단_{name}"] = "근거 없음" if result["abstain"] else "답함"
    return line


def use_local_only():
    """비상용 모델만 쓰게 하고 기준을 0으로 둔다."""
    local_models.stay_on_backup()
    rag.LOCAL_MIN_SCORES.update(dict.fromkeys(rag.LOCAL_MIN_SCORES, 0))


# ===== 3. 점수표 만들기 =====
# 결과를 파일로 남겨서 기준값을 왜 그렇게 정했는지 나중에도 볼 수 있게 한다.
def main():
    """모든 질문을 확인하고 점수가 높은 순서로 저장하고 출력한다."""
    with QUESTIONS_FILE.open(encoding="utf-8") as file:
        questions = list(csv.DictReader(file))
    local = sys.argv[1:] == ["local"]  # 'python threshold.py local'이면 비상용 모델의 점수를 잰다
    if local:
        use_local_only()
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(check_local if local else check_question, questions))
    rows.sort(key=lambda r: (r["자료"], -r["점수_상황없음"]))
    with (LOCAL_RESULT_FILE if local else RESULT_FILE).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(" | ".join(rows[0].keys()))
    for row in rows:
        print(" | ".join(str(v) for v in row.values()))


if __name__ == "__main__":
    main()
