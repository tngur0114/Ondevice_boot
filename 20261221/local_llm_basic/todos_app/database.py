from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
import os

# sqlite 데이터베이스 URL 설정
# 실행 위치와 상관없이 todos_app/todos.sqlite3 파일을 사용하도록 절대 경로로 지정
BASE_DIR = os.path.dirname(os.path.realpath(__file__))
DB_URL = f"sqlite:///{os.path.join(BASE_DIR, 'todos.sqlite3')}"

# 데이터베이스에 연결하는 엔진 생성
# sqlite는 check_same_thread 옵션을 False로 설정해야 여러 스레드(FastAPI 요청)에서 접근할 수 있음
engine = create_engine(DB_URL, connect_args={"check_same_thread": False}, echo=True)

# 데이터베이스와 상호 작용하는 세션을 생성하는 클래스
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# SQLAlchemy의 선언적 모델링을 위한 기본 클래스
Base = declarative_base()
