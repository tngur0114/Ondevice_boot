"""RAG 평가 도구. 파트2(2-1~2-7차시) 노트북에서 처음 만든 코드와 같다.

정답 판정 기준 = 근거 문구(evidence)
    평가셋의 각 질문에는 "정답 근거가 되는 짧은 문구"가 들어 있다.
    검색된 청크에 이 문구가 들어 있으면 정답 청크로 본다.
    chunk_id 대신 문구로 판정하므로, 청크 크기를 바꿔도(2-7차시) 같은 평가셋을 그대로 쓸 수 있다.

차시별 함수
    2-1  contains_any, is_refusal, classify_case
    2-2  load_eval_set, save_eval_set, find_gold_chunk_ids
    2-3  hit_at_k, precision_at_k, recall_at_k, reciprocal_rank, retrieval_scores, run_retrieval_eval,
         make_qrels, make_run (5절 ranx 검색 평가)
    2-4  JudgeResult, 채점 기준 3개, make_judge_chain, make_judge_chains, judge_answer, run_answer_eval
"""

import csv

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field
from ranx import Run

from common.config import EVAL_SET_PATH
from rag_modules.pipeline import NO_ANSWER, advanced_rag, retrieve_docs


# ------------------------------------------------------------
# 2-1차시: 정답 청크 판정, 응답 거부 판정, 오류 유형 분류
# ------------------------------------------------------------
def contains_any(text, evidences):
    """text 안에 근거 문구가 하나라도 있으면 True.

    '조각1&조각2'처럼 &로 이은 문구는 조각이 모두 같은 text 안에 있어야 찾은 것으로 본다.
    사용: 파트2(2-2, 2-3), 파트3(3-1, part3_tools.py)
    """
    for phrase in evidences:
        parts = phrase.split("&")
        if all(part.strip() in text for part in parts):  # 핵심: & 조각이 모두 있어야 한다
            return True
    return False


def is_refusal(answer):
    """답변이 '문서에서 확인할 수 없습니다' 류의 응답 거부인지 확인한다.
    사용: 파트2(2-4, 2-8, 2-9), 파트3(3-1, part3_tools.py), 파트5(5-6, api/main.py)
    """
    return NO_ANSWER in answer  # 핵심: 1-8차시 답변 프롬프트가 쓰는 거부 문구를 그대로 찾는다


def classify_case(answerable, hit, refused):
    """질문 하나의 결과를 오류 유형으로 분류한다.

    B 근거 무시는 답변 내용을 읽어 봐야 하므로 여기서는 '검색 성공'으로 남긴다. (2-4차시 채점으로 판단)
    사용: 파트2(2-4, 2-8), 파트5(5-7, tests/test_law_modules.py)
    """
    if not answerable:            # 문서에 없는 질문
        if refused:
            return "정상 거부"
        return "C 거부 실패"
    if not hit:                   # 답이 있는데 정답 청크를 못 찾음
        return "A 검색 실패"
    if refused:                   # 정답 청크를 찾았는데 거부함
        return "D 과잉 거부"
    return "검색 성공"


# ------------------------------------------------------------
# 2-2차시: 평가셋 읽기·쓰기, 정답 청크 찾기
# ------------------------------------------------------------
def load_eval_set(path=EVAL_SET_PATH):
    """평가셋 CSV를 읽어 질문 목록(사전 리스트)으로 돌려준다.

    evidence 칸은 근거 문구 여러 개를 '|'로 구분해 적는다. 문서외 질문은 비워 둔다.
    사용: 파트2(2-3, 2-4, 2-5, 2-6, 2-7, 2-8, 2-9), 파트3(3-1, 3-2, 3-3, 3-4, 3-5, 3-6), 파트5(5-1, 5-3, 5-7, tests/test_law_modules.py)
    """
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            evidences = []
            for phrase in row["evidence"].split("|"):
                if phrase.strip():
                    evidences.append(phrase.strip())
            row["evidence"] = evidences
            row["answerable"] = len(evidences) > 0  # 핵심: 근거 문구가 없으면 '문서에 없는 질문'
            rows.append(row)
    return rows


def save_eval_set(rows, path):
    """질문 목록을 CSV로 저장한다. 엑셀에서 열어도 한글이 깨지지 않게 utf-8-sig로 저장한다.
    사용: 없음
    """
    columns = ["qid", "question_type", "question", "reference_answer", "evidence"]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "qid": row["qid"],
                "question_type": row["question_type"],
                "question": row["question"],
                "reference_answer": row["reference_answer"],
                "evidence": " | ".join(row["evidence"]),
            })
    print("저장:", path, f"({len(rows)}문항)")


