from fastapi import APIRouter

from app import observability, return_workflow
from app.auth import User
from app.database import Database
from app.rate_limit import RateLimiter
from app.schemas import WorkflowAction, WorkflowView

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

# Buttons don't use the LLM, so this only stops runaway clients.
actions = RateLimiter(60, 60, "Too many steps at once. Please wait a moment.")


@router.get("/return", response_model=WorkflowView)
def current_return(user: User, db: Database):
    """The chatbot's return in progress, so the chat can continue after a refresh."""
    return return_workflow.current_view(db, user.id)


@router.post("/return", response_model=WorkflowView)
def return_step(body: WorkflowAction, user: User, db: Database):
    """Take one step in the chatbot's return workflow (a button press).

    The backend checks the step against the saved state and the return rules. If it
    doesn't fit, nothing changes and `notice` says why. Only "confirm" submits.
    """
    actions.hit(str(user.id))
    with observability.trace(
        "return-step", user=user, session_id=body.session_id,
        input={"action": body.action, "value": body.value},
    ) as trace:
        session, notice = return_workflow.act(db, user.id, body.action, body.value)
        view = return_workflow.build_view(db, user.id, session, notice)
        trace.update(output={"state": view["state"], "message": view["message"], "notice": notice})
        return view
