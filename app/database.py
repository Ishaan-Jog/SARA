import os
from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated
from dotenv import load_dotenv
from fastapi import Depends
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Session,
    sessionmaker
)

load_dotenv()

DB_URL = URL.create(
    drivername="postgresql+psycopg",
    username=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    host=os.environ["DB_HOST"],
    port=int(os.environ["DB_PORT"]),
    database=os.environ["DB_NAME"]
)

engine = create_engine(
    DB_URL,
    echo=False,
    hide_parameters=True,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db


DatabaseSession = Annotated[
    Session,
    Depends(get_db)
]


@contextmanager
def write_transaction(db: Session):
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise
