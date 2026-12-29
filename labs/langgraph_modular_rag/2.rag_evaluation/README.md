# 파트2 · RAG 평가 (2-1\~2-8차시)

파트1에서 만든 `advanced_rag()` 파이프라인을 평가셋으로 측정하고, 실패 원인을 찾아 최종 전략을 결정한다.
데이터는 파트1과 같은 IITP「2027 AI·ICT 10대 이슈」보고서이고, 컬렉션도 파트1의 `p1_aitrend_dense`를 그대로 쓴다.

> 파트2도 파트1과 같은 규칙을 따른다. 설정과 도구는 루트 `common/`에서, 앞 차시 기법 함수는 루트 `rag_modules/`에서 불러온다.
> 평가 함수는 처음 배우는 차시의 노트북에서 직접 만들고, 같은 코드가 `rag_modules/evaluation.py`, `rag_modules/indexing.py`에 들어 있다.

## 폴더

```
<프로젝트 루트>/
  common/                설정(config.py)과 연결·출력 도구(tools.py). 파트2 경로 EVAL_SET_PATH도 여기에 있다
  rag_modules/
    evaluation.py        2-1~2-4차시 평가 함수 (오류 유형, 평가셋, 검색 지표·ranx 표, LLM 채점)
    indexing.py          2-7차시 build_dense_collection()
  2.rag_evaluation/
    01_*.ipynb ~ 08_*.ipynb  차시별 노트북 (정답 포함, 이 폴더에서 바로 실행)
    09_ranx_ragas_evaluation.ipynb  강사 참고 노트북 (시간표 밖, ranx + RAGAS 통합 심화)
    data/eval_set.csv    평가셋 26문항 (질문, 유형, 참조 답변, 근거 문구)
```

## 차시별로 rag_modules에 더하는 함수

| 차시 | 노트북에서 직접 만드는 함수 | 다음 차시부터 |
|---|---|---|
| 2-1 | `contains_any`, `is_refusal`, `classify_case` | `rag_modules.evaluation`에서 불러온다 |
| 2-2 | `load_eval_set`, `find_gold_chunk_ids`, `save_eval_set` | 〃 |
| 2-3 | `hit_at_k`, `precision_at_k`, `recall_at_k`, `reciprocal_rank`, `retrieval_scores`, `run_retrieval_eval`, `make_qrels`, `make_run` (5절 ranx) | 〃 |
| 2-4 | `JudgeResult`, 채점 기준 3개, `make_judge_chain`, `make_judge_chains`, `judge_answer`, `run_answer_eval` | 〃 |
| 2-7 | `build_dense_collection` | `rag_modules.indexing`에서 불러온다 (파트3) |

## 노트북

| 차시 | 노트북 | 내용 | 비용 |
|---|---|---|---|
| 2-1 | `01_rag_evaluation_concept` | 평가 갈래, 오류 유형 A·B·C·D | 낮음 |
| 2-2 | `02_eval_dataset` | 평가셋 구성, LLM 초안, 근거 문구 검증 | 낮음 |
| 2-3 | `03_retrieval_metrics` | Hit@K, Precision@K, Recall@K, MRR, ranx로 같은 지표 계산·`compare()` 유의성 | 임베딩만 |
| 2-4 | `04_answer_quality_judge` | LLM 채점(Faithfulness, Relevancy, Correctness), 거부 정확도 | 중간 |
| 2-5 | `05_ragas_evaluation` | RAGAS 0.4.4, 직접 채점과 비교 | 중간 |
| 2-6 | `06_strategy_comparison` | 전략 4개 비교표, 그래프 | 높음 (약 10분) |
| 2-7 | `07_rag_tuning` | K, candidate_k, 청크 크기 | 임베딩 소액 |
| 2-8 | `08_failure_analysis_decision` | 실패 분석, 가중치 결정, 티치백 | 낮음 (문제 2만 임베딩·LLM 호출) |
| 참고 | `09_ranx_ragas_evaluation` | 강사 참고 노트북(시간표 밖). ranx 검색 평가와 RAGAS 답변 평가를 질문별로 합쳐 원인 진단 | 중간 |

## 평가셋 구성

| 유형 | 문항 | qid |
|---|---|---|
| 사실 | 7 | q01\~q07 |
| 수치 | 6 | q08\~q13 |
| 약어·고유명사 | 4 | q14\~q17 (RSI, KYA, ISAC, NTN) |
| 요약 | 5 | q18\~q22 |
| 문서외 | 4 | q23\~q26 |

정답 판정은 chunk_id가 아니라 **근거 문구**로 한다. 청크에 근거 문구가 들어 있으면 정답 청크다.
그래서 2-7차시에서 청크 크기를 바꿔도 같은 평가셋을 쓸 수 있다.
근거 문구 28개는 정제 파일(청크 41개)에서 모두 찾아지는 것을 확인했다. q11, q15는 정답 청크가 두 개다.

## 추가 패키지

```powershell
uv add "ragas==0.4.4" ranx pandas matplotlib
```

## 차시 간 연결

```
파트1 p1_aitrend_dense + advanced_rag()
  → 2-2 eval_set.csv
  → 2-3 검색 지표 / 2-4 LLM 채점 / 2-5 RAGAS
  → 2-6 retrieval_all.csv, answers_all.csv, summary.csv
  → 2-7 tuning.csv
  → 2-8 결정 기록, 교육 적용 계획서
```
