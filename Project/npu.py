"""퓨리오사 NPU 서버의 모델 5개를 연결한다. 다른 파일은 모두 여기서 모델을 가져다 쓴다."""

import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from openai import Timeout

# ===== 1. 서버 주소와 키 읽기 =====
# 이 폴더의 .env를 먼저 찾고, 없으면 상위 폴더(local_llm_rngd)의 .env에서 서버 주소와 키를 읽는다.
# 비밀 정보이므로 코드에 적지 않고, 화면에도 출력하지 않는다.
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")

if not (os.environ.get("RNGD_BASE_URL") and os.environ.get("RNGD_API_KEY")):
    raise SystemExit(".env 파일에 RNGD_BASE_URL과 RNGD_API_KEY 값을 넣어 주세요. 방법은 README.md 3번에 있습니다.")

BASE_URL = os.environ["RNGD_BASE_URL"]
API_KEY = os.environ["RNGD_API_KEY"]


# ===== 2. 모델 이름 정하기 =====
# 모델 이름을 여기에만 적으면, 모델을 바꿀 때 이 부분만 고치면 된다.
# os.getenv를 쓴 이유: 실행할 때만 틀린 이름을 넣어 오류 상황을 시험할 수 있다.
ANSWER_MODEL = os.getenv("ANSWER_MODEL", "furiosa-ai/EXAONE-4.5-33B-FP8")
COMPARE_MODEL = os.getenv("COMPARE_MODEL", "furiosa-ai/gpt-oss-120b")
VISION_MODEL = os.getenv("VISION_MODEL", "furiosa-ai/Qwen3-VL-32B-Instruct")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "furiosa-ai/Qwen3-Embedding-8B")
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "furiosa-ai/Qwen3-Reranker-8B")

TIMEOUT = 60       # 이 시간(초) 동안 아무것도 오지 않으면 오류로 본다
EMBEDDING_TIMEOUT = 10  # 임베딩은 보통 1초 안에 끝난다
RERANK_TIMEOUT = 30  # 보통 3초 안에 끝나지만 붐빌 때 10초가 넘은 적이 있다. 느린 것을 끊긴 것으로 보지 않게 넉넉히 둔다
CONNECT_TIMEOUT = 3  # 이 시간 안에 서버와 이어지지 않으면 끊긴 것으로 보고 비상용 모델(local_models.py)로 바꾼다
MAX_RETRIES = 1    # 실패하면 한 번만 더 시도한다
MAX_TOKENS = 1000  # 답이 끝없이 길어지는 것을 막는 한도
MAX_TOKENS_VISION = 3000  # 등기부는 표가 길 수 있어 사진 읽기는 한도를 늘린다
MAX_TOKENS_THINKING = 4096  # 생각하기를 켜면 생각에도 토큰을 쓰므로 한도를 늘린다


# ===== 3. 글을 만드는 모델 연결 (Generate) =====
# 답변, 비교, 사진 읽기에 쓰는 모델은 연결 방법이 같아서 함수 하나로 만든다.
# EXAONE은 답하기 전에 '생각하기'를 할 수 있어서 켜고 끌 수 있게 한다.
# 25문제로 비교한 뒤 '끔'으로 정했다. 점수가 1점 높고 5배쯤 빨랐다. (2026-12-27, 과정기록 14번)
def make_llm(model=ANSWER_MODEL, thinking=False, max_tokens=None):
    """글을 만드는 모델을 연결한다. thinking은 EXAONE에만 쓰인다. max_tokens를 비우면 정해 둔 한도를 쓴다."""
    options = {}
    if "EXAONE" in model:
        options["extra_body"] = {"chat_template_kwargs": {"enable_thinking": thinking}}
    return ChatOpenAI(
        base_url=BASE_URL,
        api_key=API_KEY,
        model=model,
        temperature=0,  # 같은 질문에는 되도록 같은 답이 나오게 한다
        timeout=TIMEOUT,
        max_retries=MAX_RETRIES,
        max_tokens=max_tokens or (MAX_TOKENS_THINKING if thinking else MAX_TOKENS),
        **options,
    )


# ===== 4. 임베딩 모델 연결 (Embed) =====
# 글의 뜻을 숫자(벡터)로 바꾸는 모델이다.
# 저장할 때와 검색할 때 설정이 같아야 하므로 여기서 한 번만 만든다.
embeddings = OpenAIEmbeddings(
    base_url=BASE_URL,
    api_key=API_KEY,
    model=EMBEDDING_MODEL,
    chunk_size=32,                     # 한 번에 보낼 글의 개수
    check_embedding_ctx_length=False,  # 지우면 오류 없이 검색 결과만 엉뚱해진다
    timeout=Timeout(EMBEDDING_TIMEOUT, connect=CONNECT_TIMEOUT),
    max_retries=0,  # 실패하면 다시 부르지 않고 바로 비상용으로 바꾼다
)


