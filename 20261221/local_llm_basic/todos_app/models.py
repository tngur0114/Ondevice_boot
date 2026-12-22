from sqlalchemy import Column, Integer, Boolean, Text
from database import Base

# todos 테이블 모델 (sqlite)
# sqlite는 INTEGER PRIMARY KEY가 자동으로 1씩 증가하므로 Identity()가 필요 없음
class Todo(Base):
    __tablename__ = 'todos'
    id = Column(Integer, primary_key=True)
    task = Column(Text)
    completed = Column(Boolean, default=False)
