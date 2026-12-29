"""검색기 조립과 재순위화. 1-7차시(하이브리드)와 1-8차시(재순위화) 노트북에서 만든 코드다.

알고리즘은 라이브러리를 쓰고, 원리는 노트북 개념 절과 교재에서 설명한다.
    BM25Retriever      키워드 검색 (내부는 rank_bm25, 토큰화는 1-6차시 tokenize_ko, 0점 청크는 뺀다)
    EnsembleRetriever  여러 검색기 결과를 가중 RRF로 합친다
    CrossEncoderReranker  Cross-Encoder(BGE 다국어 재순위화 모델)로 후보를 다시 정렬한다
"""

from langchain_classic.retrievers import EnsembleRetriever
from langchain_classic.retrievers.document_compressors import CrossEncoderReranker
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain_community.retrievers import BM25Retriever

from common.config import CACHE_DIR, RERANK_MODEL
from common.tools import load_documents
from rag_modules.sparse import tokenize_ko


# ------------------------------------------------------------
# 1-7차시: 하이브리드 검색기
# ------------------------------------------------------------
class NonZeroBM25Retriever(BM25Retriever):
    """BM25 점수가 0인 청크(질문과 겹치는 단어가 없는 청크)는 빼고 돌려주는 BM25 검색기.
    사용: 내부(make_bm25_retriever)
    """

    def _get_relevant_documents(self, query, *, run_manager):
        scores = self.vectorizer.get_scores(self.preprocess_func(query))
        top = scores.argsort()[::-1][: self.k]   # 점수가 높은 순서로 k개 (BM25Retriever와 같은 순서)
        # 핵심: 0점 청크는 순위를 받지 않는다. 그래야 RRF 점수에 섞이지 않는다
        return [self.docs[i] for i in top if scores[i] > 0]


def make_bm25_retriever(client, collection_name, k=5):
    """컬렉션의 청크를 모두 불러와 BM25 검색기를 만든다. 0점 청크는 결과에서 뺀다.
    사용: 파트1(1-8), 파트5(5-3)
    """
    docs = load_documents(client, collection_name)
    # 핵심: preprocess_func에 한국어 토크나이저를 넣어야 형태소 기준으로 색인한다
    return NonZeroBM25Retriever.from_documents(docs, preprocess_func=tokenize_ko, k=k)


def make_hybrid_retriever(dense_retriever, bm25_retriever, weights=(0.5, 0.5)):
    """Dense 검색기와 BM25 검색기를 가중 RRF로 합치는 하이브리드 검색기를 만든다.
    사용: 파트1(1-8)
    """
    return EnsembleRetriever(
        retrievers=[dense_retriever, bm25_retriever],
        weights=list(weights),   # Dense, BM25 순서의 가중치
        id_key="chunk_id",       # 핵심: 같은 청크인지 chunk_id로 판단한다 (기본값은 본문 비교)
    )


# ------------------------------------------------------------
# 1-8차시: 재순위화
# ------------------------------------------------------------
_cross_encoder = None


def rerank_device():
    """재순위화 모델을 올릴 장치를 고른다. NVIDIA GPU를 쓸 수 있으면 "cuda", 없으면 "cpu"다.
    사용: 파트5(5-4)
    """
    import torch   # 불러오는 데 몇 초 걸려서 필요할 때만 불러온다

    return "cuda" if torch.cuda.is_available() else "cpu"


def get_cross_encoder():
    """재순위화 모델(BAAI/bge-reranker-v2-m3)을 처음 한 번만 불러온다. 처음 실행 시 약 2.3GB를 내려받는다.
    사용: 내부(make_reranker)
    """
    global _cross_encoder
    if _cross_encoder is None:
        _cross_encoder = HuggingFaceCrossEncoder(
            model_name=RERANK_MODEL,
            model_kwargs={
                "cache_folder": str(CACHE_DIR / "huggingface"),  # 모델 저장 위치
                "max_length": 512,                                # 질문+청크를 512토큰까지 읽는다 (CPU 속도)
                "device": rerank_device(),                        # 핵심: GPU가 있으면 GPU에서 채점한다 (결과는 같고 빠르다)
            },
        )
    return _cross_encoder


def make_reranker(top_n=3):
    """Cross-Encoder 재순위화기를 만든다. 후보를 점수순으로 정렬해 상위 top_n개만 남긴다.
    사용: 파트5(5-4)
    """
    return CrossEncoderReranker(model=get_cross_encoder(), top_n=top_n)
