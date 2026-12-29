"""/ask/stream을 터미널에서 받아 보는 작은 클라이언트.

Swagger는 스트림이 끝난 뒤에 한꺼번에 보여 준다. 노드가 지나가고 답변이 한 글자씩 나오는 모습은 이 스크립트로 본다.

실행 (서버를 켠 터미널과 다른 터미널에서, 5.modular_rag_law_pbl 폴더에서):
    uv run python api/stream_client.py
    uv run python api/stream_client.py "AI 기본법 위반 시 과태료는 얼마인가?" full
"""

import json
import sys

import httpx

URL = "http://127.0.0.1:8000/ask/stream"


def read_events(response):
    """SSE 응답을 한 줄씩 읽어 (event 이름, data) 쌍으로 돌려준다. 이벤트는 빈 줄로 끝난다."""
    event, data = "message", ""
    for line in response.iter_lines():
        if line.startswith("event:"):
            event = line[len("event:"):].strip()
        elif line.startswith("data:"):
            data += line[len("data:"):].strip()
        elif line == "" and data:          # 빈 줄 = 이벤트 하나 끝
            yield event, json.loads(data)  # 서버는 data를 항상 JSON으로 보낸다
            event, data = "message", ""


def main(question, recipe):
    """질문을 보내고, 이벤트 종류에 따라 다르게 출력한다."""
    payload = {"question": question, "recipe": recipe}
    in_tokens = False   # 답변 토큰을 찍는 중인지. 토큰 뒤에 다른 이벤트가 오면 줄을 바꾼다
    with httpx.stream("POST", URL, json=payload, timeout=None) as response:
        response.raise_for_status()
        for event, data in read_events(response):
            if in_tokens and event != "token":
                print()
                in_tokens = False
            if event == "node":
                print(f"[{data['step']}] {data['node']} {data['update']}")
            elif event == "token":
                print(data, end="", flush=True)   # 핵심: 줄을 바꾸지 않고 바로 화면에 내보낸다
                in_tokens = True
            elif event == "done":
                print("\n최종 답변:", data["answer"])
                print("근거:", data["sources"], "| 경로:", " → ".join(data["path"]), f"| {data['seconds']}초")
            elif event == "error":
                print("\n오류:", data["message"])


if __name__ == "__main__":
    question = sys.argv[1] if len(sys.argv) > 1 else "국내대리인을 지정해야 하는 매출액 기준은?"
    recipe = sys.argv[2] if len(sys.argv) > 2 else "route"
    main(question, recipe)
