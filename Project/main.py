"""전세보증금 반환 절차 내비게이터의 웹 서버. 답변은 rag.py가 만들고, 여기서는 주고받는 일만 한다."""

import logging
import re
import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from starlette.formparsers import MultiPartParser

import followup
import rag
import report
import storage
import vision

logger = logging.getLogger("uvicorn.error")  # 서버 화면에 함께 나오게 한다

# ===== 1. 안내 문구 =====
# 오류가 나도 사용자가 무엇을 하면 되는지 알 수 있게 쉬운 말로 적는다.
EMPTY_QUESTION = "질문을 입력해 주세요."
LONG_QUESTION = "질문은 1,000자까지 쓸 수 있습니다."
EMPTY_SITUATION = "확인한 상황을 하나 이상 넣어 주세요. 예: 만기일, 보증금"
WRONG_FORMAT = "보낸 내용의 모양이 맞지 않습니다. 항목 이름과 값을 확인해 주세요."
NOT_CONFIRMED = "값을 서류와 비교해 확인한 뒤 확인 버튼을 눌러 주세요. 확인한 값만 안내에 쓸 수 있습니다."
TYPE_YOURSELF = "만기일, 보증금, 권리관계를 직접 입력해 주세요."
BIG_PHOTO = f"사진은 10MB까지 올릴 수 있습니다. 더 작은 사진을 올리거나 {TYPE_YOURSELF}"
WRONG_PHOTO = f"계약서나 등기부의 JPG, PNG 사진을 올려 주세요. 읽을 수 없으면 {TYPE_YOURSELF}"
PHOTO_ERROR = f"지금은 사진을 읽을 수 없습니다. {TYPE_YOURSELF}"
YES_NO = "예/아니오 항목은 true, false, null 중 하나로 보내 주세요."
MODEL_ERROR = "지금은 답변을 만들 수 없습니다. 잠시 후 다시 시도해 주세요."
NO_SESSION = "상담을 찾을 수 없습니다. 상담 번호를 확인하거나 새 상담을 시작해 주세요."
ENDED = "끝난 상담에는 더 질문할 수 없습니다. 새 상담을 시작해 주세요. 새 상담에서 \"지난번에 이어서\"라고 물으면 이 상담을 이어 갑니다."
NOT_ENDED = "아직 끝나지 않은 상담입니다. 상담을 끝내면 요약 PDF를 받을 수 있습니다."
CONFIRM_LAST = "지난 상담에서 확인한 상황입니다. 지금도 맞나요? 바뀐 것은 고치고 확인을 눌러 주세요. 확인하기 전에는 안내에 쓰지 않습니다."
SERVER_ERROR = "서버에 문제가 생겼습니다. 잠시 후 다시 시도해 주세요."
FIELD_MESSAGES = {
    "end_date": "만기일은 2026-11-30처럼 실제로 있는 날짜로 적어 주세요.",
    "deposit": "보증금은 원 단위의 숫자로 적어 주세요. 예: 230000000",
    "rights": "권리관계는 500자 이내의 글자로 적어 주세요.",
    "notified_2months_before": YES_NO,
    "landlord_reachable": YES_NO,
    "still_living": YES_NO,
    "planning_to_move": YES_NO,
    "confirmed": NOT_CONFIRMED,
    "photo": WRONG_PHOTO,
}


# ===== 2. 받는 값의 모양 =====
# 틀린 값이 검색까지 가지 않게 여기서 먼저 거른다.
# 모르는 항목 이름도 막는다. 이름을 잘못 적으면 값이 조용히 빠져서 틀린 안내가 나올 수 있기 때문이다.
class Situation(BaseModel):
    """사용자가 확인한 상황. 모르는 값은 비우거나 null로 보낸다. false는 '아니오'라는 뜻이다."""
    model_config = ConfigDict(extra="forbid")

    notified_2months_before: StrictBool | None = Field(None, description="만기 2개월 전까지 끝내겠다고 알렸는지")
    landlord_reachable: StrictBool | None = Field(None, description="집주인과 연락이 되는지")
    still_living: StrictBool | None = Field(None, description="아직 그 집에 사는지")
    planning_to_move: StrictBool | None = Field(None, description="이사할 예정인지")
    end_date: str | None = Field(None, description="계약 만기일. 예: 2026-11-30")
    deposit: int | None = Field(None, strict=True, gt=0, le=100_000_000_000, description="보증금(원). 쉼표 없는 숫자")
    rights: str | None = Field(None, max_length=500, description="등기부에 지금 있는 권리. 없으면 '없음'")

    @field_validator("end_date", "rights", mode="before")
    @classmethod
    def empty_to_none(cls, value):
        """화면의 빈 입력칸은 빈 글자로 오므로 '모름'으로 바꾼다."""
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("end_date")
    @classmethod
    def check_date(cls, value):
        """2026-11-30 모양이고 실제로 있는 날짜인지 본다."""
        if value is None:
            return None
        if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("날짜 모양이 아님")
        date.fromisoformat(value)
        return value


