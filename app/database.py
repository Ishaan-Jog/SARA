from collections.abc import Generator
from sqlalchemy import create_engine, URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from dotenv import load_dotenv
import os

load_dotenv()

DB_URL = URL.create(
    drivername = "postgresql+psycopg",
    username = os.environ["DB_USER"],
    password = os.environ["DB_PASSWORD"],
    host = os.environ["DB_HOST"],
    port = int(os.environ["DB_PORT"]),
    database = os.environ["DB_NAME"]
)

engine = create_engine(DB_URL, echo=True, pool_pre_ping=True)

SessionLocal = sessionmaker(bind=engine)

class Base(DeclarativeBase):
    pass

def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db
