"""질의 변환: Query Rewriting(1-4차시), Multi-Query(1-5차시). 1-5차시와 1-8차시 노트북에서 만든 코드다.

QueryList, to_query_list는 1-5차시, 체인을 만드는 두 함수는 1-8차시에서 만든다.
다중 질의 검색 자체는 LangChain MultiQueryRetriever가 맡는다.

DOMAIN_NAME, DOMAIN_TERMS, PERSPECTIVES는 파트1~2 문서(IITP 2027 AI·ICT 10대 이슈 보고서)의 이름, 핵심 용어, 다중 질의 관점이다.
다른 문서에 쓸 때는 domain_name, domain_terms, perspectives 인자로 넘긴다. (pipeline.set_domain())
"""

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

# 사용: 내부(make_rewrite_chain, make_multi_query_chain)
DOMAIN_NAME = "AI·ICT 10대 이슈 보고서"

# 사용: 내부(make_rewrite_chain)
DOMAIN_TERMS = (
    "AX 생산성, 에이전틱 이코노미, AI 에이전트, 피지컬 AI, 휴머노이드, AGI, 재귀적 자기개선(RSI), "
    "AI 반도체, NPU, AI 데이터센터(AIDC), 전력, Task Cost, 토큰 효율, 공간컴퓨팅, AI 글래스, "
    "AI Native 6G, 사이버쉴드돔, AI 안전, 소버린 AI"
)

# 사용: 내부(make_multi_query_chain)
PERSPECTIVES = "산업(투자, 기업 도입, 생산성), 기술(에이전트, 반도체, 인프라), 정책(안전, 규제, AI 주권)"


def make_rewrite_chain(llm, domain_name=DOMAIN_NAME, domain_terms=DOMAIN_TERMS):
    """질문(문자열)을 받아 검색용 질의(문자열)를 돌려주는 체인.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    system_text = (
        f"당신은 {domain_name} 검색 질의를 다듬는 전문가다.\n"
        "사용자의 구어체·모호한 질문을 문서 검색에 적합한 명확한 질의로 바꾼다.\n"
        f"가능하면 다음 문서 용어를 활용한다: {domain_terms}\n"
        "재작성한 질의 한 문장만 출력한다."
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_text),
        ("human", "원본 질문: {question}"),
    ])
    return prompt | llm | StrOutputParser()


# 사용: 파트1(1-8)
class QueryList(BaseModel):
    """LLM이 이 형식에 맞춰 질의 목록을 돌려준다."""
    queries: list[str] = Field(description="서로 다른 관점의 검색 질의 목록")


def to_query_list(result):
    """QueryList에서 질의 목록(list[str])만 꺼낸다. MultiQueryRetriever는 질의 목록을 받는다.
    사용: 파트1(1-8)
    """
    return list(result.queries)  # 복사본을 넘긴다. 검색기가 이 목록에 원래 질문을 덧붙이기 때문이다


def make_multi_query_chain(llm, n=3, domain_name=DOMAIN_NAME, perspectives=PERSPECTIVES):
    """질문을 받아 서로 다른 관점의 검색 질의 n개(QueryList)를 돌려주는 체인.

    핵심: with_structured_output으로 list[str]을 바로 받으면
    줄바꿈으로 잘라 파싱하다 생기는 오류(번호나 설명 문장이 질의에 섞임)가 없다.
    사용: 로컬 참고 실습 전용(파트1~5에서는 쓰지 않음)
    """
    system_text = (
        f"당신은 {domain_name} 검색 전문가다.\n"
        f"주어진 질문을 서로 다른 관점의 검색 질의 {n}개로 바꾼다.\n"
        f"관점 예: {perspectives}.\n"
        "원래 질문을 그대로 반복하지 않는다."
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_text),
        ("human", "{question}"),
    ])
    return prompt | llm.with_structured_output(QueryList)
