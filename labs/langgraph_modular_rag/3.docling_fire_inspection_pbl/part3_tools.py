"""파트3 도구 모음. 파트3 노트북에서 만든 함수를 다음 차시가 불러 쓰도록 모아 둔다.

함수 코드는 노트북 셀과 같다.

차시별 함수
    3-1  split_pages, remove_spaces, score_parsing, save_score, load_scores, show_scores
    3-2  load_or_convert, top_of, add_table_titles, doc_to_pages
    3-5  lift_headings, set_levels

사용 예 (노트북 0절에서 파트3 폴더와 프로젝트 루트를 import 경로에 넣은 뒤):
    from part3_tools import load_scores, score_parsing, show_scores
"""

import re

import pandas as pd
from docling_core.types.doc import DoclingDocument
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from common.config import PART3_OUTPUT
from rag_modules.evaluation import contains_any, hit_at_k, is_refusal  # 공용
from rag_modules.pipeline import RAGConfig, advanced_rag  # 공용


# ------------------------------------------------------------
# 3-1차시: 쪽별 글을 같은 크기로 나누기
# ------------------------------------------------------------
def split_pages(page_docs):
    """쪽별 Document를 500자 안팎 청크로 나누고 chunk_id를 붙인다."""
    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=80)
    chunks = []
    for chunk in splitter.split_documents(page_docs):
        if not chunk.page_content.strip():      # 글자가 없는 쪽은 건너뛴다
            continue
        chunk.metadata["chunk_id"] = len(chunks)
        chunks.append(chunk)
    return chunks


# ------------------------------------------------------------
# 3-1차시: 문항별 채점
# ------------------------------------------------------------
def remove_spaces(text):
    """공백과 줄바꿈을 모두 지운다. '5 0 % 이상'과 '50% 이상'을 같은 글자로 비교하기 위해서다."""
    return "".join(text.split())


def score_parsing(collection, eval_rows):
    """컬렉션 하나를 평가셋으로 채점해 문항별 결과 표를 돌려준다."""
    config = RAGConfig(name=collection, collection=collection, k=3)  # 핵심: 모든 단계가 같은 검색 설정을 쓴다
    results = []
    for row in eval_rows:
        output = advanced_rag(row["question"], config)
        if row["answerable"]:
            evidences = [remove_spaces(phrase) for phrase in row["evidence"]]
            contexts = [remove_spaces(text) for text in output["contexts"]]
            hit = hit_at_k(contexts, evidences, 3)
            # 질문에 나온 말은 답변에서 빠질 수 있으므로 질문과 답변을 이어 붙여 확인한다
            correct = contains_any(remove_spaces(row["question"] + output["answer"]), evidences)
        else:
            hit = None                                # 문서에 없는 질문은 찾을 근거가 없다
            correct = is_refusal(output["answer"])    # 거부하면 정답이다
        results.append({
            "qid": row["qid"], "유형": row["question_type"], "Hit@3": hit, "정답": int(correct),
            "질문": row["question"], "답변": output["answer"],
        })
    return pd.DataFrame(results)


# ------------------------------------------------------------
# 3-1차시: 단계별 결과 저장, 모아 보기
# ------------------------------------------------------------
def save_score(score_df, stage):
    """문항별 결과를 output/score_<단계>.csv로 저장한다. 예: stage='1_PyPDF'"""
    path = PART3_OUTPUT / f"score_{stage}.csv"
    score_df.to_csv(path, index=False, encoding="utf-8-sig")
    print("저장:", path.name)


def load_scores(last_step=5):
    """1단계부터 last_step단계까지 저장한 결과를 한 표로 이어 붙인다."""
    tables = []
    for step in range(1, last_step + 1):
        for path in PART3_OUTPUT.glob(f"score_{step}_*.csv"):
            table = pd.read_csv(path, encoding="utf-8-sig")
            table["단계"] = path.stem.replace("score_", "")
            tables.append(table)
    return pd.concat(tables, ignore_index=True)


