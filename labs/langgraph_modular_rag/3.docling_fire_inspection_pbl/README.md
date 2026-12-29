# 파트3 · Docling PBL 공동주택 세대점검 매뉴얼 QA (3-1\~3-6차시)

소방청 「공동주택 세대점검 업무처리 매뉴얼」(37쪽)로 아파트 관리사무소 직원용 매뉴얼 QA 도우미를 만든다.

> **핵심 메시지: 읽지 못한 내용은 검색으로 찾을 수 없다. 다만 제대로 읽었다고 점수가 늘 오르는 것은 아니다.** 단계마다 다시 재고, 어떤 문항이 바뀌었는지 확인한다.

검색 설정(Dense 상위 3개)과 LLM은 끝까지 그대로 두고, 문서를 읽는 방법만 한 단계씩 바꾸며 같은 평가셋으로 점수를 잰다.

> 현재 정답(solution) 노트북만 있다. 수강생(student) 노트북은 코드가 확정된 뒤 만든다.

## 구성 원칙

- 설정·연결·출력은 루트 `common/`, 질문에 답하고 채점하는 공용 함수는 루트 `rag_modules/`에서 불러온다.
- 이 파트에서 만든 함수는 이 폴더의 `part3_tools.py`에 모아 두고 다음 차시가 불러온다. 코드는 노트북 셀과 같다.
- 파싱·OCR·그림 설명·청킹은 Docling 기능을 그대로 쓴다. 직접 만든 함수는 표 제목 연결과 제목 단계 정리뿐이다.
- 성적표 함수는 3-1차시에서 한 번 만들고, 이후 차시는 불러와서 쓴다.
- 오래 걸리는 전체 변환은 **샘플 1\~2쪽 직접 실행 → 미리 만든 전체 결과 불러오기** 두 셀로 나눴다.
- OCR 기준값·프롬프트 비교, 필터 검색, 재순위화는 `(선택)` 실습 또는 짧은 실습 문제로만 다룬다.

## 폴더

```
3.docling_fire_inspection_pbl/
  01~06_*.ipynb        정답 노트북 (3-1~3-6차시, 실행 결과 포함)
  part3_tools.py       이 파트에서 만든 함수 모음 (채점, Docling 결과 정리)
  data/
    공동주택_세대점검_업무처리_매뉴얼_2024.pdf   실습 문서 (공공누리 제1유형, SOURCE.md 참고)
    inspection_eval_set.csv                      평가셋 26문항
    SOURCE.md
  output/              미리 만든 변환 결과와 노트북 산출물
```

## 노트북

| 차시 | 노트북 | 내용 | 산출물 |
|---|---|---|---|
| 3-1 | `01_problem_and_baseline` | 문제 정의, PyPDF 기준선, 성적표 함수 | `p3_inspection_pypdf`, 성적표 ① |
| 3-2 | `02_docling_table` | Docling 기본 변환, 표 구조(TableFormer), 표 제목 연결 | 성적표 ② |
| 3-3 | `03_docling_ocr` | EasyOCR 한국어, 신뢰도 기준값, OCR 품질 확인 | 성적표 ③ |
| 3-4 | `04_docling_picture` | 비전 모델 직접 호출 → `PictureDescriptionApiOptions` | 성적표 ④ |
| 3-5 | `05_structure_chunking` | 제목 단계 정리, `HybridChunker`, 지식베이스, 검색 비교 | `p3_inspection_docling`, 스냅샷, 성적표 ⑤ |
| 3-6 | `06_manual_qa_and_report` | 근거 쪽 번호 답변, 성적표·그래프, 실패 문항 분석, 발표 | `answer_with_sources()`, `score_summary.csv` |

## 성적표 (2026-12-17 실행)

검색 Hit@3 (근거가 상위 3개 안에 있는 비율)