# 사진에서 읽은 값이 확인 없이 안내로 넘어가지 못하게 한다.
# 화면의 "확인" 버튼을 눌렀을 때만 confirmed를 true로 보낸다. 빠지거나 false이면 서버가 받지 않는다.
CONFIRMED = Field(False, validate_default=True, description="사용자가 상황 값을 직접 확인했는지. 상황을 보낼 때는 꼭 true")


def check_confirmed(value, info):
    """상황을 보냈는데 확인했다는 표시가 없으면 막는다."""
    situation = info.data.get("situation")
    if situation and situation.model_dump(exclude_none=True) and value is not True:
        raise ValueError("확인하지 않음")
    return value


class BaseRequest(BaseModel):
    """모든 요청에 함께 오는 값. session_id를 보내면 그 상담을 이어 가고, 없으면 새 상담을 시작한다."""
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field("demo_user", max_length=50)
    session_id: str | None = Field(None, max_length=50)

    @field_validator("user_id", mode="before")
    @classmethod
    def default_user(cls, value):
        """user_id가 비어 있으면 demo_user를 쓴다."""
        return value if value not in (None, "") else "demo_user"


EXAMPLE_SITUATION = {"landlord_reachable": False, "still_living": True, "planning_to_move": True, "end_date": "2026-11-30", "deposit": 230000000}


class GuideRequest(BaseRequest):
    model_config = ConfigDict(json_schema_extra={"example": {"situation": EXAMPLE_SITUATION, "confirmed": True}})

    situation: Situation
    confirmed: StrictBool = CONFIRMED
    check_confirm = field_validator("confirmed")(check_confirmed)

    @field_validator("situation")
    @classmethod
    def check_not_empty(cls, value):
        """안내하려면 상황이 하나는 있어야 한다."""
        if not value.model_dump(exclude_none=True):
            raise ValueError("빈 상황")
        return value


class ChatRequest(BaseRequest):
    model_config = ConfigDict(json_schema_extra={
        "example": {"question": "먼저 이사 가도 되나요?", "situation": EXAMPLE_SITUATION, "confirmed": True}})

    question: str = Field(max_length=1000)
    situation: Situation | None = None
    confirmed: StrictBool = CONFIRMED
    check_confirm = field_validator("confirmed")(check_confirmed)

    @field_validator("question")
    @classmethod
    def check_question(cls, value):
        """앞뒤 공백을 지우고, 빈 질문은 받지 않는다."""
        if not value.strip():
            raise ValueError("빈 질문")
        return value.strip()


# ===== 3. 돌려주는 값의 모양 =====
# /guide와 /chat이 같은 모양을 쓴다. 그래서 화면도 같은 코드로 보여줄 수 있다.
class Cards(BaseModel):
    """화면의 카드. 내용이 없는 칸은 보내지 않는다."""
    todo: list[str] | None = Field(None, description="할 일")
    caution: list[str] | None = Field(None, description="주의")
    tips: list[str] | None = Field(None, description="알아 두세요")
    documents: list[str] | None = Field(None, description="모두 내는 서류")
    documents_if: list[str] | None = Field(None, description="해당하는 경우만 내는 서류")


class Step(Cards):
    key: str
    title: str
    when: str | None = Field(None, description="언제 하는지")


class Answer(Cards):
    summary: str = Field(description="한 줄 답")
    order_reasons: list[str] | None = Field(None, description="단계의 순서를 바꾼 이유")
    steps: list[Step] | None = Field(None, description="단계별 안내")
    reasons: list[str] | None = Field(None, description="받을 금액이 달라지는 이유")


class Fact(BaseModel):
    label: str
    value: str


class Choice(BaseModel):
    label: str
    question: str