def show_scores(scores, metric):
    """단계(행) × 질문 유형(열) 평균 점수 표를 만든다. metric은 'Hit@3' 또는 '정답'이다."""
    table = scores.pivot_table(index="단계", columns="유형", values=metric, aggfunc="mean")
    type_order = [t for t in ["본문", "표", "이미지", "흐름도", "문서외"] if t in table.columns]
    table = table[type_order]
    table["전체"] = scores.groupby("단계")[metric].mean()
    return table.round(2)


# ------------------------------------------------------------
# 3-2차시: Docling 결과 불러오기, 표 제목 연결, 쪽별 Markdown
# ------------------------------------------------------------
def load_or_convert(json_path, converter, pdf_path):
    """미리 만든 변환 결과(JSON)가 있으면 불러오고, 없으면 PDF 전체를 변환해 저장한다."""
    if json_path.exists():
        print("미리 만든 결과를 불러온다:", json_path.name)
        return DoclingDocument.load_from_json(json_path)

    print("PDF 전체를 변환한다. 몇 분 걸린다.")
    doc = converter.convert(str(pdf_path)).document
    doc.save_as_json(json_path)
    return doc


def top_of(doc, item):
    """글이나 표의 위치를 '쪽 맨 위가 0'인 좌표로 돌려준다."""
    prov = item.prov[0]
    page_height = doc.pages[prov.page_no].size.height
    return prov.bbox.to_top_left_origin(page_height)


def add_table_titles(doc):
    """표마다 같은 쪽에서 바로 위에 있는 글을 찾아 표 제목(caption)으로 연결한다."""
    for table in doc.tables:
        if table.captions:                      # Docling이 이미 제목을 찾은 표는 그대로 둔다
            continue
        page_no = table.prov[0].page_no
        table_top = top_of(doc, table).t
        nearest = None
        for text in doc.texts:
            if not text.prov or text.prov[0].page_no != page_no or not text.text.strip():
                continue
            bottom = top_of(doc, text).b
            if bottom > table_top + 3:          # 표보다 아래에 있는 글은 제목이 아니다
                continue
            if nearest is None or bottom > top_of(doc, nearest).b:
                nearest = text
        if nearest is not None:
            table.captions.append(nearest.get_ref())   # 핵심: 표와 제목이 항상 함께 나온다


def doc_to_pages(doc):
    """Docling 문서를 쪽별 Markdown Document로 바꾼다."""
    page_docs = []
    for page_no in sorted(doc.pages):
        markdown = doc.export_to_markdown(
            page_no=page_no, compact_tables=True, image_placeholder="",
            traverse_pictures=True,             # 핵심: 그림 안에서 찾은 글자도 함께 내보낸다
        )
        page_docs.append(Document(page_content=markdown, metadata={"page": page_no}))
    return page_docs


# ------------------------------------------------------------
# 3-5차시: 제목 경로 바로잡기
# ------------------------------------------------------------
def lift_headings(doc):
    """그림 안에 들어간 장 제목('3 점검자')을 그림 앞으로 꺼낸다."""
    for picture in doc.pictures:
        for ref in list(picture.children):
            item = ref.resolve(doc)
            if item.label.value != "section_header" or not re.match(r"\d ", item.text):
                continue
            siblings = picture.parent.resolve(doc).children
            picture.children.remove(ref)
            siblings.insert(siblings.index(picture.get_ref()), ref)
            item.parent = picture.parent


def set_levels(doc):
    """제목 모양을 보고 단계를 정한다. '2 대상'은 1단계, '1-1) 위치'는 3단계, 나머지는 2단계다."""
    for item in doc.texts:
        if item.label.value != "section_header":
            continue
        if re.match(r"\d-\d\)", item.text):
            item.level = 3
        elif re.match(r"(참고 )?\d[\s.]", item.text):
            item.level = 1
        else:
            item.level = 2