def find_gold_chunk_ids(evidences, docs):
    """근거 문구가 들어 있는 청크의 chunk_id 목록을 찾는다.
    사용: 파트2(2-3, 2-9)
    """
    gold_ids = []
    for doc in docs:
        if contains_any(doc.page_content, evidences):
            gold_ids.append(doc.metadata["chunk_id"])
    return gold_ids


# ------------------------------------------------------------
# 2-3차시: 검색 평가 지표
# ------------------------------------------------------------
def hit_at_k(texts, evidences, k):
    """Hit@K: 상위 k개 안에 정답 청크가 하나라도 있으면 1, 없으면 0.
    사용: 파트2(2-4, 2-8), 파트3(3-1, part3_tools.py), 파트5(5-3, 5-7, tests/test_law_modules.py)
    """
    for text in texts[:k]:
        if contains_any(text, evidences):
            return 1
    return 0


def precision_at_k(texts, evidences, k):
    """Precision@K: 상위 k개 중 정답 청크의 비율. (가져온 것 중 맞은 것)
    사용: 내부(retrieval_scores)
    """
    top = texts[:k]
    if len(top) == 0:
        return 0.0
    correct = 0
    for text in top:
        if contains_any(text, evidences):
            correct += 1
    return correct / len(top)         # 핵심: 분모는 '가져온 개수'


def recall_at_k(texts, evidences, k):
    """Recall@K: 근거 문구 중 상위 k개 안에서 찾은 비율. (찾아야 할 것 중 찾은 것)
    사용: 내부(retrieval_scores)
    """
    joined = "\n".join(texts[:k])
    found = 0
    for phrase in evidences:
        if phrase in joined:
            found += 1
    return found / len(evidences)     # 핵심: 분모는 '찾아야 할 근거 개수'


def reciprocal_rank(texts, evidences):
    """RR: 첫 정답 청크가 r번째에 있으면 1/r. 없으면 0. 평균을 내면 MRR이 된다.
    사용: 내부(retrieval_scores)
    """
    rank = 1
    for text in texts:
        if contains_any(text, evidences):
            return 1 / rank
        rank += 1
    return 0.0


def retrieval_scores(texts, evidences, k):
    """네 가지 검색 지표를 한 번에 계산한다.
    사용: 내부(run_retrieval_eval)
    """
    return {
        f"hit@{k}": hit_at_k(texts, evidences, k),
        f"precision@{k}": precision_at_k(texts, evidences, k),
        f"recall@{k}": recall_at_k(texts, evidences, k),
        "mrr": reciprocal_rank(texts[:k], evidences),
    }


def run_retrieval_eval(rows, config, k):
    """평가셋의 '답이 있는 질문'마다 검색만 실행하고 검색 지표를 계산한다. 답변은 만들지 않는다.
    사용: 파트2(2-6, 2-7)
    """
    results = []
    for row in rows:
        if not row["answerable"]:
            continue  # 문서에 없는 질문은 정답 청크가 없으므로 검색 평가에서 뺀다

        retrieved = retrieve_docs(row["question"], config)  # 핵심: 검색만 한다 (답변 생성 없음)
        texts = []
        for doc in retrieved["docs"]:
            texts.append(doc.page_content)

        record = {
            "qid": row["qid"],
            "question_type": row["question_type"],
            "strategy": config.name,
        }
        record.update(retrieval_scores(texts, row["evidence"], k))
        results.append(record)
    return results


# ------------------------------------------------------------
# 2-4차시: 답변 평가 (LLM이 채점한다)
# ------------------------------------------------------------
# 사용: 내부(make_judge_chain)
class JudgeResult(BaseModel):
    """채점 LLM이 이 형식으로 답한다."""
    score: int = Field(description="1~5점. 5점이 가장 좋다.")
    reason: str = Field(description="점수를 준 이유 한두 문장")


# 사용: 내부(make_judge_chains)
FAITHFULNESS_RULE = (
    "답변의 모든 내용이 [검색 문서]에 근거하는지 평가한다.\n"
    "5점: 모든 문장이 문서로 뒷받침된다 / 3점: 일부 문장이 문서에 없다 / 1점: 대부분 문서에 없거나 문서와 반대다."
)
# 사용: 내부(make_judge_chains)
RELEVANCY_RULE = (
    "답변이 [질문]에 직접 답하는지 평가한다. 정답 여부는 보지 않는다.\n"
    "5점: 질문에 정확히 답한다 / 3점: 부분적으로 답하거나 군더더기가 많다 / 1점: 질문과 관계없다."
)
# 사용: 내부(make_judge_chains)
CORRECTNESS_RULE = (
    "답변이 [참조 답변]과 같은 내용을 담고 있는지 평가한다.\n"
    "5점: 핵심 내용이 모두 일치한다 / 3점: 일부만 일치한다 / 1점: 틀리거나 핵심이 빠졌다."
)


