from fastapi import APIRouter

from app.database import Database
from app.schemas import Category

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("", response_model=list[Category])
def list_categories(db: Database):
    return db.execute("select id, name from categories order by name").fetchall()