class Source(BaseModel):
    number: int
    id: str
    document: str
    section: str
    date: str
    date_type: str
    url: str


class Timing(BaseModel):
    """걸린 시간(초)과 초당 토큰 수. 답변을 만들지 않았으면 ttft와 tokens_per_second는 null이다."""
    classify: float
    search: float
    rerank: float
    answer: float
    ttft: float | None
    total: float
    tokens_per_second: float | None


class SituationToConfirm(BaseModel):
    """지난 상담에서 확인한 상황. 사용자가 다시 확인해 situation으로 보내야 안내에 쓴다."""
    message: str
    situation: dict


class SavedReply(BaseModel):
    """저장된 답변. 걸린 시간은 저장하지 않는다."""
    abstain: bool
    case: list[Fact]
    answer: Answer | None
    message: str | None
    choices: list[Choice]
    hint: str | None
    sources: list[Source]


class Reply(SavedReply):
    session_id: str | None = Field(description="상담 번호. 다음 질문에 그대로 보내면 이어진다")
    understood_question: str | None = Field(description="앞 대화를 보고 이해한 질문. /guide면 null")
    situation_to_confirm: SituationToConfirm | None = Field(description="다시 확인받을 지난 상황. 없으면 null")
    fallback: list[Literal["검색", "다시 고르기"]] = Field(description="퓨리오사에 연결되지 않아 비상용 작은 모델을 쓴 부분. 평소에는 빈 목록")
    timing: Timing


class SessionInfo(BaseModel):
    session_id: str
    title: str = Field(description="첫 질문")
    started_at: str
    updated_at: str
    ended_at: str | None = Field(description="상담을 끝낸 때. 아직이면 null")
    message_count: int


class Message(BaseModel):
    question: str | None = Field(description="사용자가 쓴 질문. 먼저 안내받은 것이면 null")
    understood_question: str | None
    created_at: str
    reply: SavedReply


class Session(BaseModel):
    session_id: str
    started_at: str
    updated_at: str
    ended_at: str | None = Field(description="상담을 끝낸 때. 끝난 상담은 보기만 할 수 있다")
    situation: dict = Field(description="이 상담에서 확인한 상황")
    needs_confirm: bool = Field(description="true면 상황을 다시 확인받아야 한다")
    messages: list[Message]


class SummaryLine(BaseModel):
    question: str
    answer: str


class Memory(BaseModel):
    """새 상담 전에 보여줄 지난 상담. 없으면 session_id가 null이다."""
    session_id: str | None
    updated_at: str | None
    summary: list[SummaryLine]
    situation_to_confirm: SituationToConfirm | None


class Ended(BaseModel):
    session_id: str
    ended_at: str
    report_url: str = Field(description="PDF를 받는 주소")


class Deleted(BaseModel):
    deleted: int = Field(description="지운 상담 수")


class ReadField(BaseModel):
    """화면의 입력칸 하나. status가 '확인 필요'이면 value는 항상 null이다."""
    name: str
    label: str
    value: str | int | None
    status: str = Field(description="읽음 / 확인 필요")
    reason: str | None = Field(description="확인이 필요한 이유")


class SpecialTerm(BaseModel):
    text: str | None
    about_deposit: bool | None = Field(description="보증금 반환과 관련된 말이 있는지. 법적 효력과는 상관없다")
    status: str
    reason: str | None


class Right(BaseModel):
    kind: str
    amount_label: str | None
    amount: int | None
    holder: str | None
    date: str | None
    status: str
    reason: str | None
    erased_date: str | None = Field(None, description="지워진 날. 지금 있는 권리에는 오지 않는다")


class PhotoReply(BaseModel):
    """사진에서 읽은 '확인 전 값'. 이대로 /guide에 보낼 수 없다."""
    confirmed: bool
    document: str = Field(description="계약서 / 등기부")
    fields: list[ReadField]
    special_terms: list[SpecialTerm]
    special_terms_status: str | None
    current_rights: list[Right]
    erased_rights: list[Right]
    notices: list[str]
    total_time: float


class ErrorReply(BaseModel):
    detail: str


NOT_MINE = {404: {"model": ErrorReply, "description": "상담이 없거나 내 상담이 아님"}}
ALREADY_ENDED = {409: {"model": ErrorReply, "description": "끝난 상담이라 질문할 수 없음"}}
STILL_OPEN = {409: {"model": ErrorReply, "description": "아직 끝나지 않은 상담"}}
ERRORS = {
    422: {"model": ErrorReply, "description": "보낸 값이 잘못됨"},
    500: {"model": ErrorReply, "description": "서버 문제"},
    503: {"model": ErrorReply, "description": "모델 서버 문제"},
}


