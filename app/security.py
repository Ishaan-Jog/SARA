import os
from datetime import datetime, timezone, timedelta
from typing import Annotated
import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from fastapi import Request, Depends, HTTPException
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)
from app.database import DatabaseSession
from app.ai.guard import event
from app.models import User

SECRET_KEY = os.environ["JWT_SECRET"]
ALGORITHM = "HS256"
JWT_ISSUER = "sara"
JWT_AUDIENCE = "sara-api"
TOKEN_MINUTES = 30

if len(SECRET_KEY) < 32:
    raise RuntimeError("JWT_SECRET is too short")

password_hasher = PasswordHash.recommended()

DUMMY_HASH = password_hasher.hash(
    "dummy-password-for-unknown-users"
)

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(
    password: str,
    stored_hash: str
) -> bool:
    return password_hasher.verify(
        password,
        stored_hash
    )


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=TOKEN_MINUTES),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )


def unauthorized():
    return HTTPException(
        status_code=401,
        detail="Invalid or expired credentials",
        headers={"WWW-Authenticate": "Bearer"}
    )


def get_current_user(
    request: Request,
    db: DatabaseSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme)
    ]
) -> User:

    def denied():
        if request.method in ("POST", "PATCH", "PUT", "DELETE"):
            event(db, "AUTHENTICATION_REQUIRED")
        return unauthorized()

    if credentials is None:
        raise denied()

    try:
        payload = jwt.decode(
            credentials.credentials,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": ["sub", "iat", "exp"]
            }
        )

        user_id = int(payload["sub"])

    except (InvalidTokenError, ValueError, TypeError):
        raise denied()

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise denied()

    request.state.actor = user.id
    return user


CurrentUser = Annotated[
    User,
    Depends(get_current_user)
]
