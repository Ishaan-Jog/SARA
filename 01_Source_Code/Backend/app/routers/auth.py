from fastapi import APIRouter
from app import crud
from app.database import DatabaseSession, write_transaction
from app.models import User
from app.schemas import (
    ProfileUpdate,
    LoginRequest,
    RegisterRequest,
    UserResponse,
    TokenResponse
)
from app.security import (
    hash_password,
    verify_password,
    create_access_token,
    unauthorized,
    DUMMY_HASH,
    CurrentUser
)


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=201
)
def register(
    data: RegisterRequest,
    db: DatabaseSession
):
    with write_transaction(db):
        user = User(
            username=data.username,
            name=data.name,
            phone=data.phone,
            email=data.email,
            password_hash=hash_password(data.password),
            preferred_language=data.preferred_language,
            role="citizen"
        )

        db.add(user)
        db.flush()

        response = UserResponse.model_validate(user)

    return response


@router.post(
    "/login",
    response_model=TokenResponse
)
def login(
    data: LoginRequest,
    db: DatabaseSession
):
    user = crud.get_user_by_username(
        db, data.username
    )

    stored_hash = (
        user.password_hash
        if user is not None
        else DUMMY_HASH
    )

    valid_password = verify_password(
        data.password,
        stored_hash
    )

    if (
        user is None
        or not valid_password
        or not user.is_active
    ):
        raise unauthorized()

    return TokenResponse(
        access_token=create_access_token(user.id)
    )


@router.get(
    "/me",
    response_model=UserResponse
)
def get_me(user: CurrentUser):
    return UserResponse.model_validate(user)


@router.patch("/me", response_model=UserResponse)
def update_profile(data: ProfileUpdate, user: CurrentUser, db: DatabaseSession):
    with write_transaction(db):
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(user, key, value)
        db.flush()
        response = UserResponse.model_validate(user)
    return response