| 단계 | 본문 | 표 | 이미지 | 흐름도 | 전체 |
|---|---|---|---|---|---|
| ① PyPDF | 0.83 | 0.62 | 0.00 | 1.00 | 0.50 |
| ② 표 구조 | 0.50 | 0.62 | 0.00 | 1.00 | 0.42 |
| ③ +OCR | 0.50 | 0.88 | 0.50 | 1.00 | 0.67 |
| ④ +그림 설명 | 0.50 | 0.88 | 0.88 | 1.00 | 0.79 |
| ⑤ +구조 청킹 | 0.67 | 0.75 | 0.88 | 1.00 | **0.79** |

답변 정답률

| 단계 | 본문 | 표 | 이미지 | 흐름도 | 문서외 | 전체 |
|---|---|---|---|---|---|---|
| ① PyPDF | 0.83 | 0.50 | 0.00 | 1.00 | 1.00 | 0.50 |
| ② 표 구조 | 0.50 | 0.38 | 0.00 | 1.00 | 1.00 | 0.38 |
| ③ +OCR | 0.50 | 0.75 | 0.50 | 1.00 | 1.00 | 0.65 |
| ④ +그림 설명 | 0.50 | 0.75 | 0.62 | 1.00 | 1.00 | 0.69 |
| ⑤ +구조 청킹 | 0.67 | 0.62 | 0.88 | 1.00 | 1.00 | **0.77** |

- ①과 ⑤를 비교하면 크게 오르지만, **단계마다 늘 오르지는 않는다.** ②는 ①보다 조금 낮고, 표 유형의 Hit@3은 ⑤에서 ④보다 내려간다. 정답 청크가 상위 3개 밖으로 밀린 문항이 있기 때문이다.
- 여러 번 실행해도 검색 점수는 같았지만 답변 정답률은 조금씩 달랐다(캐시를 끄고 반복 채점한 전체 기준 ④ 0.62\~0.69, ⑤ 0.73\~0.77). LLM 답변이 실행마다 조금씩 다르기 때문이다.
- 문항이 26개뿐이고, 강사용 자료를 만들면서 문항 5개(b01, b02, b05, g04, g05)의 질문이나 근거 문구를 점수를 보며 다듬었다. 수업에서 흐름을 보는 용도이지 엄밀한 성능 평가는 아니다.

노트북 실행 시간(GPU RTX 3060, 미리 만든 변환 결과 사용): 3-1 84초 · 3-2 91초 · 3-3 94초 · 3-4 98초 · 3-5 85초 · 3-6 74초

Docling 변환은 GPU를 권장한다. GPU가 있으면 노트북이 알아서 GPU로 실행하고, 없으면 CPU로 실행한다. 걸리는 시간은 다음과 같다.

| 변환 | GPU (RTX 3060) | CPU |
|---|---|---|
| 표 10\~11쪽 / 37쪽 전체 | 15초 / 8초 | 20초 / 1분 7초 |
| OCR 24\~25쪽 / 37쪽 전체 | 14초 / 41초 | 30초 / 6분 36초 |
| 그림 설명 32쪽 / 37쪽 전체 | 16초 / 1분 15초 | 24초 / 7분 25초 |

샘플(앞의 값)은 첫 실행이라 모델을 읽는 시간이 들어 있고, 전체(뒤의 값)는 모델을 읽은 뒤에 쟀다.

## output 폴더

| 파일 | 내용 | 만든 곳 |
|---|---|---|
| `docling_table.json` | 37쪽 전체 변환 (표 구조, OCR 없음) | 미리 만듦 · 3-2 설정 |
| `docling_ocr.json` | 전체 변환 (표 구조 + OCR) | 미리 만듦 · 3-3 설정 |
| `docling_described.json` | 전체 변환 (표 구조 + OCR + 그림 설명) | 미리 만듦 · 3-4 설정 |
| `ocr_check.md` | 참고4(20\~37쪽) OCR 품질과 쪽별 내용 | 강사 확인 기록 |
| `pictures/` | 32쪽 완강기 그림 이미지 | 3-4 |
| `inspection_chunks.jsonl` | 구조 청크 | 3-5 |
| `score_1~5_*.csv` | 단계별 문항 채점 결과 | 3-1\~3-5 |
| `score_summary.csv`, `score_chart.png` | 완성된 성적표와 그래프 | 3-6 |

