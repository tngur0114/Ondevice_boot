"""오류확인표를 브라우저에서 보고 O나 X를 누르는 채점용 화면. 누르면 results/오류확인표.csv에 바로 저장된다."""

import json
import re
from html import escape
from threading import Lock
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

import evaluate

PORT = 8010  # 챗봇 서버(8000)와 함께 켤 수 있게 다른 번호를 쓴다
app = FastAPI()
lock = Lock()  # 빠르게 여러 번 눌러도 차례로 저장한다


# ===== 1. 표시 저장하기 =====
class Mark(BaseModel):
    number: str
    way: Literal["RAG 있음", "RAG 없음"]
    value: Literal["O", "X", "?", ""]


@app.post("/mark")
def save_mark(mark: Mark):
    """누른 표시 하나를 표에 저장한다."""
    with lock:
        rows = evaluate.make_mark_table()
        row = next((r for r in rows if r["번호"] == mark.number), None)
        if row is None:
            raise HTTPException(404, "없는 문제 번호입니다.")
        row[evaluate.MARKS[mark.way]] = mark.value
        evaluate.save_table(evaluate.MARK_FILE.name, rows)
    return {"saved": True}


# ===== 2. 화면 만들기 =====
def load_sources():
    """AI가 근거로 쓴 원문을 보여주기 위해 청크를 번호로 찾을 수 있게 읽는다."""
    lines = (evaluate.DATA_DIR / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    return {row["id"]: row for row in map(json.loads, lines)}


def make_answer(row, way):
    """답 하나와 표시 버튼을 만든다."""
    now = row[evaluate.MARKS[way]]
    buttons = "".join(
        f'<button data-value="{value}" class="{"on" if now == value else ""}" aria-pressed="{str(now == value).lower()}">{text}</button>'
        for value, text in (("O", "O 맞음"), ("X", "X 틀림"), ("?", "? 모르겠음")))
    return (f'<section class="answer" data-number="{row["번호"]}" data-way="{way}"><h3>AI 답: {way}</h3>'
            f'<div class="text">{escape(row[way + " 답"])}</div><div class="buttons">{buttons}</div></section>')


def make_sources(citations, sources):
    """RAG가 근거로 쓴 원문을 접어서 보여준다."""
    items = "".join(f"<h4>[{i}] {escape(sources[c]['metadata']['source'])} {escape(sources[c]['metadata']['section'])}</h4>"
                    f"<p>{escape(sources[c]['text'])}</p>" for i, c in enumerate(citations, start=1) if c in sources)
    return f"<details><summary>RAG 답의 근거 원문 보기 ({len(citations)}개)</summary>{items}</details>" if items else ""


@app.get("/", response_class=HTMLResponse)
def show_page():
    """질문, 정답, 두 답을 나란히 보여준다."""
    sources, citations = load_sources(), {r["id"]: r["citations"] for r in evaluate.solve_all("기본")}
    cards = ""
    for row in evaluate.make_mark_table():
        points = "".join(f"<li>{escape(p)}</li>" for p in re.split(r"(?<=[가-힣]\.)\s+", row["정답"]) if p)
        cards += (f'<article id="{row["번호"]}"><h2>{row["번호"]}. {escape(row["질문"])}</h2><div class="row">'
                  f'<section class="gold"><h3>정답</h3><ul>{points}</ul></section>'
                  f'{make_answer(row, "RAG 있음")}{make_answer(row, "RAG 없음")}</div>'
                  f'{make_sources(citations[row["번호"]], sources)}</article>')
    return PAGE.replace("@CARDS@", cards)


PAGE = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>AI 답 확인하기</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
body{margin:0;font:16px/1.65 "Noto Sans KR","Malgun Gothic",sans-serif;color:#1c2733;background:#f3f5f7}
header{position:sticky;top:0;z-index:1;background:#fff;border-bottom:1px solid #cfd6dd;padding:10px 24px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header b{font-size:18px}main{max-width:1500px;margin:0 auto;padding:16px 24px 80px}
.guide,article{background:#fff;border:1px solid #d7dde3;border-radius:8px;padding:16px 20px;margin-bottom:20px;scroll-margin-top:70px}
h2{font-size:19px;margin:0 0 12px}h3{font-size:15px;margin:0 0 6px}h4{margin:12px 0 0;font-size:14px}
.row{display:grid;grid-template-columns:1fr 1.3fr 1.3fr;gap:14px}section{border:1px solid #d7dde3;border-radius:6px;padding:12px;min-width:0}
.gold{background:#eef6ee;border-color:#b9d6b9}.gold ul{margin:0;padding-left:18px}.gold li{margin-bottom:6px}
.answer{display:flex;flex-direction:column}.text{white-space:pre-wrap;overflow-wrap:anywhere;max-height:420px;overflow:auto;flex:1}
.buttons{display:flex;gap:8px;margin-top:12px}button{font:inherit;padding:8px 12px;border:1px solid #8a97a5;border-radius:6px;background:#fff;color:inherit;cursor:pointer}
.buttons button{flex:1}button:focus-visible{outline:3px solid #1f5fa8;outline-offset:2px}
.on[data-value=O]{background:#1e6b36;color:#fff}.on[data-value=X]{background:#a82b2b;color:#fff}.on[data-value="?"]{background:#55606c;color:#fff}
details{margin-top:12px}details p{white-space:pre-wrap;margin:4px 0;font-size:14px}#error{color:#a82b2b}
@media(max-width:900px){.row{grid-template-columns:1fr}}</style></head><body>
<header><b>AI 답 확인하기</b><span id="count"></span><button id="next">다음 빈칸으로</button><span id="error" role="alert"></span></header>
<main><div class="guide"><h2>표시하는 방법</h2>왼쪽의 <b>정답</b>을 읽고, AI 답 두 개를 각각 비교해 버튼을 누르세요. 누르면 바로 저장되고, 다시 누르면 지워집니다.
<ul><li><b>X 틀림</b>: 정답과 반대로 말하거나, 틀린 내용이나 지어낸 법, 금액, 기간, 서류가 있거나, 질문에 답하지 못했을 때</li>
<li><b>O 맞음</b>: 틀린 말이 없을 때. 정답보다 짧거나 말투가 달라도 괜찮습니다</li>
<li><b>? 모르겠음</b>: 판단하기 어려울 때. 억지로 고르지 않아도 됩니다</li>
<li>정답이 "근거가 없다"는 뜻이면, AI도 "근거를 찾지 못했습니다"라고 해야 O입니다</li></ul></div>@CARDS@</main><script>
const answers=[...document.querySelectorAll(".answer")],done=a=>a.querySelector(".on");
function count(){document.getElementById("count").textContent=`${answers.filter(done).length} / ${answers.length} 표시함`}
document.querySelectorAll(".buttons button").forEach(b=>b.onclick=async()=>{const box=b.closest(".answer"),value=b.classList.contains("on")?"":b.dataset.value;
 try{const r=await fetch("/mark",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({number:box.dataset.number,way:box.dataset.way,value})});if(!r.ok)throw 0;
 box.querySelectorAll("button").forEach(x=>{const on=x.dataset.value===value;x.classList.toggle("on",on);x.setAttribute("aria-pressed",on)});document.getElementById("error").textContent="";count()}
 catch{document.getElementById("error").textContent="저장하지 못했습니다. 터미널에서 프로그램이 켜져 있는지 확인하세요."}});
document.getElementById("next").onclick=()=>{const a=answers.find(x=>!done(x));if(a)a.closest("article").scrollIntoView({behavior:"smooth"})};count();</script></body></html>"""


if __name__ == "__main__":
    print(f"브라우저에서 http://127.0.0.1:{PORT} 를 여세요. 끝나면 Ctrl + C를 누르세요.")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
