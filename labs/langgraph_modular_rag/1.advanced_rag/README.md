# 파트1 · Advanced RAG (1-1\~1-8차시)

IITP「2027 AI·ICT 10대 이슈」보고서를 대상으로 Naive RAG의 한계를 확인하고, 검색 전·중·후 단계를 차례로 보강해
설정값만 바꿔 전략을 비교하는 `advanced_rag()` 파이프라인을 완성한다.

> 파트1은 개념을 직접 짜 보는 날이다. 설정과 도구 함수는 루트 `common/`에서 불러온다.
> 기법 함수는 처음 배우는 차시의 노트북 안에서만 직접 만든다. 같은 코드가 루트 `rag_modules/`에 들어 있으므로, 다음 차시부터는 다시 적지 않고 `rag_modules`에서 불러온다.
> 예: 1-6차시에서 만든 `tokenize_ko()`를 1-7차시는 `from rag_modules.sparse import tokenize_ko`로 불러온다.

## 폴더

```
<프로젝트 루트>/
  common/                전 파트 공통 (설정과 도구 함수만, 기법 코드는 두지 않는다)
    config.py            경로, 모델 이름, Qdrant 주소, 데이터 경로, 컬렉션 이름, 청크 크기
    tools.py             Qdrant 연결, 스냅샷 저장·복원, Document 변환, 결과 출력
  rag_modules/           차시 순으로 쌓이는 기법 함수 (노트북에서 처음 만든 코드와 같다)
    chunking.py          split_markdown (1-3)
    query_transform.py   QueryList·to_query_list (1-5), make_rewrite_chain·make_multi_query_chain (1-8)
    sparse.py            tokenize_ko (1-6)
    retrievers.py        make_bm25_retriever·make_hybrid_retriever (1-7), get_cross_encoder·make_reranker (1-8)
    pipeline.py          RAGConfig, advanced_rag (1-8)
  1.advanced_rag/
    01_*.ipynb ~ 08_*.ipynb  차시별 노트북 (정답 포함, 이 폴더에서 바로 실행)
    data/                원본 PDF, 기준 변환 MD, 정제 MD, SOURCE.md
```

## 공통 모듈 (common) 사용 규칙

| 구분 | 어디에 두는가 | 예 |
|---|---|---|
| 설정값 | `common/config.py` | `QDRANT_URL`, `LLM_MODEL`, `COLLECTION_DENSE`, `CHUNK_SIZE` |
| 기법과 관계없는 도구 함수 | `common/tools.py` | `get_client`, `ensure_collection`, `print_docs`, `format_docs` |
| 이 차시에서 처음 배우는 기법 | 노트북 안 | `split_markdown`, `tokenize_ko`, `make_hybrid_retriever`, `make_reranker`, `advanced_rag` |
| 앞 차시에서 배운 기법 | `rag_modules/`에서 불러오기 | `from rag_modules.retrievers import make_hybrid_retriever` |

- 모든 노트북의 첫 코드 셀(0절)은 같은 형식이다. 루트를 import 경로에 넣고, 이 차시에서 쓰는 이름만 불러온 뒤 `print_config()`로 설정을 확인한다.
- 도구 함수가 처음 나오는 차시에서는 노트북 안에서 직접 만든다. 1-1차시의 `make_point_id`, 1-3차시의 `create_snapshot`·`restore_snapshot`이 이에 해당한다. 다음 차시부터는 `common.tools`에서 불러온다.
- 1-2차시는 패키지 점검을 먼저 하므로 `common.tools`를 Qdrant 연결 셀에서 불러온다.
- 첫 셀에 `%autoreload 2`를 켜 두었으므로 `common/` 파일을 고치면 커널을 다시 시작하지 않아도 반영된다.
- 노트북에서 설정값을 다시 대입해도 `common/tools.py` 안의 함수에는 반영되지 않는다. 주소·경로를 바꾸려면 `common/config.py`나 루트 `.env`를 고친다.

## 노트북

| 차시 | 노트북 | 기법 | 출처 |
|---|---|---|---|
| 1-1 | `01_naive_rag_limits` | Naive RAG 한계 확인 | 1.advanced_rag_ai_trend/01 개작 |
| 1-2 | `02_env_and_pdf_to_md` | 환경 점검, PDF→Markdown, 정제 | 1.advanced_rag_ai_trend/02 개작 |
| 1-3 | `03_qdrant_rag_review` | Qdrant(Docker), 기준선, 스냅샷 | 5.modular_rag_manual/2-2 개작 |
| 1-4 | `04_query_rewriting_hyde` | Query Rewriting, HyDE | 1.advanced_rag_ai_trend/03 개작 |
| 1-5 | `05_multi_query` | Multi-Query (`MultiQueryRetriever` + 한국어 구조화 출력 체인) | 1.advanced_rag_ai_trend/04 개작 |
| 1-6 | `06_bm25_vs_dense` | BM25, 한국어 형태소 분석, `BM25Retriever` | 신규 |
| 1-7 | `07_hybrid_search_rrf` | RRF, `EnsembleRetriever` 하이브리드 검색 | 신규 (1.advanced_rag_ai_trend/04의 RRF 코드 활용) |
| 1-8 | `08_rerank_pipeline` | `CrossEncoderReranker`(BGE 다국어), `ContextualCompressionRetriever`, 파이프라인 | 1.advanced_rag_ai_trend/05 개작 |

## 노트북 셀 구성 원칙

- 셀 하나에는 설명 하나만 담는다. 함수 정의 셀과 실행 셀을 나눈다.
- 코드 셀은 20줄 안팎으로 유지한다. 함수 하나가 그보다 길면 함수 단위로 한 셀에 둔다.
- 모든 코드 셀 앞에는 무엇을 하는 셀인지 한두 줄 마크다운을 둔다.

## 실행 전 확인

1. `teaching_kit/환경점검가이드.md`의 점검표 통과
2. 루트에 `.env` 파일(OPENAI_API_KEY)이 있는지 확인 (`.env.example` 복사)
3. 루트에서 `docker compose up -d`
4. 루트에서 `uv run jupyter lab` 실행 후 `1.advanced_rag` 폴더의 노트북 열기
5. 예전 데이터(NIA 2026 전망)로 만든 `p1_aitrend_*` 컬렉션과 `checkpoints/part1/` 스냅샷이 남아 있으면 지운다. 남아 있으면 노트북이 예전 컬렉션을 그대로 재사용한다(`RECREATE = True`로 한 번 실행해도 된다).

## 차시 간 연결

```
1-1 p1_aitrend_pdf
1-2 IITP_..._CLEANED.md ──→ 1-3 p1_aitrend_dense + baseline_dense.jsonl
                                      ├→ 1-4, 1-5, 1-6 (검색 비교)
                                      └→ 1-7 EnsembleRetriever ───→ 1-8 advanced_rag() ──→ 파트2 평가
```

앞 차시를 끝내지 못했으면 `checkpoints/part1/`의 스냅샷으로 컬렉션이 자동 복원된다.
`common.tools.ensure_collection()`이 컬렉션 이름의 접두어(`p1_`)를 보고 `checkpoints/part1/`에서 스냅샷을 찾는다.
