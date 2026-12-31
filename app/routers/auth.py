from base64 import b64encode
from io import BytesIO

from fastapi import APIRouter, HTTPException, UploadFile
from PIL import Image, ImageOps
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


MAX_PHOTO_BYTES = 3 * 1024 * 1024


def photo_response(photo: bytes | None):
    return {"photo": "data:image/jpeg;base64," + b64encode(photo).decode("ascii") if photo else None}


@router.get("/me/photo")
def get_photo(user: CurrentUser):
    return photo_response(user.profile_photo)


@router.put("/me/photo")
def set_photo(file: UploadFile, user: CurrentUser, db: DatabaseSession):
    raw = file.file.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "Maximum photo size is 3 MB")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
                raise ValueError
            image.thumbnail((384, 384))
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            rgb.info.clear()
            output = BytesIO()
            rgb.save(output, format="JPEG", quality=86)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose a valid still JPEG, PNG or WebP image") from None
    with write_transaction(db):
        user.profile_photo = output.getvalue()
    return photo_response(output.getvalue())


@router.delete("/me/photo")
def remove_photo(user: CurrentUser, db: DatabaseSession):
    with write_transaction(db):
        user.profile_photo = None
    return photo_response(None)
