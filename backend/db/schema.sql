-- Safe to run more than once. Apply with: python -m scripts.setup_db

-- Supabase keeps extensions in their own schema.
create schema if not exists extensions;
create extension if not exists vector with schema extensions;
set search_path to public, extensions;

create table if not exists categories (
    id uuid primary key default gen_random_uuid(),
    name text not null unique,
    created_at timestamptz not null default now()
);

create table if not exists products (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    description text not null default '',
    price numeric(10, 2) not null check (price >= 0),
    -- "restrict" stops a category being deleted while products still use it.
    category_id uuid not null references categories (id) on delete restrict,
    image_url text,
    stock integer not null default 0 check (stock >= 0),
    -- 384 is the output size of the all-MiniLM-L6-v2 embedding model.
    -- Empty until scripts/embed_products.py or the API fills it in.
    embedding vector(384),
    created_at timestamptz not null default now()
);

create index if not exists products_category_id_idx on products (category_id);

-- Supabase also exposes public tables through its own web API. Row level security
-- with no policies blocks that route, so data is only reachable through FastAPI.
alter table categories enable row level security;
alter table products enable row level security;

-- Returns the products closest in meaning to the query embedding.
-- "<=>" is cosine distance (0 = same direction), so similarity is 1 - distance.
-- No vector index: for a small catalogue an exact scan is fast and fully accurate.
create or replace function match_products(
    query_embedding vector(384),
    match_count integer default 5,
    min_similarity double precision default 0
)
returns table (
    id uuid,
    name text,
    description text,
    price numeric,
    category_id uuid,
    image_url text,
    stock integer,
    similarity double precision
)
language sql
stable
set search_path = public, extensions
as $$
    select
        p.id, p.name, p.description, p.price, p.category_id, p.image_url, p.stock,
        1 - (p.embedding <=> query_embedding) as similarity
    from products p
    where p.embedding is not null
      and 1 - (p.embedding <=> query_embedding) >= min_similarity
    order by p.embedding <=> query_embedding
    limit match_count;
$$;
