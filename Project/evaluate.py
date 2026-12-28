"""25문제로 채점하고 속도를 재고 비교한다. 결과는 results/에 저장한다."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import local_models
import npu
import rag

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RESULT_DIR = BASE_DIR / "results"
GOAL = (18, 5)  # 목표: 지정 근거 18/20, 근거 없음 5/5

# ===== 1. 비교할 방법 정하기 =====
# 답변을 만드는 모델만 바꾼다. 질문, 검색, Rerank, 질문의 종류 나누기(EXAONE)는 모두 같게 한다.
# 생각을 하는 모델은 생각에도 토큰을 쓰므로 한도를 똑같이 4096으로 늘린다.
WAYS = {
    "기본": lambda: npu.make_llm(),
    "생각하기켬": lambda: npu.make_llm(thinking=True),
    "gpt-oss": lambda: npu.make_llm(npu.COMPARE_MODEL, max_tokens=npu.MAX_TOKENS_THINKING),
    "RAG없음": lambda: npu.make_llm(),
    "고친후": lambda: npu.make_llm(),  # 원인 5가지를 고친 코드로 한 번만 다시 푼 것. "기본"은 고치기 전의 첫 답이다
    "최종": lambda: npu.make_llm(),  # 답변 고치기를 모두 끝낸 마지막 코드로 한 번만 푼 것
    "비상용": lambda: npu.make_llm(),  # 임베딩과 Reranker를 이 컴퓨터의 작은 모델로 바꾸고 한 번만 푼 것. 답변 모델은 같다
}
NO_RAG_PROMPT = """당신은 전세보증금을 돌려받는 절차를 안내하는 도우미입니다. 아래 질문에 쉬운 한국어로 답하세요.
- 첫 줄에 질문에 바로 답하는 한 문장을 쓰고, 필요하면 그 아래에 할 일과 주의를 짧게 쓰세요.
- 전세보증금 반환 절차와 관계없거나 알 수 없는 질문이면 정확히 "근거를 찾지 못했습니다"라고만 쓰세요.

