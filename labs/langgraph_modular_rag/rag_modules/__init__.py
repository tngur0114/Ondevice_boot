"""학습 모듈 패키지 (전 파트 공유).

여러 노트북이 함께 쓰는 RAG 기법 함수를 모아 둔 공용 라이브러리다.
한 파트에서만 쓰는 코드는 그 파트 폴더에 둔다. (예: 3.docling_fire_inspection_pbl/part3_tools.py)
함수마다 설명 마지막 줄의 '사용:'에 불러 쓰는 파트와 차시를 적어 둔다.

연결·설정·출력 같은 배관 코드는 common/에 있다. 여기에는 RAG 기법 코드만 둔다.

운영 규칙
  1. 파트1·2 노트북에서 만든 함수는 본문을 그 노트북 코드와 같게 유지한다. (교재와 코드 일치)
     다른 파트는 공용 라이브러리로 불러 쓴다.
  2. 뒤 파트에서 기능이 더 필요하면 기존 함수를 고치지 않는다.
     기본값이 있는 인자를 더하거나 새 함수를 만든다.
  3. 문서(도메인)가 바뀌면 코드를 복사하지 않고 RAGConfig 값으로 바꾼다. (질의 변환의 문서 이름·용어·관점은 set_domain()으로 바꾼다)
  4. 검색 알고리즘은 라이브러리(LangChain BM25Retriever, EnsembleRetriever,
     MultiQueryRetriever, CrossEncoderReranker)를 쓰고, 원리는 노트북 개념 절과 교재에서 설명한다.

파일과 사용 파트
  파일             내용                                                사용 파트
  chunking         Markdown 청킹 split_markdown()                      파트2
  query_transform  Query Rewriting, Multi-Query 질의 체인               파트1
  sparse           한국어 BM25 토크나이저 tokenize_ko()                 파트1
  retrievers       BM25·하이브리드 검색기, BGE 재순위화                 파트1, 파트5
  pipeline         RAGConfig, retrieve_docs(), advanced_rag(),          파트2, 파트3, 파트5
                   set_domain()
  evaluation       오류 유형, 평가셋, 검색 지표, LLM 채점,              파트2, 파트3, 파트5
                   ranx 정답 표·검색 결과 표 make_qrels(), make_run()
  indexing         청크로 Dense 컬렉션 새로 만들기                      파트3, 파트5
  law_parsing      법령 XML 읽기, 조문 단위 청킹 split_law_articles()   파트5
  law_retrievers   법령 검색 모듈 lookup_search(), expand_decree() 등   파트5
  law_modular      모듈 등록표, 그래프 빌더 build_modular_graph(),      파트5
                   조문 인용, law_rag(), 레시피 RECIPES

사용 예 (노트북 0절에서 프로젝트 루트를 import 경로에 넣은 뒤):
    from rag_modules.pipeline import RAGConfig, advanced_rag
"""

__version__ = "0.6.0"
