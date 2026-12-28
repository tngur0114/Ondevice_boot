"""상담 기록을 SQLite 파일에 저장하고, 읽고, 지운다. 서버를 껐다 켜도 상담이 남게 하기 위해서다."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

# ===== 1. 저장할 자리 =====
# 상담에는 보증금 같은 개인정보가 있다. 그래서 이 컴퓨터의 내 계정만 읽을 수 있게 하고, 이 폴더는 공유하지 않는다.
# 계약서 사진은 저장할 칸 자체를 만들지 않는다.
DB_PATH = Path(__file__).resolve().parent / "storage" / "conversations.db"
CONFIRM_AGAIN_AFTER = timedelta(hours=1)  # 이 시간 넘게 쉬었으면 저장된 상황이 아직 맞는지 다시 확인받는다

TABLES = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, started_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    situation TEXT NOT NULL,          -- 사용자가 확인한 상황 (JSON)
    situation_used_at TEXT            -- 이 상황을 마지막으로 확인하거나 쓴 때
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    question TEXT,                    -- 사용자가 쓴 질문. 먼저 안내하기(/guide)면 비어 있다
    understood TEXT,                  -- 앞 대화를 보고 완전한 문장으로 바꾼 질문
    reply TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (  -- 끝난 상담의 요약 PDF. 상담을 지우면 함께 지워진다
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    pdf BLOB NOT NULL, ended_at TEXT NOT NULL
);
"""
ENDED_AT = "(SELECT ended_at FROM reports WHERE session_id = s.id) AS ended_at"  # 끝나지 않았으면 비어 있다


@contextmanager
def connect():
    """DB를 열고, 일이 끝나면 저장하고 닫는다. 중간에 실패하면 아무것도 바꾸지 않는다."""
    DB_PATH.parent.mkdir(mode=0o700, exist_ok=True)
    DB_PATH.touch(mode=0o600)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")   # 상담을 지우면 대화도 함께 지워진다
        db.execute("PRAGMA secure_delete = ON")  # 지운 글자가 파일에 남지 않게 덮어쓴다
        db.executescript(TABLES)
        with db:
            yield db
    finally:
        db.close()


def now():
    """지금 시각을 글자로 돌려준다."""
    return datetime.now().isoformat(timespec="seconds")


# ===== 2. 상담 저장하기 =====
# 답변이 만들어진 뒤에만 저장한다. 오류가 난 질문은 남지 않는다.
def save_turn(user_id, session_id, question, understood, reply, situation, situation_used):
    """질문과 답 한 번을 저장하고 상담 번호를 돌려준다. session_id가 없으면 새 상담을 만든다."""
    time = now()
    with connect() as db:
        if session_id is None:
            session_id = str(uuid.uuid4())  # 짐작할 수 없는 번호
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, '{}', NULL)", (session_id, user_id, time, time))
        changed = db.execute("""UPDATE sessions SET updated_at = ? WHERE id = ? AND user_id = ?
                                AND id NOT IN (SELECT session_id FROM reports)""", (time, session_id, user_id))
        if changed.rowcount == 0:
            return None  # 답을 만드는 사이에 사용자가 상담을 지우거나 끝냈다. 저장하지 않는다
        if situation_used:
            db.execute("UPDATE sessions SET situation = ?, situation_used_at = ? WHERE id = ?",
                       (json.dumps(situation, ensure_ascii=False), time, session_id))
        db.execute("INSERT INTO messages (session_id, question, understood, reply, created_at) VALUES (?, ?, ?, ?, ?)",
                   (session_id, question, understood, json.dumps(reply, ensure_ascii=False), time))
    return session_id


# ===== 3. 상담 읽기 =====
# 상담 번호만으로는 읽을 수 없다. 언제나 user_id가 맞는지 함께 확인한다.
def is_old(used_at):
    """저장된 상황을 쓴 지 오래되어 다시 확인받아야 하면 True."""
    return datetime.now() - datetime.fromisoformat(used_at) > CONFIRM_AGAIN_AFTER


