"""청크 목록으로 Dense 컬렉션을 새로 만든다. 2-7차시 노트북에서 처음 만든 코드와 같다.

1-3차시에서 컬렉션을 만든 방식(QdrantVectorStore.from_documents)을 함수 하나로 묶었다.
청크 크기를 바꾸면 청크 내용이 달라지므로 임베딩을 새로 해야 한다. (비용이 조금 든다)
하이브리드 검색의 BM25는 검색할 때 메모리에서 색인하므로 컬렉션에는 Dense 벡터만 둔다.
"""

from langchain_qdrant import QdrantVectorStore

from common.config import QDRANT_URL
from common.tools import get_client, get_embeddings, make_point_id


def build_dense_collection(collection_name, chunks, recreate=False):
    """청크를 임베딩해 Dense 컬렉션을 만든다. 이미 있으면 recreate=True일 때만 새로 만든다.
    사용: 파트3(3-1, 3-2, 3-3, 3-4, 3-5), 파트5(5-2)
    """
    client = get_client()

    if client.collection_exists(collection_name):
        if not recreate:
            print(f"기존 컬렉션을 재사용한다: {collection_name}")
            return
        client.delete_collection(collection_name)

    # 핵심: point ID를 고정한다. 같은 청크를 다시 저장하면 새로 쌓이지 않고 덮어쓴다.
    point_ids = []
    for chunk in chunks:
        point_ids.append(make_point_id(collection_name, chunk.metadata["chunk_id"]))

    QdrantVectorStore.from_documents(
        chunks,
        get_embeddings(),
        url=QDRANT_URL,
        collection_name=collection_name,
        ids=point_ids,
    )
    print(f"컬렉션 생성: {collection_name} ({len(chunks)}개 청크)")