질문: """


# ===== 2. 25문제 풀기 =====
# 문제 파일(test_core.csv)에는 질문만 있다. 정답 파일은 답을 모두 저장한 다음에 연다.
def read_csv(path):
    """CSV 파일을 읽어 줄마다 사전으로 돌려준다."""
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def to_text(result):
    """답변을 사람이 읽을 글로 바꾼다."""
    answer = result["answer"]
    if answer is None:
        return result["message"]

    def cards(box):
        return [f"<{title}>\n" + "\n".join(f"- {line}" for line in box[name]) for title, name in rag.CARDS if box.get(name)]

    parts = [answer.get("summary", "")]
    for number, step in enumerate(answer.get("steps", []), start=1):
        parts += [f"{number}단계. {step['title']}" + (f"\n언제: {step['when']}" if step.get("when") else "")] + cards(step)
    return "\n".join(parts + cards(answer))


def solve_with_rag(question, llm):
    """RAG로 답하고, 채점과 원인 찾기에 필요한 값을 모은다."""
    result = rag.ask(question, llm=llm)
    searches = result["steps"]["searches"]
    return {
        "abstain": result["abstain"], "citations": [s["id"] for s in result["sources"]], "text": to_text(result),
        "kind": result["steps"]["kind"], "timing": result["timing"],
        "candidates": [doc.metadata["id"] for s in searches for doc, _ in s["candidates"]],
        "selected": [[doc.metadata["id"], round(score, 4)] for s in searches for doc, score in s["selected"]],
    }


def solve_without_rag(question, llm):
    """자료를 찾지 않고 모델이 아는 것만으로 답한다."""
    speed = npu.generate_with_timing(llm, NO_RAG_PROMPT + question)
    timing = {"search": None, "rerank": None, "answer": speed["answer_time"], "ttft": speed["ttft"],
              "total": speed["answer_time"], "tokens_per_second": speed["tokens_per_second"]}
    return {"abstain": rag.NOT_FOUND in speed["answer"], "citations": [], "text": speed["answer"], "kind": None,
            "timing": timing, "candidates": [], "selected": []}


def solve_all(way):
    """25문제를 한 문제씩 푼다. 이미 푼 결과가 있으면 다시 풀지 않아서 첫 점수가 그대로 남는다."""
    path = RESULT_DIR / f"답변_{way}.jsonl"
    if path.exists():
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    llm, solve = WAYS[way](), solve_without_rag if way == "RAG없음" else solve_with_rag
    if way == "비상용":
        local_models.stay_on_backup()
    rag.prepare()  # 서버를 켰을 때처럼 정해진 검색어의 점수를 미리 매겨 둔다
    rows = []
    for item in read_csv(DATA_DIR / "test_core.csv"):
        try:
            row = solve(item["question"], llm)
        except Exception as error:  # 오류도 결과다. 다시 풀지 않고 그대로 적는다
            row = {"abstain": False, "citations": [], "text": f"(오류로 답하지 못함: {type(error).__name__})", "kind": "오류",
                   "timing": {}, "candidates": [], "selected": []}
        rows.append({"id": item["id"], "question": item["question"], **row})
        print(way, item["id"], row["kind"], round(row["timing"].get("total", 0), 1), "초", flush=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    return rows


# ===== 3. 채점하기 =====
# 받은 자료의 score.py를 그대로 쓴다. 인용한 청크 번호와 "근거 없음" 여부만 본다. 문장이 맞는지는 사람이 본다.
def score(way):
    """score.py의 결과를 (맞은 근거 수, 맞은 근거 없음 수, 틀린 문제 번호)로 돌려준다."""
    solve_all(way)
    done = subprocess.run([sys.executable, "-B", str(DATA_DIR / "score.py"), str(RESULT_DIR / f"답변_{way}.jsonl"), "--core"],
                          capture_output=True, text=True, encoding="utf-8", env={"PYTHONIOENCODING": "utf-8"}, check=True)
    lines = done.stdout.splitlines()
    wrong = [line.split()[2] for line in lines if line.startswith("확인 필요")]
    last = lines[-1].replace(",", "").split()  # 지정 근거 포함 a/20 근거 없음 처리 b/5
    return int(last[3].split("/")[0]), int(last[-1].split("/")[0]), wrong


def find_cause(row, gold):
    """틀린 문제에서 필요한 근거가 어느 단계에서 빠졌는지 찾는다."""
    groups = json.loads(gold["accepted_sets"])
    if not groups:
        return "답하지 말아야 하는데 답함"
    if row["kind"] == "오류":
        return "오류로 답하지 못함"
    if row["kind"] == "전체":  # 이 문제들은 모두 한 가지를 묻는데, 전체 절차를 묻는 것으로 보고 다른 길로 답했다
        return "질문 나누기: 한 가지를 묻는 질문을 '전체 절차'로 잘못 봄"
    selected = {name for name, _ in row["selected"]}
    if not any(set(g) <= set(row["candidates"]) for g in groups):
        return "검색: 필요한 근거가 후보 20개에 없음"
    if not any(set(g) <= selected for g in groups):
        return "Rerank: 후보에는 있었지만 고른 것에 들지 못함"
    if row["abstain"]:
        return "답변: 필요한 근거를 골랐지만 '근거 없음'으로 처리함"
    return "답변: 필요한 근거를 골랐지만 인용하지 않음"


def explain_wrong(way):
    """틀린 문제마다 원인과 필요한 근거, 실제로 쓴 근거를 돌려준다."""
    rows = {row["id"]: row for row in solve_all(way)}
    golds = {gold["id"]: gold for gold in read_csv(DATA_DIR / "answers_core.csv")}
    return [{"번호": i, "질문": rows[i]["question"], "원인": find_cause(rows[i], golds[i]),
             "인정하는 근거": golds[i]["accepted_ids"] or "없음", "고른 근거": rows[i]["selected"],
             "인용한 근거": rows[i]["citations"]} for i in score(way)[2]]


# ===== 4. 속도 정리하기 =====
# 답변을 만들지 않은 문제(근거 없음)는 답변 시간, TTFT, 초당 토큰 수가 없으므로 그 칸의 계산에서 뺀다.
SPEEDS = {"검색(초)": "search", "Rerank(초)": "rerank", "답변(초)": "answer", "TTFT(초)": "ttft",
          "전체(초)": "total", "초당 토큰 수": "tokens_per_second"}


def summarize_speed(rows):
    """속도 6가지의 평균과 최댓값, 잰 문제 수를 돌려준다."""
    table = {}
    for label, name in SPEEDS.items():
        values = [r["timing"].get(name) for r in rows if name != "answer" or r["timing"].get("ttft") is not None]
        values = [v for v in values if v is not None]
        table[label] = (sum(values) / len(values), max(values), len(values)) if values else None
    return table


def save_table(name, rows):
    """표를 results/에 CSV로 저장한다."""
    with open(RESULT_DIR / name, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def save_speed(ways):
    """방법마다 25문제와 근거가 있는 20문제(Q01~Q20)의 속도를 나눠 저장한다."""
    table = []
    for way in ways:
        rows = solve_all(way)
        for group, part in (("25문제", rows), ("근거가 있는 20문제", rows[:20])):
            for label, value in summarize_speed(part).items():
                if value:
                    table.append({"방법": way, "묶음": group, "항목": label, "평균": round(value[0], 2),
                                  "최댓값": round(value[1], 2), "잰 문제 수": value[2]})
    save_table("속도.csv", table)
    return table


# ===== 5. 비교표 만들기 =====
def compare(ways, name):
    """방법마다 점수와 속도를 한 줄로 만들어 저장한다. 속도는 '평균 / 최댓값'이다."""
    table = []
    for way in ways:
        found, refused, wrong = score(way)
        line = {"방법": way, "지정 근거(20)": found if way != "RAG없음" else "해당 없음", "근거 없음(5)": refused,
                "틀린 문제": " ".join(wrong) if way != "RAG없음" else " ".join(w for w in wrong if w > "Q20")}
        for label, value in summarize_speed(solve_all(way)).items():
            line[label] = f"{value[0]:.2f} / {value[1]:.2f}" if value else "-"
        table.append(line)
    save_table(name, table)
    return table


def show(rows):
    """표를 줄마다 보여준다."""
    for row in rows:
        print(" | ".join(f"{name}: {value}" for name, value in row.items()))


# ===== 6. 오류확인표 만들고 세기 =====
# 문장이 맞는지는 사람이 정답과 비교해 표시한다. O는 맞음, X는 틀림, ?는 모르겠음이다.
MARK_FILE = RESULT_DIR / "오류확인표.csv"
MARKS = {"RAG 있음": "RAG 있음 표시", "RAG 없음": "RAG 없음 표시"}


def make_mark_table():
    """질문, 정답, 두 답을 나란히 놓은 표를 만든다. 이미 있으면 표시를 지키려고 그대로 둔다."""
    if not MARK_FILE.exists():
        with_rag, without = solve_all("기본"), solve_all("RAG없음")
        golds = read_csv(DATA_DIR / "answers_core.csv")
        save_table(MARK_FILE.name, [
            {"번호": a["id"], "질문": a["question"], "정답": g["expected"], "RAG 있음 답": a["text"], "RAG 있음 표시": "",
             "RAG 없음 답": b["text"], "RAG 없음 표시": ""} for a, b, g in zip(with_rag, without, golds)])
    return read_csv(MARK_FILE)


def count_marks():
    """표시한 O, X, ?와 아직 비어 있는 칸을 센다."""
    rows = make_mark_table()
    table = []
    for way, column in MARKS.items():
        marks = [row[column].strip().upper() for row in rows]
        table.append({"방법": way, "맞음(O)": marks.count("O"), "오류(X)": marks.count("X"), "모르겠음(?)": marks.count("?"),
                      "아직 표시 안 함": sum(m not in ("O", "X", "?") for m in marks),
                      "틀린 문제": " ".join(r["번호"] for r, m in zip(rows, marks) if m == "X")})
    save_table("비교_RAG오류수.csv", table)
    return table


# ===== 7. 터미널에서 실행하기 =====
def main():
    """score, thinking, models, rag, after, final, fallback, count 중 하나를 실행한다."""
    command = sys.argv[1] if len(sys.argv) > 1 else "score"
    if command == "score":
        found, refused, wrong = score("기본")
        print(f"지정 근거 포함 {found}/20, 근거 없음 처리 {refused}/5 (목표 {GOAL[0]}/20, {GOAL[1]}/5)")
        show(explain_wrong("기본"))
        show(save_speed(["기본"]))
    elif command == "thinking":
        show(compare(["기본", "생각하기켬"], "비교_생각하기.csv"))
    elif command == "models":
        show(compare(["기본", "gpt-oss"], "비교_모델.csv"))
    elif command == "rag":
        show(compare(["기본", "RAG없음"], "비교_RAG.csv"))
        make_mark_table()
        show(save_speed(list(WAYS)))
    elif command == "after":
        show(compare(["기본", "고친후"], "비교_고치기전후.csv"))
        show(explain_wrong("고친후"))
    elif command == "final":
        show(compare(["기본", "고친후", "최종"], "비교_최종.csv"))
        show(explain_wrong("최종"))
    elif command == "fallback":
        show(compare(["최종", "비상용"], "비교_비상용.csv"))
        show(explain_wrong("비상용"))
    elif command == "count":
        show(count_marks())


if __name__ == "__main__":
    main()
