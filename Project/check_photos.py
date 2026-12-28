"""가짜 사진 8장을 읽고 정답과 비교한다. 결과는 results/사진읽기.csv에 저장한다."""

import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import vision

BASE_DIR = Path(__file__).resolve().parent
PHOTOS = sorted((BASE_DIR / "test_images").glob("*.jpg"))


# ===== 1. 사진 읽기 =====
# 정답을 열기 전에 사진부터 모두 읽는다. 모델에는 사진만 보내고 정답과 파일 이름은 보내지 않는다.
def read_all():
    """사진을 두 장씩 동시에 읽는다."""
    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(lambda path: vision.read_photo(path.read_bytes()), PHOTOS))


# ===== 2. 정답과 비교하기 =====
# 정답이 null이면 "확인 필요"라고 해야 맞은 것이다.
def simple_rights(rights, mine):
    """권리 목록을 비교하기 좋은 모양으로 바꾼다."""
    names = ("kind", "amount", "holder", "date", "erased_date") if mine else ("종류", "채권최고액", "근저당권자", "접수일", "말소일")
    return [tuple(r.get(name) for name in names) for r in rights]


def list_checks(result, answer):
    """사진 하나의 (항목, 읽은 값, 정답) 목록을 만든다."""
    fields = {f["name"]: f["value"] if f["status"] == vision.READ else None for f in result["fields"]}
    checks = [("서류 종류", result["document"], answer["서류"].replace("등본", "")),
              ("집주인", fields["landlord_name"], answer["집주인"])]
    if result["document"] == "계약서":
        terms = [t["text"] for t in result["special_terms"]]
        return checks + [("만기일", fields["end_date"], answer["만기일"]), ("보증금", fields["deposit"], answer["보증금"]),
                         ("특약사항", terms, answer["특약사항"])]
    return checks + [("지금 있는 권리", simple_rights(result["current_rights"], True), simple_rights(answer["현재_권리관계"], False)),
                     ("지워진 권리", simple_rights(result["erased_rights"], True), simple_rights(answer["말소된_권리"], False))]


def main():
    """읽고, 비교하고, 표로 보여준다."""
    results = read_all()
    answers = json.loads((BASE_DIR / "test_images" / "answers.json").read_text(encoding="utf-8"))
    rows = []
    for path, result in zip(PHOTOS, results):
        for name, value, answer in list_checks(result, answers[path.name]):
            shown = ["확인 필요" if v is None else v for v in (value, answer)]
            rows.append([path.name, name, *shown, "맞음" if value == answer else "틀림", result["total_time"]])
    with open(BASE_DIR / "results" / "사진읽기.csv", "w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file).writerows([["사진", "항목", "읽은 값", "정답", "결과", "걸린 시간(초)"], *rows])
    for path in PHOTOS:
        mine = [r for r in rows if r[0] == path.name]
        wrong = [f"{r[1]}: {r[2]} (정답 {r[3]})" for r in mine if r[4] == "틀림"]
        print(f"{path.name} | {sum(r[4] == '맞음' for r in mine)}/{len(mine)} | {mine[0][5]}초 | {'; '.join(wrong) or '모두 맞음'}")
    print(f"합계 {sum(r[4] == '맞음' for r in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