def make_judge_chain(llm, rule):
    """채점 기준(rule) 하나에 대한 채점 체인을 만든다.
    사용: 내부(make_judge_chains)
    """
    prompt = ChatPromptTemplate.from_messages([
        ("system", "당신은 RAG 시스템의 답변을 채점하는 평가자다.\n" + rule),
        ("human",
         "[질문]\n{question}\n\n[검색 문서]\n{contexts}\n\n"
         "[참조 답변]\n{reference}\n\n[답변]\n{answer}"),
    ])
    # 핵심: 점수(int)와 이유(str)를 구조화 출력으로 받는다. 숫자만 출력하게 하고 파싱하는 것보다 안정적이다.
    return prompt | llm.with_structured_output(JudgeResult)


def make_judge_chains(llm):
    """세 가지 채점 체인을 사전으로 묶어 돌려준다.
    사용: 파트2(2-5, 2-6)
    """
    return {
        "faithfulness": make_judge_chain(llm, FAITHFULNESS_RULE),
        "relevancy": make_judge_chain(llm, RELEVANCY_RULE),
        "correctness": make_judge_chain(llm, CORRECTNESS_RULE),
    }


def judge_answer(judge_chains, question, answer, contexts, reference):
    """세 가지 기준으로 채점하고 {기준: 점수} 사전을 돌려준다.
    사용: 파트2(2-5)
    """
    inputs = {
        "question": question,
        "answer": answer,
        "contexts": "\n\n".join(contexts),
        "reference": reference,
    }
    scores = {}
    for name, chain in judge_chains.items():
        result = chain.invoke(inputs)
        scores[name] = result.score
    return scores


def run_answer_eval(rows, config, judge_chains):
    """평가셋의 질문마다 답변을 만들고, 오류 유형과 채점 결과를 기록한다.
    사용: 파트2(2-6)
    """
    results = []
    for row in rows:
        output = advanced_rag(row["question"], config)
        refused = is_refusal(output["answer"])

        hit = 0
        if row["answerable"]:
            hit = hit_at_k(output["contexts"], row["evidence"], len(output["contexts"]))

        record = {
            "qid": row["qid"],
            "question_type": row["question_type"],
            "strategy": config.name,
            "question": row["question"],
            "answer": output["answer"],
            "refused": refused,
            "hit": hit,
            "case": classify_case(row["answerable"], hit, refused),
            "total_sec": output["timings"]["total"],
            "input_tokens": output["input_tokens"],
            "llm_calls": output["llm_calls"],
        }

        # 핵심: 답이 있는 질문에 실제로 답했을 때만 채점한다. (거부한 답변은 채점할 내용이 없다)
        if row["answerable"] and not refused:
            scores = judge_answer(judge_chains, row["question"], output["answer"],
                                  output["contexts"], row["reference_answer"])
            record.update(scores)

        results.append(record)
    return results


# ------------------------------------------------------------
# 2-3차시 5절: ranx 검색 평가 (정답 표와 검색 결과 표)
# ------------------------------------------------------------
def make_qrels(rows, docs):
    """평가셋의 근거 문구로 ranx용 정답 표(qrels)를 만든다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    qrels = {}
    for row in rows:
        if not row["answerable"]:
            continue  # 문서외 질문은 검색 평가에서 뺀다
        gold = {}
        for chunk_id in find_gold_chunk_ids(row["evidence"], docs):
            gold[str(chunk_id)] = 1   # 핵심: ranx는 ID를 문자열로 받는다
        qrels[row["qid"]] = gold
    return qrels


def make_run(rows, config):
    """평가셋의 답이 있는 질문마다 검색만 실행해 ranx Run을 만든다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    run_dict = {}
    for row in rows:
        if not row["answerable"]:
            continue
        retrieved = retrieve_docs(row["question"], config)   # 답변은 만들지 않는다
        ranking = {}
        rank = 1
        for doc in retrieved["docs"]:
            ranking[str(doc.metadata["chunk_id"])] = 1 / rank   # 핵심: 순위만 남긴다
            rank += 1
        run_dict[row["qid"]] = ranking
    return Run(run_dict, name=config.name)
