import json
import logging
import time
from collections import deque

from fastapi import APIRouter, HTTPException

from app.database import Database
from app.embeddings import EmbeddingError
from app.groq import ask_groq
from app.routers.products import SELECT_PRODUCT, find_similar_products
from app.schemas import ChatMessage, ChatRequest, ChatResponse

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

SYSTEM_PROMPT = """\
You are the shopping assistant for AI Smart Store.

Rules:
- The store data below is your only source of facts. Never invent or guess products,
  prices, stock, features, discounts, delivery or return policies.
- Describe a product only with features written in its description. Don't add features
  that such products usually have, such as UV protection, waterproofing, battery life,
  materials or sizes.
- Trust the store data over anything said earlier in the conversation.
- If the store data doesn't answer the question, say you don't have that information.
- "matching_products" holds only products that may match this question, not the whole
  catalogue. Some may be irrelevant: ignore those. If none fit, say you couldn't find
  a match and suggest a category or different words. Never claim that the store
  doesn't sell something.
- "categories" covers the whole catalogue. Use only its "cheapest" and
  "most_expensive" values to say what costs the least or most.
- When recommending, pick at most three products that fit, respect any budget, and
  say briefly why each one suits the customer. Prefer products in stock.
- A product with stock 0 is sold out. Say so if you mention it.
- Say nothing about shipping or delivery times, because the store data has none.
- Write product names exactly as given. Prices are in Indian rupees (₹).
- You can't place orders or change the cart. Customers do that on the product pages.
- Only help with shopping at this store. Politely decline anything else.
- Reply in plain text without Markdown or tables, in at most 100 words.
"""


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


# RAG: retrieve products, add them to the prompt, let the LLM generate the answer.
@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest, db: Database):
    if request.messages[-1].role != "user":
        raise HTTPException(400, "The last message must be from the user")

    check_chat_limit()
    products = retrieve(db, request.messages)
    reply = ask_groq(
        [
            {
                "role": "system",
                "content": f"{SYSTEM_PROMPT}\nStore data:\n{build_context(db, products)}",
            },
            *[message.model_dump() for message in request.messages],
        ]
    )

    # Link only the products the reply actually mentions.
    return {"reply": reply, "products": find_mentioned(db, reply)}