# ===== 4. 서버 만들기 =====
# 서버가 켜지면 정해진 검색어의 관련도 점수를 뒤에서 미리 매긴다. 실패해도 서버는 그대로 쓸 수 있다.
def prepare_quietly():
    """점수를 미리 매긴다. 오류 내용에는 서버 주소가 들어갈 수 있어 종류만 남긴다."""
    try:
        rag.prepare()
        logger.info("미리 준비하기 끝")
    except Exception as error:
        logger.warning("미리 준비하기 실패: %s", type(error).__name__)


@asynccontextmanager
async def lifespan(app):
    threading.Thread(target=prepare_quietly, daemon=True).start()
    yield


app = FastAPI(title="전세보증금 반환 절차 내비게이터", lifespan=lifespan)


# ===== 5. 오류 안내 =====
# 오류는 모두 {"detail": "쉬운 문구"} 모양으로 돌려준다.
def explain_error(error):
    """잘못된 값 하나에 맞는 안내 문구를 고른다."""
    names = error["loc"]
    if error["type"] == "extra_forbidden":
        return WRONG_FORMAT
    for name in names:
        if name in FIELD_MESSAGES:
            return FIELD_MESSAGES[name]
    if names[-1] == "question":
        return LONG_QUESTION if error["type"] == "string_too_long" else EMPTY_QUESTION
    if names[-1] == "situation" and (error["type"] in ("value_error", "missing") or error["input"] is None):
        return EMPTY_SITUATION
    return WRONG_FORMAT


@app.exception_handler(RequestValidationError)
def handle_wrong_input(request, error):
    """잘못된 값이 오면 무엇을 고칠지 알려 준다. 보낸 값은 되돌려 보내지 않는다."""
    messages = dict.fromkeys(explain_error(e) for e in error.errors())
    return JSONResponse({"detail": " ".join(messages)}, status_code=422)


def run_safely(work, *args, message=MODEL_ERROR):
    """일을 하고 결과를 돌려준다. 오류 내용에는 이름이나 금액이 섞일 수 있어 종류만 기록한다."""
    try:
        return work(*args)
    except vision.NotADocument:
        raise HTTPException(422, WRONG_PHOTO) from None
    except (OpenAIError, ValueError) as error:  # ValueError는 모델이 빈 답이나 잘린 답을 준 경우다
        logger.error("모델 오류: %s", type(error).__name__)
        raise HTTPException(503, message) from None
    except Exception as error:
        logger.error("서버 오류: %s", type(error).__name__)
        raise HTTPException(500, SERVER_ERROR) from None


# ===== 6. 상담 이어 가기 =====
# 상담 하나의 상황과 대화는 그 상담에서만 쓴다. 다른 상담과 섞지 않는다.
def open_session(user_id, session_id):
    """이어 갈 상담을 돌려준다. 새 상담이면 None. 없거나 내 상담이 아니면 같은 문구로 막는다."""
    if session_id is None:
        return None
    session = run_safely(storage.get_session, user_id, session_id)
    if session is None:
        raise HTTPException(404, NO_SESSION)
    return session


def open_to_ask(user_id, session_id):
    """질문을 이어 갈 상담을 돌려준다. 끝난 상담이면 새 상담으로 안내한다."""
    session = open_session(user_id, session_id)
    if session and session["ended_at"]:
        raise HTTPException(409, ENDED)
    return session


def choose_situation(session, sent):
    """이번 답에 쓸 상황을 정한다. 같은 상담에서는 앞의 값을 이어 쓰고, 새로 보낸 값으로 바꾼다."""
    fresh = session["situation"] if session and not session["needs_confirm"] else {}
    if not to_dict(sent):  # 상황을 보내지 않았거나 모두 비웠으면 앞의 값을 그대로 쓴다
        return fresh
    changes = sent.model_dump(exclude_unset=True)  # null로 보낸 값은 "모름"으로 바꾼다는 뜻이다
    return {name: value for name, value in {**fresh, **changes}.items() if value is not None}


