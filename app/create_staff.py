import argparse
from getpass import getpass
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.database import SessionLocal
from app.models import User, Department
from app.schemas import AccountCredentials
from app.security import hash_password

parser = argparse.ArgumentParser()

parser.add_argument("username")

parser.add_argument(
    "role",
    choices=["officer", "admin"]
)

parser.add_argument(
    "--department",
    default=None
)

parser.add_argument("--language", choices=("en", "hi", "mr"), default="en")
args = parser.parse_args()

if args.role == "officer" and not args.department:
    parser.error("Officers require a department")

if args.role == "admin" and args.department:
    parser.error("Admins do not require a department")

password = getpass("Enter password: ")

data = AccountCredentials(
    username=args.username,
    password=password
)

try:
    with SessionLocal.begin() as db:
        department_id = None

        if args.role == "officer":
            department = db.scalars(
                select(Department).where(
                    Department.name == args.department
                )
            ).one_or_none()

            if department is None:
                raise ValueError("Department not found")

            department_id = department.id

        user = User(
            username=data.username,
            password_hash=hash_password(data.password),
            role=args.role,
            preferred_language=args.language,
            department_id=department_id
        )

        db.add(user)
        db.flush()

        staff_id = user.id

    print("Staff account created:", staff_id)

except IntegrityError:
    print("Username already exists or constraint violated")
    raise SystemExit(1)