# ===== 5. Reranker 연결 (Rerank) =====
# 질문과 글을 함께 읽고 관련도 점수를 매기는 모델이다.
# LangChain에 맞는 연결 도구가 없어서 수업처럼 requests로 직접 부른다.
def rerank_scores(question, texts, top_n):
    """관련도가 높은 순서로 (글 번호, 점수)를 top_n개 돌려준다."""
    response = requests.post(
        f"{BASE_URL}/rerank",
        headers={"Authorization": f"Bearer {API_KEY}"},
        json={"model": RERANKER_MODEL, "query": question, "documents": texts, "top_n": top_n},
        timeout=(CONNECT_TIMEOUT, RERANK_TIMEOUT),
    )
    response.raise_for_status()
    return [(r["index"], r["relevance_score"]) for r in response.json()["results"]]


# ===== 6. 속도 재기 =====
# 답변을 조각조각 받으면서(스트리밍) 시간을 잰다. 한 번에 받으면 첫 글자가 언제 왔는지 알 수 없다.
# TTFT는 요청한 뒤 답변의 첫 글자가 올 때까지의 시간이다. 생각하는 시간도 포함한다.
def generate_with_timing(llm, messages):
    """답변을 만들고, 답변과 속도를 함께 돌려준다."""
    start = time.perf_counter()
    first_token = None  # 첫 토큰이 온 시각 (생각하기 포함)
    first_answer = None  # 답변의 첫 글자가 온 시각
    answer = ""
    tokens = 0
    cut_off = False  # 한도에 걸려 답이 잘렸는지

    for chunk in llm.stream(messages, stream_usage=True):
        now = time.perf_counter()
        first_token = first_token or now
        if chunk.content:
            first_answer = first_answer or now
            answer += chunk.content
        if chunk.usage_metadata:
            tokens = chunk.usage_metadata["output_tokens"]
        if chunk.response_metadata.get("finish_reason") == "length":
            cut_off = True

    end = time.perf_counter()
    if first_answer is None:
        raise ValueError("빈 답")
    if cut_off:
        raise ValueError("답이 한도를 넘어 잘림")
    return {
        "answer": answer.strip(),
        "ttft": first_answer - start,
        "answer_time": end - start,
        "tokens": tokens,
        "tokens_per_second": tokens / (end - first_token),
    }


# ===== 7. 연결 확인하기 =====
# 'python npu.py'로 실행하면 모델마다 짧은 요청을 보내 연결됐는지 본다.
# 오류 내용에는 서버 주소가 섞일 수 있어서 오류의 종류만 보여준다.
def check_llm(model):
    """글을 만드는 모델이 빈 답을 주지 않는지 본다."""
    answer = make_llm(model).invoke("'안녕하세요'라고만 답하세요.").content
    if not answer.strip():
        raise ValueError("빈 답")
    return f"답: {answer.strip()[:20]}"


def check_embedding():
    """글을 벡터로 바꿔 차원(숫자의 개수)을 본다."""
    return f"벡터 차원: {len(embeddings.embed_query('전세 보증금'))}"


def check_reranker():
    """관련 있는 글이 1위로 나오는지 본다."""
    texts = ["오늘 점심은 김치찌개다.", "보증금을 돌려받지 못하면 임차권등기명령을 신청할 수 있다."]
    results = rerank_scores("보증금을 못 받으면 어떻게 하나요?", texts, top_n=2)
    if results[0][0] != 1:
        raise ValueError("순서가 틀림")
    return "점수: " + ", ".join(f"{score:.4f}" for _, score in results)


def check_connections():
    """모델 5개를 차례로 확인하고 결과를 출력한다."""
    checks = [
        ("답변", ANSWER_MODEL, lambda: check_llm(ANSWER_MODEL)),
        ("비교", COMPARE_MODEL, lambda: check_llm(COMPARE_MODEL)),
        ("사진 읽기", VISION_MODEL, lambda: check_llm(VISION_MODEL)),
        ("임베딩", EMBEDDING_MODEL, check_embedding),
        ("Reranker", RERANKER_MODEL, check_reranker),
    ]
    for role, model, check in checks:
        try:
            print(f"성공 | {role} | {model} | {check()}")
        except Exception as error:
            print(f"실패 | {role} | {model} | {type(error).__name__}")


def check_speed():
    """EXAONE의 생각하기를 켰을 때와 껐을 때의 속도를 나란히 출력한다."""
    question = "전세 보증금이 무엇인지 두 문장으로 설명해줘."
    print("생각하기 | TTFT(초) | 답변 시간(초) | 토큰 수 | 초당 토큰 수")
    for name, thinking in [("켬", True), ("끔", False)]:
        try:
            r = generate_with_timing(make_llm(thinking=thinking), question)
            print(f"{name} | {r['ttft']:.2f} | {r['answer_time']:.2f} | {r['tokens']} | {r['tokens_per_second']:.1f}")
        except Exception as error:
            print(f"{name} | 실패 | {type(error).__name__}")


if __name__ == "__main__":
    print("[모델 연결 확인]")
    check_connections()
    print("\n[EXAONE 속도 확인]")
    check_speed()
