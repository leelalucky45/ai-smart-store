from fastapi import APIRouter, Depends

from app.auth import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/check", status_code=204, dependencies=[Depends(require_admin)])
def check_admin_key():
    """Lets the admin page test a key at sign-in. The write routes check it again."""
