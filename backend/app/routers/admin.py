from fastapi import APIRouter, Depends

from app.auth import get_role

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/check", status_code=204, dependencies=[Depends(get_role)])
def check_admin_key():
    """Lets the admin page test a key (real or demo) at sign-in. The write routes check it again."""
