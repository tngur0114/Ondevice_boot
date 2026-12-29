"""법령 RAG 모듈 시험 (5-7차시). pytest 없이 파이썬만으로 실행한다. 모듈을 고칠 때마다 돌린다.

실행 (프로젝트 루트에서, Qdrant 서버가 켜져 있어야 한다):
    uv run python 5.modular_rag_law_pbl/tests/test_law_modules.py           # 빠른 시험 + 저장된 평가 결과 확인
    uv run python 5.modular_rag_law_pbl/tests/test_law_modules.py --rerun   # 평가셋 24문항도 다시 실행 (GPU 약 2분, CPU 약 10분)

시험 하나 = 함수 하나. assert가 하나라도 틀리면 FAIL을 출력하고 종료 코드 1로 끝난다.
"""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # 프로젝트 루트: common, rag_modules가 있는 곳
sys.path.insert(0, str(ROOT))

import pandas as pd

from common.config import CHECKPOINT_DIR, LAW_ACT_XML, LAW_DECREE_XML, LAW_EVAL_SET_PATH
from common.tools import enable_llm_cache, get_chunk_ids
from rag_modules.evaluation import classify_case, hit_at_k, load_eval_set   # 공용: 평가셋과 판정 함수
from rag_modules.law_modular import RECIPES, ModularConfig, build_modular_graph, law_rag
from rag_modules.law_parsing import split_law_articles
from rag_modules.law_retrievers import (expand_decree, fetch_law_docs, lookup_search, parse_article_refs,
                                        prepare_law_search)

# 5-1차시 설계대로 손으로 적은 설정. RECIPES["route"]와 같아야 한다.
SPEC_ROUTE = ModularConfig(name="spec", retrieve="hybrid", rerank=True, route=True)

# 질문마다 지나가야 하는 노드
PATH_CASES = {
    "법 제31조는 무엇을 규정하나요?": ["route_question", "lookup", "generate"],
    "국내대리인을 지정해야 하는 사업자의 매출액 기준은 무엇인가요?":
        ["route_question", "retrieve", "rerank", "generate"],
    "개인정보 보호법에 따른 과징금 상한은 얼마인가요?": ["route_question", "refuse"],
}

# 회귀 기준: 모듈을 고쳐도 이 선 아래로 내려가면 안 된다
MIN_EVIDENCE_RATE = 0.85   # 답이 있는 질문에서 근거 문구를 모은 비율
MIN_REFUSAL_RATE = 1.0     # 문서 밖 질문을 거부한 비율
MAX_ANSWERABLE_REFUSAL_RATE = 0.20   # 답이 있는 질문을 거부한 비율의 상한
REGRESSION_CSV = CHECKPOINT_DIR / "part5" / "regression.csv"


