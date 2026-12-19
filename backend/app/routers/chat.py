import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from app import assistant, groq, observability, return_workflow
from app.auth import optional_user
from app.config import settings
from app.database import Database
from app.embeddings import EmbeddingError
from app.rate_limit import RateLimiter, client_address, hit_all
from app.routers.products import SELECT_PRODUCT, brief, find_similar_products
from app.schemas import ChatMessage, ChatRequest, ChatResponse, CurrentUser

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/api/chat", tags=["chat"])

# Lower than in the search bar: full questions score lower than short searches, and
# the LLM can ignore products that don't fit.
MIN_CHAT_SIMILARITY = 0.15

# Limits on chatting. The counts are kept in memory: they restart with the app and
# assume one running copy of the backend.
#
# Each visitor (a signed-in customer by account, anyone else by network address)
# has their own limit. Visitors who aren't signed in also share a limit, and may use
# only part of the daily LLM allowance, so traffic from anonymous scripts can't make
# the assistant unavailable to signed-in customers.
BUSY = "The assistant is busy. Please try again later."
visitor_minute = RateLimiter(8, 60, "You're sending messages quickly. Please wait a minute.")
visitor_day = RateLimiter(150, 86_400, "You've reached today's limit for the assistant. Please try again tomorrow.")
everyone_minute = RateLimiter(40, 60, BUSY)
anonymous_minute = RateLimiter(15, 60, BUSY)
anonymous_day = RateLimiter(400, 86_400, BUSY)
ANONYMOUS_LLM_SHARE = 0.6
CHAT_LIMITERS = (visitor_minute, visitor_day, everyone_minute, anonymous_minute, anonymous_day)

# The browser sends the conversation so far; only its most recent part is used, so a
# request padded with long made-up history can't cost more than a normal one.
MAX_HISTORY_CHARACTERS = 6000


def check_chat_limit(user: CurrentUser | None, http: Request) -> None:
    visitor = f"user:{user.id}" if user else f"address:{client_address(http)}"
    checks = [(visitor_minute, visitor), (visitor_day, visitor), (everyone_minute, "all")]
    if user is None:
        if groq.llm_calls_today() >= settings.llm_daily_limit * ANONYMOUS_LLM_SHARE:
            raise HTTPException(429, "The assistant is busy. Please sign in to keep chatting.")
        checks += [(anonymous_minute, "all"), (anonymous_day, "all")]
    hit_all(checks)


def recent_history(messages: list[ChatMessage]) -> list[ChatMessage]:
    """The latest messages that fit in MAX_HISTORY_CHARACTERS (always the question)."""
    kept, total = [], 0
    for message in reversed(messages):
        total += len(message.content)
        if kept and total > MAX_HISTORY_CHARACTERS:
            break
        kept.append(message)
    kept.reverse()
    # The model expects the conversation to start with the customer.
    while kept and kept[0].role != "user":
        kept.pop(0)
    return kept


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
    with observability.observe("keyword-search", "retriever", input=question) as step:
        products = db.execute(
            f"{SELECT_PRODUCT} where {text} @@ {query} "
            f"order by ts_rank({text}, {query}) desc, p.name limit 5",
            {"question": question},
        ).fetchall()
        step.update(output=brief(products))
    return products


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

    with observability.observe("retrieve-products", "retriever", input=questions[-1]) as step:
        results = find_by_meaning(db, questions[-1]) + find_by_keyword(db, questions[-1])
        # Earlier context, so "is it in stock?" or "under ₹2000" still make sense.
        results += find_mentioned(db, "\n".join(replies))
        if len(questions) > 1:
            results += find_by_meaning(db, questions[-2])

        # Using the id as the key removes duplicates.
        products = list({product["id"]: product for product in results}.values())
        step.update(output=[product["name"] for product in products])
    return products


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
def chat(
    request: ChatRequest, http: Request, db: Database, user: CurrentUser | None = Depends(optional_user)
):
    if request.messages[-1].role != "user":
        raise HTTPException(400, "The last message must be from the user")
    question = request.messages[-1].content
    turn = sum(message.role == "user" for message in request.messages)
    with observability.trace(
        "chat", user=user, session_id=request.session_id, input=question, metadata={"turn": turn}
    ) as trace:
        response = answer(db, request, http, user, question)
        trace.update(output=response["reply"])
        return response


def answer(db, request: ChatRequest, http: Request, user: CurrentUser | None, question: str) -> dict:
    # A return in progress that is waiting for typed text takes it directly: no LLM.
    if user:
        handled = return_workflow.handle_text(db, user.id, question)
        if handled:
            session, notice = handled
            observability.annotate(intent="return_step", intent_source="return_workflow")
            return workflow_reply(db, user, return_workflow.build_view(db, user.id, session, notice))

    try:
        check_chat_limit(user, http)
        messages = recent_history(request.messages)
        products = retrieve(db, messages)
        with observability.observe("prepare-prompt") as step:
            store_data = build_context(db, products)
            step.update(output={"products": len(products), "messages": len(messages),
                                "store_data_characters": len(store_data)})
        result = assistant.run_agent(db, user, [m.model_dump() for m in messages], store_data)
    except HTTPException as error:
        # The LLM is unavailable or out of quota. A return can still be started,
        # because the workflow doesn't need the LLM.
        if error.status_code in (429, 502, 503) and assistant.looks_like_new_return(question):
            logger.warning("Starting a return without the LLM (%s)", error.status_code)
            observability.annotate(
                intent="start_return", intent_source="keywords", llm_unavailable=error.status_code
            )
            result = assistant.start_return(db, user, "{}")
        else:
            raise

    if result.workflow_started:
        return workflow_reply(db, user, return_workflow.current_view(db, user.id))
    with observability.observe("recommend-products", "retriever") as step:
        # Link only the products, orders and returns the reply actually mentions.
        recommended = find_mentioned(db, result.reply)
        step.update(output=brief(recommended))
    return {
        "reply": result.reply,
        "products": recommended,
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