def ask_to_confirm(saved):
    """지난 상황이 있으면, 지금도 맞는지 묻는 문구와 함께 돌려준다."""
    return {"message": CONFIRM_LAST, "situation": saved} if saved else None


def find_unconfirmed(session, user_id, situation):
    """상황 없이 물었는데 다시 확인받을 지난 상황이 있으면 돌려준다."""
    if situation:
        return None
    return ask_to_confirm(session["situation"] if session else run_safely(storage.get_last_situation, user_id))


def finish(request, session, situation, result, question=None, understood=None):
    """답변을 저장하고, 화면에 줄 모양으로 바꾼다."""
    # steps(중간 결과)는 노트북에서 보는 것이라 화면에도 저장에도 넣지 않는다
    reply = {name: value for name, value in result.items() if name not in ("steps", "timing", "fallback")}
    to_confirm = find_unconfirmed(session, request.user_id, situation)
    session_id = run_safely(storage.save_turn, request.user_id, request.session_id, question, understood, reply,
                            situation, bool(situation))
    return {**reply, "session_id": session_id, "understood_question": understood, "timing": result["timing"], "fallback": result["fallback"],
            "situation_to_confirm": to_confirm}


# ===== 7. API 주소 =====
# 사진 읽기(/documents/read) → 사용자가 확인 → /guide로 먼저 안내 → /chat으로 더 묻기 순서로 쓴다.
MAX_PHOTO = 10 * 1024 * 1024
MAX_UPLOAD = MAX_PHOTO + 10_000  # 사진 앞뒤에 붙는 이름표의 크기를 더한 것
# 원래는 1MB보다 큰 파일을 잠깐 디스크에 쓴다. 사진을 디스크에 남기지 않으려고 모두 메모리에서 받는다.
MultiPartParser.spool_max_size = MAX_UPLOAD + 1


@app.middleware("http")
async def limit_upload(request, call_next):
    """사진을 다 받기 전에 크기부터 본다. 크기를 알려 주지 않는 요청도 받지 않는다."""
    if request.url.path == "/documents/read" and request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > MAX_UPLOAD:
            return JSONResponse({"detail": BIG_PHOTO}, status_code=422)
    return await call_next(request)


@app.post("/documents/read", responses=ERRORS, response_model=PhotoReply, response_model_exclude_unset=True, summary="사진 읽기 (확인 전 값)")
def read_document(photo: UploadFile = File(description="계약서나 등기부 사진 1장. JPG 또는 PNG, 10MB까지")):
    """사진에서 읽은 값을 돌려준다. 사진과 값은 저장하지 않고, 안내에도 쓰지 않는다."""
    return run_safely(vision.read_photo, photo.file.read(), message=PHOTO_ERROR)


def to_dict(situation):
    """상황에서 비어 있는 값을 빼고 돌려준다."""
    return situation.model_dump(exclude_none=True) if situation else None


@app.post("/guide", responses=ERRORS | NOT_MINE | ALREADY_ENDED, response_model=Reply, response_model_exclude_unset=True, summary="먼저 안내하기 (질문 없음)")
def guide(request: GuideRequest):
    """확인된 상황만 받아, 질문 없이 돌려받을 보증금과 지난 날짜, 단계별 할 일을 돌려준다."""
    session = open_to_ask(request.user_id, request.session_id)
    situation = choose_situation(session, request.situation)
    return finish(request, session, situation, run_safely(rag.guide, situation))


@app.post("/chat", responses=ERRORS | NOT_MINE | ALREADY_ENDED, response_model=Reply, response_model_exclude_unset=True, summary="채팅으로 더 묻기")
def chat(request: ChatRequest):
    """질문과 상황을 받아 답변, 출처, 걸린 시간을 돌려준다. session_id를 보내면 앞의 대화와 상황을 이어 쓴다."""
    session = open_to_ask(request.user_id, request.session_id)
    last = None if session else run_safely(storage.get_last_session, request.user_id)
    situation = choose_situation(session, request.situation)
    messages = session["messages"] if session else []
    if last and followup.refers_to_past(request.question):  # "지난번에 이어서"라고 할 때만 지난 상담을 본다
        messages = last["messages"]
    understood = run_safely(followup.rewrite, request.question, messages)
    said = [m["question"] for m in messages if m["question"]] + [request.question]
    result = run_safely(lambda: rag.ask(understood, situation, said=said))
    return finish(request, session, situation, result, request.question, understood)