JSON 파일을 지우고 노트북을 실행하면 같은 설정으로 전체를 다시 변환한다. 걸리는 시간은 위 표의 '37쪽 전체' 값과 같다.

## 이 파트에서 불러 쓰는 코드

| 위치 | 이름 | 구분 |
|---|---|---|
| `common/config.py` | `INSPECTION_*`, `COLLECTION_INSPECTION_*`, `PART3_OUTPUT`, `VISION_MODEL` | 설정 |
| `part3_tools.py` | `split_pages`, `score_parsing`, `save_score`, `load_scores`, `show_scores` | 3-1차시에서 만듦 |
| `part3_tools.py` | `load_or_convert`, `add_table_titles`, `doc_to_pages` | 3-2차시에서 만듦 |
| `part3_tools.py` | `lift_headings`, `set_levels` | 3-5차시에서 만듦 |
| `rag_modules/evaluation.py` | `load_eval_set`, `contains_any`, `hit_at_k`, `is_refusal` | 공용 |
| `rag_modules/indexing.py` | `build_dense_collection` | 공용 |
| `rag_modules/pipeline.py` | `RAGConfig`, `retrieve_docs`, `advanced_rag`, `set_domain` | 공용 |

## 준비

```powershell
uv sync                                # docling[easyocr] 포함
# 레이아웃·표 모델 미리 받기(약 600MB, 이미 있으면 불러오기만 한다)
uv run --locked python -c "from docling.document_converter import DocumentConverter; from docling.datamodel.base_models import InputFormat; DocumentConverter().initialize_pipeline(InputFormat.PDF)"
```

EasyOCR 한국어 모델은 3-3차시 첫 실행 때 내려받는다. 그림 설명은 OpenAI API를 쓴다(`.env`의 `OPENAI_API_KEY`).

## 쪽 번호 규칙

평가셋과 노트북의 쪽 번호는 모두 **PDF 쪽 번호**(PDF 뷰어, Docling `prov.page_no`)다.

## 평가셋 설계 (26문항)

| 유형 | 문항 | 근거 위치 |
|---|---|---|
| 본문 | b01\~b06 | 10\~16쪽 문장 |
| 표 | t01\~t08 | 10\~11쪽 점검비율·계획 예시, 18쪽 외관점검표 |
| 이미지 | g01\~g08 | 24\~37쪽 안내 설명서. g01\~g04는 적힌 글자, g05\~g08은 그림·사진을 봐야 한다 |
| 흐름도 | f01\~f02 | 14쪽 불량 조치 흐름도 |
| 문서외 | x01\~x02 | 없음. 거부해야 정답이다 |

- `evidence`의 `|`는 '또는', `&`는 '한 청크에 모두 있어야 함'이다.
- 채점할 때 띄어쓰기는 무시한다. PyPDF가 글자 사이를 벌려 놓은 줄도 공평하게 채점하기 위해서다.
- 답변 채점은 근거 문구가 들어 있는지를 보는 간단한 방법이다. 표현이 다른 정답을 틀렸다고 볼 수 있으므로 실패 문항은 답변을 직접 읽는다.

## 차시 간 연결

```
3-1 p3_inspection_pypdf (기준선 ①)
3-2 docling_table.json ─→ 성적표 ②
3-3 docling_ocr.json ───→ 성적표 ③
3-4 docling_described.json → 성적표 ④ ─→ 3-5 inspection_chunks.jsonl → p3_inspection_docling (성적표 ⑤) ─→ 3-6 매뉴얼 QA·발표
```
