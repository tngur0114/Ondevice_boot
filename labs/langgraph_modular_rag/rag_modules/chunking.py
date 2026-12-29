"""Markdown 청킹. 1-3차시 노트북에서 만든 코드다.

참고: 파트2 평가셋은 chunk_id가 아니라 근거 문구로 정답 청크를 찾는다.
청킹 규칙을 바꾸면 컬렉션을 다시 만들고, 근거 문구가 새 청크에도 들어 있는지 확인한다(2-2차시).
"""

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from common.config import CHUNK_OVERLAP, CHUNK_SIZE

# 앞쪽 구분자부터 먼저 시도한다: 이슈 제목 → 소제목 → 빈 줄 → 줄바꿈 → 문장 → 공백
# 사용: 내부(split_markdown)
MD_SEPARATORS = ["\n## ", "\n### ", "\n\n", "\n", ". ", " ", ""]


def split_markdown(md_text, source, chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP):
    """Markdown 문자열을 청크로 나누고 추적용 metadata를 붙인다.
    사용: 파트2(2-2, 2-7)
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=MD_SEPARATORS,
    )
    whole_doc = Document(page_content=md_text, metadata={"source": source})
    chunks = splitter.split_documents([whole_doc])

    chunk_id = 0
    for chunk in chunks:
        chunk.metadata["chunk_id"] = chunk_id                    # 검색 결과 추적용 번호
        chunk.metadata["source_type"] = "markdown"
        chunk.metadata["chunk_size"] = chunk_size
        chunk.metadata["chunk_overlap"] = chunk_overlap
        chunk.metadata["has_figure"] = "[그림" in chunk.page_content  # 그림 제목이 들어 있는 청크인가
        chunk_id += 1

    return chunks
