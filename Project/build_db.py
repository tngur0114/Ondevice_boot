"""청크 74개를 벡터 DB에 저장한다. 자료가 바뀔 때만 실행하는 오프라인 작업이다."""

import json
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document

import npu

BASE_DIR = Path(__file__).resolve().parent
CHUNKS_FILE = BASE_DIR / "data" / "chunks.jsonl"
DB_DIR = BASE_DIR / "chroma_db"
COLLECTION = "jeonse"  # DB 안에서 자료를 담는 묶음의 이름


# ===== 1. 문서 불러오기 (Load) =====
# chunks.jsonl을 한 줄씩 읽는다. 한 줄이 청크(문서 조각) 하나다.
# 나중에 출처를 보여주려면 본문과 함께 문서명, 조문이나 쪽, 기준일, 링크도 가져와야 한다.
def load_chunks(path=CHUNKS_FILE):
    """청크 파일을 읽어 Document 목록으로 돌려준다."""
    documents = []
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        metadata = {"id": row["id"], **row["metadata"]}
        documents.append(Document(page_content=row["text"], metadata=metadata))
    return documents


# ===== 2. 문서 나누기 (Split) - 하지 않음 =====
# 수업에서는 PDF를 글자 수로 나눴지만, 받은 자료는 이미 조문과 소제목 단위로 나뉘어 있다.
# 다시 나누면 조문이 중간에 잘리고 평가에 쓰는 청크 ID와도 맞지 않게 된다.


# ===== 3. 벡터로 바꾸기 (Embed) =====
# 글의 뜻을 숫자 4096개로 바꾼다. 뜻이 비슷한 글은 숫자도 비슷해서 단어가 달라도 찾을 수 있다.
# 임베딩 모델은 npu.py의 것을 쓴다. 저장할 때와 검색할 때 설정이 같아야 하기 때문이다.
def embed_text(text):
    """글 하나를 벡터로 바꾼다."""
    return npu.embeddings.embed_query(text)


# ===== 4. 저장하기 (Store) =====
# 벡터와 본문, 출처를 Chroma에 저장한다. 한 번 저장하면 질문할 때마다 다시 만들지 않아도 된다.
def open_db():
    """벡터 DB를 연다. 검색할 때도 이 함수를 쓴다."""
    return Chroma(
        collection_name=COLLECTION,
        embedding_function=npu.embeddings,
        persist_directory=str(DB_DIR),
        collection_configuration={"hnsw": {"space": "cosine"}},  # 벡터의 방향이 비슷한지 본다
    )


def store_chunks(documents):
    """DB를 비우고 청크를 모두 저장한다. 벡터로 바꾸는 일도 이때 함께 된다."""
    embed_text("연결 확인")  # 서버가 안 되면 여기서 멈춰서, 있던 DB를 비우지 않는다
    db = open_db()
    db.reset_collection()  # 두 번 실행해도 중복되지 않게 비운다. 이 파일에서만 쓴다
    db.add_documents(documents, ids=[d.metadata["id"] for d in documents])
    return db


def count_chunks(db):
    """DB에 저장된 청크 수를 센다."""
    return len(db.get(include=[])["ids"])


# ===== 5. 순서대로 실행하기 =====
# 'python build_db.py'로 실행하면 불러오기부터 저장까지 한 번에 한다.
def main():
    """불러오기, 임베딩, 저장을 차례로 하고 결과를 출력한다."""
    documents = load_chunks()
    print("1. 불러온 청크 수:", len(documents))
    print("2. 벡터 차원:", len(embed_text(documents[0].page_content)))
    print("3. 저장된 청크 수:", count_chunks(store_chunks(documents)))


if __name__ == "__main__":
    main()
