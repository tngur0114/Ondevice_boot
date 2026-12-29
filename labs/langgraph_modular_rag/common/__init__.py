"""전 part 공통 패키지.

- config.py : 경로, 모델 이름, Qdrant 주소, 데이터 경로, 컬렉션 이름
- tools.py  : Qdrant 연결, 스냅샷 저장·복원, Document 변환, 결과 출력 도구

RAG 기법 코드(질의 변환, BM25, RRF, 재순위화 등)는 여기에 두지 않는다.
기법 코드는 노트북에서 처음 만들고, 다음 차시부터 쓰는 것은 루트 rag_modules/에 둔다.
"""