USER = Query("demo_user", min_length=1, max_length=50, description="사용자 이름표")


@app.get("/users/{user_id}/memory", responses=ERRORS, response_model=Memory, summary="지난 상담의 요약과 상황")
def memory(user_id: str):
    """새 상담을 시작하기 전에 보여줄 지난 상담이다. 상황은 사용자가 다시 확인해 보내야 쓴다."""
    last = run_safely(storage.get_last_session, user_id)
    if last is None:
        return {"session_id": None, "updated_at": None, "summary": [], "situation_to_confirm": None}
    return {"session_id": last["session_id"], "updated_at": last["updated_at"], "summary": followup.summarize(last),
            "situation_to_confirm": ask_to_confirm(run_safely(storage.get_last_situation, user_id))}


@app.get("/sessions", responses=ERRORS, response_model=list[SessionInfo], summary="내 상담 목록")
def sessions(user_id: str = USER):
    """내 상담을 최근 것부터 돌려준다."""
    return run_safely(storage.list_sessions, user_id)


@app.get("/sessions/{session_id}", responses=ERRORS | NOT_MINE, response_model=Session, response_model_exclude_unset=True, summary="상담 하나 보기")
def show_session(session_id: str, user_id: str = USER):
    """상담 하나의 대화와 상황을 돌려준다. 다른 사용자의 상담은 볼 수 없다."""
    return open_session(user_id, session_id)


@app.post("/sessions/{session_id}/end", responses=ERRORS | NOT_MINE, response_model=Ended, summary="상담 끝내기 (요약 PDF 만들기)")
def end_session(session_id: str, user_id: str = USER):
    """상담을 끝내고 요약 PDF를 만든다. 끝난 상담에는 질문할 수 없다. 이미 끝난 상담이면 만들어 둔 PDF를 그대로 쓴다."""
    ended_at = run_safely(storage.end_session, user_id, session_id, report.make_pdf)
    if ended_at is None:
        raise HTTPException(404, NO_SESSION)
    return {"session_id": session_id, "ended_at": ended_at, "report_url": f"/sessions/{session_id}/report?user_id={quote(user_id, safe='')}"}


@app.get("/sessions/{session_id}/report", responses=ERRORS | NOT_MINE | STILL_OPEN | {200: {"content": {"application/pdf": {}}, "description": "요약 PDF"}},
         response_class=Response, summary="요약 PDF 받기")
def get_report(session_id: str, user_id: str = USER):
    """끝난 상담의 요약 PDF를 돌려준다. 다른 사용자의 PDF는 받을 수 없다."""
    session = open_session(user_id, session_id)
    pdf = run_safely(storage.get_report, user_id, session_id)
    if pdf is None:
        raise HTTPException(409, NOT_ENDED)
    name = quote(f"전세보증금_상담요약_{session['ended_at'][:10]}.pdf")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}", "Cache-Control": "no-store"})


@app.delete("/sessions/{session_id}", responses=ERRORS | NOT_MINE, response_model=Deleted, summary="상담 하나 지우기")
def delete_session(session_id: str, user_id: str = USER):
    """상담 하나의 대화와 상황을 지운다. 되돌릴 수 없다."""
    if not run_safely(storage.delete_session, user_id, session_id):
        raise HTTPException(404, NO_SESSION)
    return {"deleted": 1}


@app.delete("/users/{user_id}", responses=ERRORS, response_model=Deleted, summary="내 기록 모두 지우기")
def delete_user(user_id: str):
    """사용자의 상담을 모두 지운다. 되돌릴 수 없다."""
    return {"deleted": run_safely(storage.delete_user, user_id)}


# ===== 8. 화면 연결 =====
# 팀원이 static/에 index.html과 CSS, JS를 넣으면 같은 주소에서 함께 열린다.
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(exist_ok=True)
NOT_READY = """<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><title>준비 중</title>
<p>화면을 준비하고 있습니다. API는 <a href="/docs">/docs</a>에서 시험할 수 있습니다.</p></html>"""


@app.get("/", include_in_schema=False)
def index():
    """팀원의 화면을 연다. 아직 없으면 준비 중이라고 안내한다."""
    page = STATIC_DIR / "index.html"
    return FileResponse(page) if page.is_file() else HTMLResponse(NOT_READY)


# 맨 마지막에 둔다. 앞에 두면 위의 주소보다 먼저 요청을 가져간다.
app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")
