"""API가 주고받는 값의 모양 (Pydantic 모델). Swagger 화면의 설명과 예시가 여기서 나온다."""

from typing import Literal

from pydantic import BaseModel, Field

# 5-6차시 RECIPES의 이름과 같아야 한다. 다른 값이 오면 FastAPI가 422 오류로 돌려보낸다
RecipeName = Literal["dense", "hybrid_rerank", "route", "route_expand", "full"]


class HealthResponse(BaseModel):
    """서버와 Qdrant 상태."""
    status: str = Field(description="모두 정상이면 ok, Qdrant에 문제가 있으면 error", examples=["ok"])
    collection: str = Field(description="검색에 쓰는 컬렉션 이름", examples=["p5_law_article"])
    points: int = Field(description="컬렉션에 든 조문 청크 수", examples=[117])


class RecipeInfo(BaseModel):
    """레시피 하나의 모듈 설정과 그래프 구조."""
    name: str = Field(description="레시피 이름", examples=["route"])
    config: dict = Field(description="ModularConfig 값 (어떤 모듈을 켰는가)")
    nodes: list[str] = Field(description="그래프에 끼워진 노드(모듈) 목록")


class GraphResponse(BaseModel):
    """레시피 하나의 그래프 그림."""
    recipe: str = Field(description="레시피 이름", examples=["route"])
    nodes: list[str] = Field(description="그래프에 끼워진 노드(모듈) 목록", examples=[["route_question", "retrieve", "generate"]])
    mermaid: str = Field(description="그래프 그림을 그리는 Mermaid 문자열")


class AskRequest(BaseModel):
    """질문 요청."""
    question: str = Field(min_length=2, description="법령에 대한 질문",
                          examples=["국내대리인을 지정해야 하는 매출액 기준은?"])
    recipe: RecipeName = Field(default="route", description="모듈 조합 이름. GET /recipes에서 고른다",
                               examples=["route"])


class AskResponse(BaseModel):
    """답변과 근거, 그래프가 지나간 길."""
    answer: str = Field(description="근거 조문을 적은 답변")
    sources: list[str] = Field(description="답변이 인용한 조문", examples=[["법 제36조", "시행령 제29조"]])
    route: str = Field(description="질문 분류 결과. 분류 모듈이 없는 레시피는 빈 값", examples=["duty"])
    refused: bool = Field(description="근거가 없어 답하지 않았으면 true")
    path: list[str] = Field(description="그래프에서 실행된 노드 순서",
                            examples=[["route_question", "retrieve", "rerank", "generate"]])
    llm_calls: int = Field(description="LLM 호출 횟수", examples=[2])
    seconds: float = Field(description="걸린 시간(초)", examples=[14.2])


class ArticleResponse(BaseModel):
    """조문 하나."""
    law: str = Field(description="법 또는 시행령", examples=["법"])
    article_no: str = Field(description="조문 번호", examples=["제31조"])
    title: str = Field(description="조문 제목")
    texts: list[str] = Field(description="조문 본문. 긴 조문은 항 단위로 나뉘어 있다")
