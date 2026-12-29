"""파트5 API 시험 (5-8차시). pytest 없이 파이썬만으로 실행한다. 서버를 먼저 켜 둔다.

실행 (프로젝트 루트에서, 서버를 켠 터미널과 다른 터미널에서):
    uv run python 5.modular_rag_law_pbl/api/test_api.py
    uv run python 5.modular_rag_law_pbl/api/test_api.py --base-url http://127.0.0.1:8001 --recipe full --skip-stream

시험 하나 = 함수 하나. 함수는 (client, recipe)를 받아 응답을 assert로 확인하고, 화면에 보일 짧은 설명을 돌려준다.
실패가 하나라도 있으면 종료 코드 1로 끝난다.
"""

import argparse
import sys
import time
from pathlib import Path

import httpx

PART5 = Path(__file__).resolve().parents[1]   # 5.modular_rag_law_pbl: api 패키지가 있는 곳
if str(PART5) not in sys.path:
    sys.path.insert(0, str(PART5))

from api.stream_client import read_events   # SSE 응답을 이벤트로 나누는 함수

BASE_URL = "http://127.0.0.1:8000"
TIMEOUT = 180   # 초. 첫 질문은 재순위화 모델을 읽느라 오래 걸릴 수 있다

# 평가셋(law_eval_set.csv)에서 유형별로 하나씩 고른 질문
LOOKUP_QUESTION = "법 제31조는 무엇을 규정하나요?"                                   # l01 조문조회
DECREE_QUESTION = "국내대리인을 지정해야 하는 사업자의 매출액 기준은 무엇인가요?"      # l08 기준·수치(시행령에 위임)
OUTSIDE_QUESTION = "개인정보 보호법에 따른 과징금 상한은 얼마인가요?"                 # l22 문서외


def get_json(client, path):
    """GET 요청을 보내고 JSON을 돌려준다. 200이 아니면 시험을 실패시킨다."""
    response = client.get(path)
    assert response.status_code == 200, f"{path} → {response.status_code}"
    return response.json()


def ask(client, question, recipe):
    """POST /ask로 질문 하나를 보내고 JSON 답을 돌려준다."""
    response = client.post("/ask", json={"question": question, "recipe": recipe})
    assert response.status_code == 200, f"/ask → {response.status_code} {response.text[:200]}"
    return response.json()


def check_health(client, recipe):
    """서버가 켜져 있고 Qdrant 컬렉션에 조문이 들어 있다."""
    data = get_json(client, "/health")
    assert data["status"] == "ok", data
    assert data["points"] > 0, "컬렉션이 비어 있다"
    return f"{data['collection']} {data['points']}개"


def check_recipes(client, recipe):
    """시험할 레시피가 목록에 있다."""
    names = [item["name"] for item in get_json(client, "/recipes")]
    assert recipe in names, f"{recipe}가 없다: {names}"
    return ", ".join(names)


def check_graph(client, recipe):
    """그래프에 검색 노드와 답변 노드가 있고, 그 노드가 Mermaid 그림에도 나온다."""
    data = get_json(client, f"/recipes/{recipe}/graph")
    for node in ["retrieve", "generate"]:
        assert node in data["nodes"], f"{node} 노드가 없다: {data['nodes']}"
        assert node in data["mermaid"], f"그림에 {node}가 없다"
    return f"노드 {len(data['nodes'])}개"


def check_article(client, recipe):
    """조문 번호로 원문을 꺼내면 제목과 본문이 온다."""
    data = get_json(client, "/articles/act/제31조")
    assert data["title"], "조문 제목이 비어 있다"
    assert data["texts"], "조문 본문이 비어 있다"
    return f"{data['law']} {data['article_no']}({data['title']})"


