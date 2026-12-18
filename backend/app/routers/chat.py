import json
import logging
import time
from collections import deque

from fastapi import APIRouter, Depends, HTTPException

from app import assistant, return_workflow
from app.auth import optional_user
from app.database import Database
from app.embeddings import EmbeddingError
from app.routers.products import SELECT_PRODUCT, find_similar_products
from app.schemas import ChatMessage, ChatRequest, ChatResponse, CurrentUser

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/api/chat", tags=["chat"])

# Lower than in the search bar: full questions score lower than short searches, and
# the LLM can ignore products that don't fit.
MIN_CHAT_SIMILARITY = 0.15

# Shared by all visitors, so nobody can use up the Groq quota. The count is kept in
# memory: it restarts with the app and assumes one running copy of the backend.
CHATS_PER_MINUTE = 15
CHATS_PER_DAY = 500
recent_chats: deque[float] = deque()


def check_chat_limit():
    now = time.monotonic()
    while recent_chats and now - recent_chats[0] >= 86_400:
        recent_chats.popleft()
    last_minute = sum(now - started < 60 for started in recent_chats)
    if last_minute >= CHATS_PER_MINUTE or len(recent_chats) >= CHATS_PER_DAY:
        raise HTTPException(429, "The assistant is busy. Please try again later.")
    recent_chats.append(now)

def find_by_meaning(db, question: str) -> list[dict]:
    try:
        return find_similar_products(
            db, question, limit=5, min_similarity=MIN_CHAT_SIMILARITY
        )
    except EmbeddingError as error:
        logger.error("Chat is using keywords only: %s", error)
        return []


def find_by_keyword(db, question: str) -> list[dict]:
    """Find products that share words with the question, best match first.

    Catches category names, which aren't part of the embeddings. PostgreSQL full-text
    search skips filler words and matches word forms ("mugs" finds "mug").
    """
    text = "to_tsvector('english', p.name || ' ' || c.name || ' ' || p.description)"
    # plainto_tsquery needs every word to match; changing & to | accepts any of them.
    query = "replace(plainto_tsquery('english', %(question)s)::text, '&', '|')::tsquery"
    return db.execute(
        f"{SELECT_PRODUCT} where {text} @@ {query} "
        f"order by ts_rank({text}, {query}) desc, p.name limit 5",
        {"question": question},
    ).fetchall()


def find_mentioned(db, text: str) -> list[dict]:
    """Find products whose name appears in the text, in the order they appear."""
    position = "strpos(lower(%(text)s), lower(p.name))"
    return db.execute(
        f"{SELECT_PRODUCT} where {position} > 0 order by {position}, p.name",
        {"text": text},
    ).fetchall()


def retrieve(db, messages: list[ChatMessage]) -> list[dict]:
    """The "R" in RAG: collect the products the LLM needs to answer the last message."""
    questions = [m.content for m in messages if m.role == "user"]
    replies = [m.content for m in messages if m.role == "assistant"]

    results = find_by_meaning(db, questions[-1]) + find_by_keyword(db, questions[-1])
    # Earlier context, so "is it in stock?" or "under ₹2000" still make sense.
    results += find_mentioned(db, "\n".join(replies))
    if len(questions) > 1:
        results += find_by_meaning(db, questions[-2])

    # Using the id as the key removes duplicates.
    return list({product["id"]: product for product in results}.values())


def build_context(db, products: list[dict]) -> str:
    """The "A" in RAG: write the database records as text the LLM can read."""
    # The LLM sees only a few products, so it can't work out the lowest price itself.
    categories = db.execute(
        """
        select c.name, count(*) as products,
               (array_agg(p.name || ' ₹' || p.price order by p.price, p.name))[1]
                   as cheapest,
               (array_agg(p.name || ' ₹' || p.price order by p.price desc, p.name))[1]
                   as most_expensive
        from categories c
        join products p on p.category_id = c.id
        group by c.name
        order by c.name
        """
    ).fetchall()
    data = {
        "categories": categories,
        "matching_products": [
            {
                "name": product["name"],
                "category": product["category_name"],
                "price": f"₹{product['price']}",
                "stock": product["stock"],
                "description": product["description"],
            }
            for product in products
        ],
    }
    return json.dumps(data, ensure_ascii=False, indent=1)


# RAG plus tools: retrieve products for the prompt, and let the LLM look up the
# customer's orders and returns through read-only tools (app/assistant.py).
@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest, db: Database, user: CurrentUser | None = Depends(optional_user)):
    if request.messages[-1].role != "user":
        raise HTTPException(400, "The last message must be from the user")
    question = request.messages[-1].content

    # A return in progress that is waiting for typed text takes it directly: no LLM.
    if user:
        handled = return_workflow.handle_text(db, user.id, question)
        if handled:
            session, notice = handled
            return workflow_reply(db, user, return_workflow.build_view(db, user.id, session, notice))

    try:
        check_chat_limit()
        products = retrieve(db, request.messages)
        result = assistant.run_agent(
            db, user, [m.model_dump() for m in request.messages], build_context(db, products)
        )
    except HTTPException as error:
        # The LLM is unavailable or out of quota. A return can still be started,
        # because the workflow doesn't need the LLM.
        if error.status_code in (429, 502, 503) and assistant.looks_like_new_return(question):
            logger.warning("Starting a return without the LLM (%s)", error.status_code)
            result = assistant.start_return(db, user, "{}")
        else:
            raise

    if result.workflow_started:
        return workflow_reply(db, user, return_workflow.current_view(db, user.id))
    return {
        "reply": result.reply,
        # Link only the products, orders and returns the reply actually mentions.
        "products": find_mentioned(db, result.reply),
        **mentioned_records(db, user, result.reply),
        "workflow": active_workflow(db, user),
        "login_required": result.login_required,
    }


def workflow_reply(db, user: CurrentUser, view: dict) -> dict:
    reply = f"{view['notice']} {view['message']}" if view["notice"] else view["message"]
    return {"reply": reply, "products": [], "workflow": view}


def active_workflow(db, user: CurrentUser | None) -> dict | None:
    """The return in progress, so its buttons stay available after a side question."""
    if user is None:
        return None
    view = return_workflow.current_view(db, user.id)
    return view if view["state"] in return_workflow.ACTIVE_STATES else None


def mentioned_records(db, user: CurrentUser | None, reply: str) -> dict:
    """Cards for the customer's own orders and returns named in the reply."""
    if user is None:
        return {}
    order_refs, return_refs = assistant.mentioned_refs(reply)
    orders = db.execute(
        "select id, order_ref, status, total, created_at, delivered_at from orders"
        " where user_id = %s and order_ref = any(%s) order by created_at desc",
        [user.id, order_refs],
    ).fetchall() if order_refs else []
    found = db.execute(
        """
        select r.id, r.return_ref, r.status, min(i.product_name) as product_name
        from return_requests r
        join return_items ri on ri.return_request_id = r.id
        join order_items i on i.id = ri.order_item_id
        where r.user_id = %s and r.return_ref = any(%s)
        group by r.id order by r.created_at desc
        """,
        [user.id, return_refs],
    ).fetchall() if return_refs else []
    return {"orders": orders, "returns": found}