def read_session(db, row):
    """상담 한 줄에 대화를 붙여 돌려준다."""
    messages = db.execute("SELECT * FROM messages WHERE session_id = ? ORDER BY id", (row["id"],)).fetchall()
    situation = json.loads(row["situation"])
    return {
        "session_id": row["id"], "started_at": row["started_at"], "updated_at": row["updated_at"], "ended_at": row["ended_at"],
        "situation": situation, "needs_confirm": bool(situation) and is_old(row["situation_used_at"]),
        "messages": [{"question": m["question"], "understood_question": m["understood"], "created_at": m["created_at"],
                      "reply": json.loads(m["reply"])} for m in messages],
    }


def get_session(user_id, session_id):
    """내 상담 하나를 돌려준다. 없거나 다른 사용자의 상담이면 None."""
    with connect() as db:
        row = db.execute(f"SELECT s.*, {ENDED_AT} FROM sessions s WHERE id = ? AND user_id = ?", (session_id, user_id)).fetchone()
        return read_session(db, row) if row else None


def get_last_session(user_id):
    """가장 최근 상담을 돌려준다. 없으면 None."""
    with connect() as db:
        row = db.execute(f"SELECT s.*, {ENDED_AT} FROM sessions s WHERE user_id = ? ORDER BY updated_at DESC, rowid DESC", (user_id,)).fetchone()
        return read_session(db, row) if row else None


def get_last_situation(user_id):
    """상황을 확인한 상담 중 가장 최근 것의 상황을 돌려준다. 보여주고 다시 확인받는 데만 쓴다."""
    with connect() as db:
        row = db.execute("""SELECT situation FROM sessions WHERE user_id = ? AND situation != '{}'
                            ORDER BY situation_used_at DESC, rowid DESC""", (user_id,)).fetchone()
        return json.loads(row["situation"]) if row else {}


def list_sessions(user_id):
    """내 상담 목록을 최근 것부터 돌려준다. 제목은 첫 질문이다."""
    with connect() as db:
        rows = db.execute(f"""
            SELECT s.id AS session_id, s.started_at, s.updated_at, {ENDED_AT}, COUNT(m.id) AS message_count,
                   (SELECT question FROM messages WHERE session_id = s.id AND question IS NOT NULL ORDER BY id LIMIT 1) AS title
            FROM sessions s JOIN messages m ON m.session_id = s.id
            WHERE s.user_id = ? GROUP BY s.id ORDER BY s.updated_at DESC, s.rowid DESC""", (user_id,)).fetchall()
        return [{**dict(row), "title": row["title"] or "먼저 안내받기"} for row in rows]


# ===== 4. 상담 끝내기 =====
# 끝낸 상담에는 질문과 답을 더 저장하지 않는다. 그래서 PDF와 상담 내용이 달라지지 않는다.
def end_session(user_id, session_id, make_pdf):
    """내 상담을 끝내고 PDF를 저장한 뒤 끝낸 때를 돌려준다. 이미 끝났으면 다시 만들지 않는다. 내 상담이 아니면 None."""
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")  # PDF를 만드는 사이에 다른 답이 저장되지 않게 한다
        row = db.execute(f"SELECT s.*, {ENDED_AT} FROM sessions s WHERE id = ? AND user_id = ?", (session_id, user_id)).fetchone()
        if row is None or row["ended_at"]:
            return row and row["ended_at"]
        time = now()
        pdf = make_pdf({**read_session(db, row), "ended_at": time}, user_id)
        db.execute("INSERT INTO reports VALUES (?, ?, ?)", (session_id, pdf, time))
        return time


def get_report(user_id, session_id):
    """끝난 내 상담의 PDF를 돌려준다. 끝나지 않았으면 None."""
    with connect() as db:
        row = db.execute("""SELECT pdf FROM reports JOIN sessions ON id = session_id
                            WHERE id = ? AND user_id = ?""", (session_id, user_id)).fetchone()
        return row["pdf"] if row else None


# ===== 5. 지우기 =====
# 요약은 따로 저장하지 않고 대화에서 바로 만든다(followup.py). 그래서 대화를 지우면 요약도 남지 않는다.
def delete_session(user_id, session_id):
    """내 상담 하나를 지우고, 지운 수를 돌려준다. 다른 사용자의 상담은 지우지 않는다."""
    with connect() as db:
        return db.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, user_id)).rowcount


def delete_user(user_id):
    """사용자의 상담을 모두 지우고, 지운 수를 돌려준다."""
    with connect() as db:
        return db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,)).rowcount