def check_ask(client, recipe):
    """질문 세 개: 조문 번호 질문은 lookup을 지나고, 위임 질문은 시행령을 인용하고, 문서 밖 질문은 거부한다."""
    nodes = get_json(client, f"/recipes/{recipe}/graph")["nodes"]

    lookup = ask(client, LOOKUP_QUESTION, recipe)
    if "lookup" in nodes:   # 질의 분류가 없는 레시피(dense 등)에는 lookup 노드가 없다
        assert "lookup" in lookup["path"], f"조문 조회: {lookup['path']}"

    decree = ask(client, DECREE_QUESTION, recipe)
    assert any(source.startswith("시행령") for source in decree["sources"]), f"위임: {decree['sources']}"

    outside = ask(client, OUTSIDE_QUESTION, recipe)
    assert outside["refused"] is True, f"문서 밖: {outside['answer'][:80]}"
    return f"{' → '.join(lookup['path'])} | {decree['sources']} | refused={outside['refused']}"


def check_stream(client, recipe):
    """스트림: node 이벤트가 오고 마지막은 done이며, done의 path가 받은 node 순서와 같다."""
    events = []
    payload = {"question": DECREE_QUESTION, "recipe": recipe}
    with client.stream("POST", "/ask/stream", json=payload) as response:
        assert response.status_code == 200, f"/ask/stream → {response.status_code}"
        events.extend(read_events(response))

    nodes = [data["node"] for event, data in events if event == "node"]
    tokens = sum(event == "token" for event, _ in events)   # 개수는 실행마다 달라 확인만 하고 비교하지 않는다
    assert nodes, "node 이벤트가 없다"
    last_event, last_data = events[-1]
    assert last_event == "done", f"마지막 이벤트: {last_event} {last_data}"
    assert last_data["path"] == nodes, f"done {last_data['path']} / node {nodes}"   # 핵심: 중간 소식과 최종 결과가 맞는다
    return f"node {len(nodes)}개, token {tokens}개, done"


CHECKS = [check_health, check_recipes, check_graph, check_article, check_ask, check_stream]


def run_check(check, client, recipe):
    """시험 하나를 실행해 이름·결과·시간·설명을 dict로 돌려준다. 실패해도 멈추지 않는다."""
    start = time.perf_counter()
    try:
        detail, result = check(client, recipe), "PASS"
    except Exception as error:
        detail, result = f"{type(error).__name__}: {error}", "FAIL"
    return {"시험": check.__name__, "결과": result, "시간(초)": round(time.perf_counter() - start, 1), "설명": detail}


def run_checks(base_url=BASE_URL, recipe="route", checks=CHECKS):
    """시험을 차례로 실행하면서 한 줄씩 출력하고, 결과 목록을 돌려준다."""
    rows = []
    with httpx.Client(base_url=base_url, timeout=TIMEOUT) as client:
        for check in checks:
            row = run_check(check, client, recipe)
            rows.append(row)
            print(f"{row['결과']}  {row['시험']:<14} {row['시간(초)']:6.1f}초  {row['설명']}", flush=True)
    failed = sum(row["결과"] == "FAIL" for row in rows)
    print(f"합계: {len(rows) - failed}개 통과, {failed}개 실패")
    return rows


def main():
    """명령줄 옵션을 읽고 시험 전체를 실행한다. 실패가 있으면 종료 코드 1로 끝난다."""
    parser = argparse.ArgumentParser(description="파트5 API 시험")
    parser.add_argument("--base-url", default=BASE_URL, help="서버 주소")
    parser.add_argument("--recipe", default="route", help="시험할 레시피 이름")
    parser.add_argument("--skip-stream", action="store_true", help="/ask/stream 시험을 건너뛴다")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")   # Windows 터미널에서 한글이 깨지지 않게 한다
    checks = [check for check in CHECKS if not (args.skip_stream and check is check_stream)]
    rows = run_checks(args.base_url, args.recipe, checks)
    sys.exit(1 if any(row["결과"] == "FAIL" for row in rows) else 0)


if __name__ == "__main__":
    main()
