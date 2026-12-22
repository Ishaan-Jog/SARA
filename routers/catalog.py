from fastapi import APIRouter
import crud
from database import DatabaseSession
from schemas import DepartmentResponse, CategoryResponse

router = APIRouter(tags=["Catalog"])

@router.get(
    "/departments",
    response_model=list[DepartmentResponse]
)
def get_departments(db: DatabaseSession):
    return [
        DepartmentResponse.model_validate(d)
        for d in crud.get_departments(db)
    ]


@router.get(
    "/categories",
    response_model=list[CategoryResponse]
)
def get_categories(db: DatabaseSession):
    return [
        CategoryResponse.model_validate(c)
        for c in crud.get_categories(db)
    ]
