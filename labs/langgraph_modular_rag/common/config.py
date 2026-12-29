"""공통 설정 (전 part 공통).

경로, 모델 이름, Qdrant 주소, 데이터 경로, 컬렉션 이름을 이 파일 한 곳에서 관리한다.
모델 이름과 Qdrant 주소는 프로젝트 루트의 .env 파일 값으로 덮어쓸 수 있다.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ------------------------------------------------------------
# 경로
# ------------------------------------------------------------
# 이 파일 위치: <프로젝트 루트>/common/config.py
ROOT = Path(__file__).resolve().parent.parent  # 프로젝트 루트 (.env, checkpoints, docker-compose.yml)
load_dotenv(ROOT / ".env", override=True)      # OPENAI_API_KEY 등을 읽는다
# OPENAI_BASE_URL을 빈 값으로 두면 요청이 실패하므로 지운다. (값이 있을 때만 대체 서비스로 보낸다)
if os.getenv("OPENAI_BASE_URL") == "":
    os.environ.pop("OPENAI_BASE_URL")

CACHE_DIR = ROOT / ".cache"            # 재순위화 모델 저장 위치 (.cache/huggingface)
CHECKPOINT_DIR = ROOT / "checkpoints"  # 파트별 스냅샷, 기준 결과 저장 위치 (checkpoints/part1 …)

# ------------------------------------------------------------
# 서비스와 모델 (.env 값이 있으면 그 값을 쓴다)
# ------------------------------------------------------------
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")

# LLM과 임베딩은 OpenAI API를 쓴다. 키는 루트 .env의 OPENAI_API_KEY에 넣는다.
# 다른 서비스(OpenRouter, Gemini, Ollama 등)로 바꾸는 방법은 teaching_kit/대체모델_가이드.md를 본다.
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-6-luna")
# gpt-6-luna는 추론 모델이다. 실습에서는 추론을 끄고(none) 일반 채팅 모델처럼 빠르고 싸게 쓴다.
# 추론 설정이 없는 모델로 바꾸면 .env에서 LLM_REASONING_EFFORT= 처럼 비워 둔다.
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "none")
VISION_MODEL = os.getenv("VISION_MODEL", LLM_MODEL)  # 그림 설명용(3-4차시). 그림 입력을 받는 모델이어야 한다
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
# 임베딩 벡터 길이(text-embedding-3-small은 1536). 임베딩 모델을 바꾸면 이 값도 바꾸고 컬렉션을 다시 만든다
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "1536"))
RERANK_MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3")  # 한국어를 읽는 다국어 Cross-Encoder 재순위화 모델

# ------------------------------------------------------------
# 파트1 · 1.advanced_rag (IITP 2027 AI·ICT 10대 이슈 보고서)
# ------------------------------------------------------------
PART1_DATA = ROOT / "1.advanced_rag" / "data"
AITREND_PDF = PART1_DATA / "IITP 선정, 2027 AI·ICT 10대 이슈 [AI·ICT Brief 2026-39호].pdf"  # 원본 PDF
AITREND_RAW_MD = PART1_DATA / "IITP_2027_AI_ICT_10대이슈_검수.md"     # 자동 변환 후 사람이 검수한 파일
AITREND_CLEAN_MD = PART1_DATA / "IITP_2027_AI_ICT_10대이슈_CLEANED.md"  # 정제 후 기준 파일

# Qdrant 컬렉션 이름. 접두어(p1_)가 스냅샷 폴더(checkpoints/part1)를 정한다.
COLLECTION_PDF = "p1_aitrend_pdf"        # 1-1차시: PDF 직접 로딩
COLLECTION_DENSE = "p1_aitrend_dense"    # 1-3차시: Markdown + Dense 벡터. 1-7차시 하이브리드(BM25는 메모리 색인)와 파트2도 이 컬렉션을 쓴다

# 청킹 기준값 (1-3차시). 2-7차시에서 이 값을 바꿔 가며 비교한다.
CHUNK_SIZE = 800
CHUNK_OVERLAP = 120

# ------------------------------------------------------------
# 파트2 · 2.rag_evaluation (파트1 데이터와 컬렉션을 그대로 평가한다)
# ------------------------------------------------------------
PART2_DATA = ROOT / "2.rag_evaluation" / "data"
EVAL_SET_PATH = PART2_DATA / "eval_set.csv"  # 평가셋 26문항 (정답은 근거 문구로 판정)
# 2-7차시 청크 크기 비교용 컬렉션: p2_aitrend_c400, p2_aitrend_c1200 (스냅샷은 checkpoints/part2)

# ------------------------------------------------------------
# 파트3 · 3.docling_fire_inspection_pbl (소방청 공동주택 세대점검 업무처리 매뉴얼)
# ------------------------------------------------------------
PART3_DATA = ROOT / "3.docling_fire_inspection_pbl" / "data"
PART3_OUTPUT = ROOT / "3.docling_fire_inspection_pbl" / "output"   # Docling 변환 결과, 그림, 청크, 성적표 저장 위치
INSPECTION_PDF = PART3_DATA / "공동주택_세대점검_업무처리_매뉴얼_2024.pdf"
INSPECTION_EVAL_SET_PATH = PART3_DATA / "inspection_eval_set.csv"
INSPECTION_DOMAIN_NAME = "소방청 공동주택 세대점검 업무처리 매뉴얼"
INSPECTION_DOMAIN_TERMS = (
    "세대점검, 원격점검, 작동점검, 종합점검, 최초점검, 사용승인일, 점검비율, 잔여 세대, 관리업자, 관리자, 입주민, "
    "외관점검표, 세대점검 현황표, 이행계획서, 이행완료 보고, 과태료, 소화기, 자동확산소화기, 주방자동소화장치, "
    "감지기, 가스누설경보기, 완강기, 대피공간, 경량칸막이"
)
INSPECTION_PERSPECTIVES = "대상·시기(점검 대상, 주기, 점검비율), 절차(점검 방법, 불량 조치, 이행완료 보고), 서류·벌칙(점검표, 현황표, 보관 기간, 과태료)"
COLLECTION_INSPECTION_PYPDF = "p3_inspection_pypdf"      # 3-1차시: PyPDF 기준선
COLLECTION_INSPECTION_DOCLING = "p3_inspection_docling"  # 3-5차시: 표 + OCR + 그림 설명 + 구조 청킹 (3-6차시가 쓴다)

# ------------------------------------------------------------
# 파트7 · 7.docling_manual_pbl (제품 매뉴얼, 로컬 참고 파트용: git 공유에서 제외)
# ------------------------------------------------------------
PART7_DATA = ROOT / "7.docling_manual_pbl" / "data"
PART7_OUTPUT = ROOT / "7.docling_manual_pbl" / "output"   # Docling 변환 결과, 그림, 청크 저장 위치
MANUAL_PDF = PART7_DATA / "AP-2425H_사용설명서_내수용_001_(25.07.17).pdf"
MANUAL_EVAL_SET_PATH = PART7_DATA / "manual_eval_set.csv"
MANUAL_DOMAIN_NAME = "코웨이 공기청정기 AP-2425H 사용설명서"
MANUAL_DOMAIN_TERMS = (
    "프리필터, 에어매칭필터, 탈취필터, 초미세먼지 집진필터, 필터 교체 주기, 필터 리셋, "
    "자동모드, 취침모드, 에코모드, 수동모드, 무음모드, 풍량, 오염도 센서, PM 2.5, PM 10, "
    "에러 코드, 서비스 요청 전 확인 사항, 제품 규격, 보증기간"
)
MANUAL_PERSPECTIVES = "증상(에러 코드, 표시등, 소음), 사용법(모드, 버튼, 설정), 관리(필터 교체, 청소, 규격·보증)"
COLLECTION_MANUAL_PYPDF = "p7_manual_pypdf"      # 7-1차시: PyPDF 기준선
COLLECTION_MANUAL_DOCLING = "p7_manual_docling"  # 7-6차시: Docling 구조 청킹 + 그림 설명

# ------------------------------------------------------------
# 파트4 · 4.langgraph_workflow (LangGraph 기초 + 웹 검색 도구)
# ------------------------------------------------------------
PART4_DATA = ROOT / "4.langgraph_workflow" / "data"
WEB_QUESTIONS_PATH = PART4_DATA / "web_questions.csv"   # 4-6차시: 질문 12개와 정답 경로

# 웹 검색 도구 (4-4차시). Tavily 키(TAVILY_API_KEY)가 있으면 Tavily, 없으면 DuckDuckGo(키 불필요)를 쓴다.
# .env의 WEB_SEARCH_PROVIDER로 직접 고를 수도 있다: auto | tavily | duckduckgo
WEB_SEARCH_PROVIDER = os.getenv("WEB_SEARCH_PROVIDER", "auto")
if WEB_SEARCH_PROVIDER == "auto":
    if os.getenv("TAVILY_API_KEY"):
        WEB_SEARCH_PROVIDER = "tavily"
    else:
        WEB_SEARCH_PROVIDER = "duckduckgo"


# ------------------------------------------------------------
# 파트5 · 5.modular_rag_law_pbl (인공지능 기본법 + 시행령)
# ------------------------------------------------------------
PART5_DATA = ROOT / "5.modular_rag_law_pbl" / "data"
LAW_ACT_XML = PART5_DATA / "AI기본법_법률_2026-07-21시행.xml"           # 법률 (강의 시점에 시행 중)
LAW_DECREE_XML = PART5_DATA / "AI기본법_시행령_2026-08-20시행.xml"      # 시행령 (강의 시점에 시행 중)
LAW_ACT_NEXT_XML = PART5_DATA / "AI기본법_법률_2027-04-21시행예정.xml"  # 공포 후 시행 전인 개정 법률 (5-2차시 실습 문제)
LAW_EVAL_SET_PATH = PART5_DATA / "law_eval_set.csv"
LAW_DOMAIN_NAME = "인공지능 기본법(인공지능 발전과 신뢰 기반 조성 등에 관한 기본법)과 시행령"
LAW_DOMAIN_TERMS = (
    "인공지능사업자, 인공지능개발사업자, 인공지능이용사업자, 이용자, 영향받는 자, 고영향 인공지능, "
    "생성형 인공지능, 투명성 확보 의무, 사전 고지, 표시, 안전성 확보 의무, 누적 연산량, 영향평가, "
    "국내대리인, 사실조사, 과태료, 국가인공지능전략위원회, 인공지능안전연구소, 학습용데이터, 대통령령"
)
LAW_PERSPECTIVES = "의무(사업자가 해야 할 일), 기준·절차(시행령의 수치·기한·서류), 제재(사실조사, 과태료)"
COLLECTION_LAW5 = "p5_law_article"       # 5-2차시: 조문 단위 청킹 + 조문 메타데이터

# ------------------------------------------------------------
# 파트6 · 6.agentic_rag_law_pbl (로컬 참고 파트용: git 공유에서 제외. 법령 문서는 파트5와 같다: LAW_* 상수를 함께 쓴다)
# ------------------------------------------------------------
PART6_DATA = ROOT / "6.agentic_rag_law_pbl" / "data"
COLLECTION_LAW_NAIVE = "p6_law_naive"    # 예전 6-1차시용(글자 수 청킹)
COLLECTION_LAW = "p6_law_article"        # 6-2차시: 조문 단위 청킹 + 조문 메타데이터


def print_config():
    """주요 설정값과 API 키 설정 여부를 출력한다."""
    print("ROOT           :", ROOT)
    print("QDRANT_URL     :", QDRANT_URL)
    print("LLM_MODEL      :", LLM_MODEL)
    print("EMBEDDING_MODEL:", EMBEDDING_MODEL)
    if os.getenv("OPENAI_API_KEY"):
        print("OPENAI_API_KEY : 설정됨")
    else:
        print("OPENAI_API_KEY : 없음 → 루트 .env 파일 확인")
    if os.getenv("OPENAI_BASE_URL"):
        print("OPENAI_BASE_URL:", os.getenv("OPENAI_BASE_URL"), "(대체 서비스 사용 중)")
