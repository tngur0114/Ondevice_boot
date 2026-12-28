"""퓨리오사의 임베딩이나 Reranker에 연결되지 않을 때만, 이 컴퓨터에서 작은 공개 모델로 대신한다."""

import json
import logging
import threading
import time
from functools import cache

import numpy as np
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

import build_db
import procedure

logger = logging.getLogger("uvicorn.error")

# ===== 1. 비상용 모델 정하기 =====
# 둘 다 무료 공개 모델이고 한국어를 읽는다. 이미 설치된 onnxruntime으로 실행해서 새로 설치할 것이 없다.
# revision은 모델의 판 번호다. 적어 두어야 나중에 받아도 같은 모델이다. 고른 이유는 과정기록 25번에 있다.
MODEL_DIR = build_db.BASE_DIR / "local_models"
EMBEDDING = {"folder": "bge-m3", "repo": "Xenova/bge-m3", "revision": "4de13258303883538bd53b696b452bf8099f0858", "file": "onnx/model_int8.onnx"}
RERANKER = {"folder": "bge-reranker-v2-m3", "repo": "onnx-community/bge-reranker-v2-m3-ONNX", "revision": "6f5ff65298512715a1e669753bc754d2bc8f367b", "file": "onnx/model_int8.onnx"}
MAX_TOKENS = 1024  # 가장 긴 청크가 1,002토큰이다
THREADS = 16  # 계산을 나눠 맡길 CPU 스레드 수

DB_DIR = build_db.BASE_DIR / "chroma_db_local"  # 모델이 다르면 벡터를 섞어 쓸 수 없어서 DB를 따로 둔다
SCORES_FILE = MODEL_DIR / "fixed_scores.json"


# ===== 2. 모델 불러오기 =====
# 처음 쓸 때 한 번만 읽고 계속 쓴다. 평소에는 읽지 않으므로 메모리를 차지하지 않는다.
# 실행 도구도 이때 불러온다. 도구가 없는 환경(수업용 노트북)에서도 평소 기능은 그대로 쓸 수 있다.
def download(model):
    """모델 파일을 받는다. 이미 있으면 다시 받지 않는다."""
    from huggingface_hub import hf_hub_download
    for name in (model["file"], "tokenizer.json"):
        hf_hub_download(model["repo"], name, revision=model["revision"], local_dir=MODEL_DIR / model["folder"])


loading = threading.Lock()


@cache
def read_model(folder, file):
    """모델과 토크나이저(글을 토큰으로 나누는 도구)를 읽는다."""
    import onnxruntime
    from tokenizers import Tokenizer
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = THREADS
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # 쉬는 스레드가 CPU를 붙잡지 않게 한다
    session = onnxruntime.InferenceSession(str(MODEL_DIR / folder / file), options, providers=["CPUExecutionProvider"])
    return session, Tokenizer.from_file(str(MODEL_DIR / folder / "tokenizer.json")).compile()


running = threading.Lock()  # 여러 질문이 한꺼번에 계산하면 서로 느려져서 한 번에 하나씩 한다


def run(model, text):
    """글(또는 질문과 글의 짝) 하나를 모델에 넣고 첫 번째 결과를 돌려준다."""
    from tokenizers import Truncation
    with loading:
        session, tokenizer = read_model(model["folder"], model["file"])
    ids = np.array([tokenizer.encode(text, truncation=Truncation(MAX_TOKENS), padding=None).ids])
    with running:
        return session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0]


# ===== 3. 비상용 임베딩 (Embed) =====
# bge-m3는 첫 토큰의 숫자 1,024개를 글의 뜻으로 쓴다. 길이를 1로 맞춰야 방향만 비교할 수 있다.
class LocalEmbeddings(Embeddings):
    """LangChain의 Chroma에서 쓸 수 있는 모양으로 감싼 비상용 임베딩."""

    def embed_query(self, text):
        """글 하나를 벡터로 바꾼다."""
        vector = run(EMBEDDING, text).reshape(-1, 1024)[0]
        return (vector / np.linalg.norm(vector)).tolist()

    def embed_documents(self, texts):
        """글 여러 개를 벡터로 바꾼다."""
        return [self.embed_query(text) for text in texts]


# ===== 4. 비상용 DB (Store, Retrieve) =====
@cache
def open_db():
    """비상용 벡터 DB를 연다. 원래 chroma_db와 다른 폴더다."""
    if not DB_DIR.exists():
        raise FileNotFoundError("비상용 DB가 없음")
    return make_db()


def make_db():
    """비상용 DB의 폴더와 임베딩을 연결한다."""
    return Chroma(collection_name=build_db.COLLECTION, embedding_function=LocalEmbeddings(), persist_directory=str(DB_DIR),
                  collection_configuration={"hnsw": {"space": "cosine"}})