def test_chunks():
    """청킹: 법률의 정의 조문(제2조)은 여러 청크로 나뉘고, 모든 청크에 조문 번호와 chunk_id가 있다."""
    chunks = split_law_articles([LAW_ACT_XML, LAW_DECREE_XML])
    definitions = [c for c in chunks if c.metadata["law"] == "법" and c.metadata["article_no"] == "제2조"]
    assert len(definitions) > 1, "제2조가 나뉘지 않았다"
    ids = [c.metadata["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "chunk_id가 겹친다"
    refs = [c.metadata["refs"] for c in chunks if c.metadata["law"] == "시행령" and c.metadata["article_no"] == "제2조"]
    assert refs and all(r == ["제4조"] for r in refs), f"다른 법의 조문('같은 법 제11조')이 섞였다: {refs}"


def test_lookup():
    """조문 조회: 번호로 물으면 그 조문이 1위로 나온다."""
    top = lookup_search("법 제31조는 무엇을 규정하나요?")[0]
    assert (top.metadata["law"], top.metadata["article_no"]) == ("법", "제31조"), top.metadata["article_no"]
    all_parts = fetch_law_docs({"law": "법", "article_no": "제2조"}, limit=2)
    assert len(all_parts) > 5
    assert [d.metadata["chunk_id"] for d in lookup_search("법 제2조")] == [d.metadata["chunk_id"] for d in all_parts]
    seventh = lookup_search("법 제2조 제7호")
    assert len(seventh) == 1 and "7." in seventh[0].metadata["paragraphs"]
    nested = lookup_search("법 제22조의2 제2항 제1호")
    assert nested and all("②" in d.metadata["paragraphs"] for d in nested)
    assert lookup_search("법 제2조 제99호") == []
    assert parse_article_refs("매출액이 1조원 이상이면?") == [], "금액을 조문 번호로 읽었다"
    assert parse_article_refs("법 제42조의 3년 이하 징역은?") == [{"law": "법", "article_no": "제42조"}]
    assert parse_article_refs("시행령 제25조 제1항과 제3항") == [{"law": "시행령", "article_no": "제25조"}], "항을 둘 이상 물으면 조 전체를 조회한다"


def test_expand():
    """시행령 확장: 법 제36조만 입력해 시행령 제29조가 새로 추가되는지 검증한다."""
    seed = lookup_search("법 제36조")
    assert seed and all(doc.metadata["law"] == "법" and doc.metadata["article_no"] == "제36조" for doc in seed)
    before = get_chunk_ids(seed)
    docs = expand_decree(seed)
    after = get_chunk_ids(docs)
    added = docs[len(seed):]
    assert any(doc.metadata["law"] == "시행령" and doc.metadata["article_no"] == "제29조" for doc in added)
    assert after[:len(before)] == before
    assert len(after) == len(set(after))
    assert 0 < len(added) <= 4


def test_same_graph():
    """같은 설정이면 같은 그래프다: Mermaid 문자열로 비교한다."""
    spec = build_modular_graph(SPEC_ROUTE).get_graph().draw_mermaid()
    recipe = build_modular_graph(RECIPES["route"]).get_graph().draw_mermaid()
    assert spec == recipe, "두 그래프의 모양이 다르다"


def test_paths():
    """질문마다 정해 둔 노드를 지나고, 같은 설정이면 같은 조문을 찾는다."""
    for question, expected in PATH_CASES.items():
        first = law_rag(question, RECIPES["route"])
        second = law_rag(question, SPEC_ROUTE)
        assert first["path"] == expected, f"{question} → {first['path']}"
        assert first["path"] == second["path"], f"{question}: path가 다르다"
        assert first["chunk_ids"] == second["chunk_ids"], f"{question}: 찾은 조문이 다르다"


def run_regression(recipe_names=("hybrid_rerank", "route")):
    """평가셋 전체를 레시피마다 실행해 근거 포함·거부·경로를 표로 돌려준다."""
    records = []
    for name in recipe_names:
        for row in load_eval_set(LAW_EVAL_SET_PATH):
            output = law_rag(row["question"], RECIPES[name])
            hit = 0
            if row["answerable"]:   # 핵심: LLM에 준 근거 전체에 정답 문구가 있는지 본다
                hit = hit_at_k(output["contexts"], row["evidence"], len(output["contexts"]))
            records.append({
                "recipe": name, "qid": row["qid"], "유형": row["question_type"],
                "answerable": row["answerable"], "hit": hit, "refused": output["refused"],
                "case": classify_case(row["answerable"], hit, output["refused"]),
                "path": " > ".join(output["path"]), "seconds": output["timings"]["total"],
            })
        print(f"   {name} 실행 끝")
    return pd.DataFrame(records)


def summarize_regression(df):
    """레시피별로 근거 포함률, 두 종류의 거부율, 과잉 거부 수, 평균 시간을 계산한다."""
    rows = []
    for name, group in df.groupby("recipe", sort=False):
        inside, outside = group[group["answerable"]], group[~group["answerable"]]
        rows.append({
            "recipe": name,
            "근거 포함률": round(inside["hit"].mean(), 3),
            "문서외 거부율": round(outside["refused"].mean(), 3),
            "답변 가능 문항 거부율": round(inside["refused"].mean(), 3),
            "과잉 거부": int((group["case"] == "D 과잉 거부").sum()),
            "평균 시간(초)": round(group["seconds"].mean(), 1),
        })
    return pd.DataFrame(rows).set_index("recipe")


def test_regression():
    """회귀: 저장된 평가 결과가 기준값을 지킨다. 새로 재려면 --rerun으로 실행한다."""
    summary = summarize_regression(pd.read_csv(REGRESSION_CSV))
    print(summary.to_string())
    for name, row in summary.iterrows():
        assert row["근거 포함률"] >= MIN_EVIDENCE_RATE, f"{name}: 근거 포함률 {row['근거 포함률']}"
        assert row["문서외 거부율"] >= MIN_REFUSAL_RATE, f"{name}: 거부율 {row['문서외 거부율']}"
        assert row["답변 가능 문항 거부율"] <= MAX_ANSWERABLE_REFUSAL_RATE, f"{name}: 답변 가능 문항 거부율 {row['답변 가능 문항 거부율']}"


TESTS = [test_chunks, test_lookup, test_expand, test_same_graph, test_paths, test_regression]


def run_tests(tests):
    """시험을 하나씩 실행해 PASS/FAIL을 출력하고 실패한 개수를 돌려준다."""
    failed = 0
    for test in tests:
        start = time.perf_counter()
        try:
            test()
            result = "PASS"
        except Exception as error:   # 하나가 실패해도 나머지 시험은 계속한다
            failed += 1
            result = f"FAIL ({type(error).__name__}: {error})"
        print(f"{test.__name__:<18} {time.perf_counter() - start:6.1f}초  {result}")
    print(f"합계: {len(tests) - failed}개 통과, {failed}개 실패")
    return failed


def main():
    """명령줄 옵션을 읽고 시험 전체를 실행한다. 실패가 있으면 종료 코드 1로 끝난다."""
    parser = argparse.ArgumentParser(description="법령 RAG 모듈 시험")
    parser.add_argument("--rerun", action="store_true", help="평가셋을 다시 실행해 regression.csv를 새로 만든다")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")   # Windows 터미널에서 한글이 깨지지 않게 한다
    enable_llm_cache()
    prepare_law_search()
    if args.rerun or not REGRESSION_CSV.exists():
        run_regression().to_csv(REGRESSION_CSV, index=False, encoding="utf-8-sig")
        print("현재 코드로 실행한 평가 결과")
    else:
        print("저장된 평가 결과 (최신 코드 검증은 --rerun)")
    sys.exit(1 if run_tests(TESTS) else 0)


if __name__ == "__main__":
    main()