def search(query, k):
    """비상용 DB에서 비슷한 청크를 찾는다."""
    return open_db().similarity_search_with_score(query, k=k)


# ===== 5. 비상용 Reranker (Rerank) =====
# 질문과 청크를 짝지어 관련도(0~1)를 매긴다. 원래 Reranker와 점수의 크기가 달라서 기준값도 따로 정한다.
# 'python threshold.py local'로 질문 30개를 재서 정했다. 자료에 없는 질문의 최고점은 상황이 없으면 0.023, 있으면 0.065였고,
# 있는 질문의 최저점은 0.156과 0.081이었다. 그 사이의 값이다. (results/관련도점수_비상용.csv)
MIN_SCORE = 0.03
MIN_SCORE_WITH_SITUATION = 0.07


def score(question, text):
    """질문과 글 하나의 관련도를 0~1로 돌려준다."""
    return float(1 / (1 + np.exp(-run(RERANKER, (question, text)).ravel()[0])))


def rerank_scores(question, texts, top_n):
    """관련도가 높은 순서로 (글 번호, 점수)를 top_n개 돌려준다. npu.rerank_scores와 쓰는 방법이 같다."""
    scores = [(i, score(question, text)) for i, text in enumerate(texts)]
    return sorted(scores, key=lambda pair: pair[1], reverse=True)[:top_n]


def read_fixed_scores():
    """미리 매겨 둔 정해진 검색어의 점수를 {(검색어, 청크 번호): 점수}로 돌려준다."""
    if not SCORES_FILE.exists():
        return {}
    return {(query, name): value for query, row in json.loads(SCORES_FILE.read_text(encoding="utf-8")).items() for name, value in row.items()}


# ===== 6. 자동으로 바꾸고 돌아오기 =====
# 먼저 퓨리오사를 쓴다. 연결이 안 되면 비상용으로 답하고, 30초 동안은 비상용을 쓴다. 그때마다 기다리지 않기 위해서다.
# 30초가 지나면 퓨리오사를 다시 불러 보고, 되면 원래대로 돌아간다.
RETRY_AFTER = 30
resting_until = {}  # 이름 → 이 시각까지는 비상용을 쓴다


def stay_on_backup():
    """퓨리오사를 부르지 않고 계속 비상용만 쓰게 한다. 비상용의 점수와 속도를 잴 때만 쓴다."""
    resting_until.update({"임베딩": float("inf"), "Reranker": float("inf")})


def use_backup(name, backup):
    """비상용으로 일을 한다. 비상용도 안 되면 None을 돌려준다."""
    try:
        return backup()
    except Exception as error:  # 파일이 없거나 메모리가 모자란 경우다
        logger.warning("%s 비상용 모델 실패: %s", name, type(error).__name__)
        return None


def call(name, main, backup, errors):
    """(결과, 비상용을 썼는지)를 돌려준다. 비상용도 안 되면 원래 오류를 그대로 낸다."""
    if time.monotonic() < resting_until.get(name, 0):
        result = use_backup(name, backup)
        if result is not None:
            return result, True
    was_down = name in resting_until
    if was_down:
        resting_until[name] = time.monotonic() + RETRY_AFTER  # 이 질문이 연결을 확인하는 동안 다른 질문은 비상용을 쓴다
    try:
        result = main()
    except errors as error:
        logger.warning("%s 연결 실패, 비상용 모델 사용: %s", name, type(error).__name__)  # 주소가 섞일 수 있어 종류만 남긴다
        result = use_backup(name, backup)
        if result is None:
            raise
        resting_until[name] = time.monotonic() + RETRY_AFTER
        return result, True
    if resting_until.pop(name, None):
        logger.warning("%s 연결이 돌아와 퓨리오사 모델 사용", name)
    return result, False


# ===== 7. 비상용 자료 만들기 =====
# 'python local_models.py'로 실행한다. 모델을 받고, 비상용 DB와 정해진 검색어의 점수를 미리 만든다. 자료가 바뀌면 다시 실행한다.
def main():
    """모델 받기, 비상용 DB 저장, 점수 미리 매기기를 차례로 한다."""
    for model in (EMBEDDING, RERANKER):
        download(model)
    documents = build_db.load_chunks()
    db = make_db()
    db.reset_collection()  # 비상용 DB만 비운다. 원래 chroma_db는 건드리지 않는다
    db.add_documents(documents, ids=[d.metadata["id"] for d in documents])
    print("1. 비상용 DB의 청크 수:", build_db.count_chunks(db))
    queries = dict.fromkeys(procedure.list_fixed_queries())
    scores = {q: {d.metadata["id"]: score(q, d.page_content) for d in documents} for q in queries}
    SCORES_FILE.write_text(json.dumps(scores, ensure_ascii=False), encoding="utf-8")
    print("2. 점수를 미리 매긴 검색어:", len(scores))


if __name__ == "__main__":
    main()
