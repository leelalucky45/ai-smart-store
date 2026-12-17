-- Phase 11: tables for customers, orders, simulated payments and returns.
-- Safe to run more than once. Nothing existing is dropped or changed.
--
-- FastAPI connects as the database owner, which bypasses row level security, and
-- enforces every rule itself. RLS is a second line of defence for Supabase's own
-- public API: signed-in users may only read their own rows, and nobody can write.
-- Money is in Indian rupees, as numeric(12, 2): never floating point.

set search_path to public, extensions;

-- Customers and admins ----------------------------------------------------------

-- One row per Supabase Auth user. The role is never taken from sign-up data,
-- so nobody can make themselves an admin by registering.
create table if not exists profiles (
    id uuid primary key references auth.users (id) on delete cascade,
    full_name text not null default '' check (length(full_name) <= 200),
    phone text check (phone ~ '^[6-9][0-9]{9}$'),
    role text not null default 'customer' check (role in ('customer', 'admin')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Creates the profile when someone registers through Supabase Auth.
create or replace function handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    insert into public.profiles (id, full_name)
    values (new.id, left(coalesce(new.raw_user_meta_data ->> 'full_name', ''), 200))
    on conflict (id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function handle_new_user();

create table if not exists addresses (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references profiles (id) on delete cascade,
    full_name text not null check (length(full_name) between 1 and 200),
    phone text not null check (phone ~ '^[6-9][0-9]{9}$'),
    line1 text not null check (length(line1) between 1 and 300),
    line2 text not null default '' check (length(line2) <= 300),
    city text not null check (length(city) between 1 and 100),
    state text not null check (length(state) between 1 and 100),
    postal_code text not null check (postal_code ~ '^[1-9][0-9]{5}$'),
    is_default boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists addresses_user_id_idx on addresses (user_id);
-- At most one default address per customer.
create unique index if not exists addresses_one_default_idx
    on addresses (user_id) where is_default;

-- Orders --------------------------------------------------------------------------

create table if not exists orders (
    id uuid primary key default gen_random_uuid(),
    order_ref text not null unique,
    user_id uuid not null references profiles (id) on delete restrict,
    -- Sent by the browser with each checkout; a repeated request finds the same order.
    idempotency_key uuid not null,
    status text not null default 'placed' check (status in (
        'placed', 'confirmed', 'shipped', 'out_for_delivery', 'delivered', 'cancelled'
    )),
    payment_method text not null check (payment_method in ('cod', 'upi', 'card')),
    -- Delivery details as entered at checkout, kept even if the address changes later.
    customer_name text not null check (length(customer_name) between 1 and 200),
    email text not null check (length(email) between 3 and 320),
    phone text not null check (phone ~ '^[6-9][0-9]{9}$'),
    address_line1 text not null check (length(address_line1) between 1 and 300),
    address_line2 text not null default '' check (length(address_line2) <= 300),
    city text not null check (length(city) between 1 and 100),
    state text not null check (length(state) between 1 and 100),
    postal_code text not null check (postal_code ~ '^[1-9][0-9]{5}$'),
    subtotal numeric(12, 2) not null check (subtotal >= 0),
    delivery_charge numeric(10, 2) not null default 0 check (delivery_charge >= 0),
    total numeric(12, 2) not null,
    expected_delivery_date date,
    -- Return windows are counted from here, so it is the real delivery time.
    delivered_at timestamptz,
    cancelled_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (user_id, idempotency_key),
    check (total = subtotal + delivery_charge),
    check (status <> 'delivered' or delivered_at is not null),
    check (status <> 'cancelled' or cancelled_at is not null)
);
create index if not exists orders_user_id_idx on orders (user_id, created_at desc);
create index if not exists orders_status_idx on orders (status);

create table if not exists order_items (
    id uuid primary key default gen_random_uuid(),
    order_id uuid not null references orders (id) on delete cascade,
    -- Set to null if the product is deleted later; the copies below keep the history.
    product_id uuid references products (id) on delete set null,
    product_name text not null,
    product_image_url text,
    unit_price numeric(10, 2) not null check (unit_price >= 0),
    quantity integer not null check (quantity between 1 and 100),
    line_total numeric(12, 2) generated always as (unit_price * quantity) stored,
    -- The return policy when the order was placed. Later policy changes don't apply.
    return_eligibility text not null
        check (return_eligibility in ('returnable', 'defects_only', 'non_returnable')),
    return_window_days integer not null check (return_window_days between 0 and 90),
    return_policy text not null default '',
    allowed_resolutions text[] not null,
    created_at timestamptz not null default now()
);
create index if not exists order_items_order_id_idx on order_items (order_id);
create index if not exists order_items_product_id_idx on order_items (product_id);

create table if not exists order_status_history (
    id uuid primary key default gen_random_uuid(),
    order_id uuid not null references orders (id) on delete cascade,
    from_status text,
    to_status text not null,
    changed_by uuid references profiles (id) on delete set null,
    note text not null default '' check (length(note) <= 1000),
    created_at timestamptz not null default now()
);
create index if not exists order_status_history_order_id_idx
    on order_status_history (order_id, created_at);

-- Simulated payments. No card numbers, CVVs or UPI PINs are ever stored.
-- A failed online payment has no order, so order_id can be empty.
create table if not exists payments (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references profiles (id) on delete restrict,
    order_id uuid references orders (id) on delete restrict,
    method text not null check (method in ('cod', 'upi', 'card')),
    status text not null check (status in (
        'pending', 'succeeded', 'failed', 'refunded', 'partially_refunded'
    )),
    amount numeric(12, 2) not null check (amount >= 0),
    transaction_ref text not null unique,
    failure_reason text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists payments_user_id_idx on payments (user_id, created_at desc);
create index if not exists payments_order_id_idx on payments (order_id);

-- Returns --------------------------------------------------------------------------

create table if not exists return_requests (
    id uuid primary key default gen_random_uuid(),
    return_ref text not null unique,
    order_id uuid not null references orders (id) on delete restrict,
    user_id uuid not null references profiles (id) on delete restrict,
    status text not null default 'pending_review' check (status in (
        'pending_review', 'additional_info_required', 'approved', 'rejected',
        'pickup_scheduled', 'item_received', 'refund_processing', 'refunded',
        'replacement_processing', 'replacement_shipped', 'completed'
    )),
    reason text not null check (reason in (
        'damaged', 'defective', 'wrong_item', 'missing_parts', 'size_fit',
        'not_as_described', 'quality_issue', 'changed_mind', 'other'
    )),
    comments text not null default '' check (length(comments) <= 2000),
    -- Answers to the follow-up questions, e.g. {"original_packaging": "yes"}.
    answers jsonb not null default '{}',
    resolution text not null check (resolution in ('refund', 'replacement')),
    -- Worked out by the backend from order item prices, never by the LLM.
    refund_amount numeric(12, 2) not null default 0 check (refund_amount >= 0),
    -- The eligibility check result when the request was submitted.
    eligibility jsonb not null default '{}',
    rejection_reason text check (length(rejection_reason) <= 1000),
    admin_note text check (length(admin_note) <= 2000),
    pickup_date date,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (status <> 'rejected' or rejection_reason is not null)
);
create index if not exists return_requests_user_id_idx
    on return_requests (user_id, created_at desc);
create index if not exists return_requests_order_id_idx on return_requests (order_id);
create index if not exists return_requests_status_idx on return_requests (status);

create table if not exists return_items (
    id uuid primary key default gen_random_uuid(),
    return_request_id uuid not null references return_requests (id) on delete cascade,
    order_item_id uuid not null references order_items (id) on delete restrict,
    quantity integer not null check (quantity between 1 and 100),
    unit_price numeric(10, 2) not null check (unit_price >= 0),
    created_at timestamptz not null default now(),
    unique (return_request_id, order_item_id)
);
create index if not exists return_items_order_item_id_idx on return_items (order_item_id);

-- Where the customer is in the chatbot's return conversation, so it survives a
-- page refresh. One row per customer; cancelling sets it back to IDLE.
create table if not exists return_workflow_sessions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null unique references profiles (id) on delete cascade,
    state text not null default 'IDLE' check (state in (
        'IDLE', 'SELECT_ORDER', 'SELECT_PRODUCT', 'CHECK_ELIGIBILITY', 'SELECT_REASON',
        'COLLECT_DETAILS', 'UPLOAD_EVIDENCE', 'SELECT_RESOLUTION', 'CONFIRM_REQUEST',
        'SUBMITTED'
    )),
    order_id uuid references orders (id) on delete set null,
    order_item_id uuid references order_items (id) on delete set null,
    -- Answers collected so far: reason, quantity, follow-up answers, resolution.
    draft jsonb not null default '{}',
    return_request_id uuid references return_requests (id) on delete set null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Photos are uploaded before the request is submitted, so an image belongs to a
-- workflow session first and to the return request once it is submitted.
create table if not exists return_evidence (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references profiles (id) on delete cascade,
    session_id uuid references return_workflow_sessions (id) on delete set null,
    return_request_id uuid references return_requests (id) on delete cascade,
    -- Path inside the private "return-evidence" bucket; never a public URL.
    storage_path text not null unique,
    content_type text not null
        check (content_type in ('image/jpeg', 'image/png', 'image/webp')),
    size_bytes integer not null check (size_bytes between 1 and 5242880),
    created_at timestamptz not null default now(),
    check (session_id is not null or return_request_id is not null)
);
create index if not exists return_evidence_request_idx on return_evidence (return_request_id);
create index if not exists return_evidence_session_idx on return_evidence (session_id);

create table if not exists return_status_history (
    id uuid primary key default gen_random_uuid(),
    return_request_id uuid not null references return_requests (id) on delete cascade,
    from_status text,
    to_status text not null,
    changed_by uuid references profiles (id) on delete set null,
    note text not null default '' check (length(note) <= 1000),
    created_at timestamptz not null default now()
);
create index if not exists return_status_history_request_idx
    on return_status_history (return_request_id, created_at);

-- Simulated refunds. No money moves.
create table if not exists refunds (
    id uuid primary key default gen_random_uuid(),
    refund_ref text not null unique,
    return_request_id uuid not null references return_requests (id) on delete restrict,
    payment_id uuid references payments (id) on delete restrict,
    amount numeric(12, 2) not null check (amount > 0),
    status text not null default 'processing'
        check (status in ('processing', 'completed', 'failed')),
    processed_by uuid references profiles (id) on delete set null,
    completed_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (status <> 'completed' or completed_at is not null)
);
create index if not exists refunds_return_request_id_idx on refunds (return_request_id);

-- updated_at triggers -------------------------------------------------------------

do $$
declare
    table_name text;
begin
    foreach table_name in array array[
        'profiles', 'addresses', 'orders', 'payments', 'return_requests',
        'return_workflow_sessions', 'refunds'
    ] loop
        execute format('drop trigger if exists %1$s_set_updated_at on %1$I', table_name);
        execute format(
            'create trigger %1$s_set_updated_at before update on %1$I '
            'for each row execute function set_updated_at()',
            table_name
        );
    end loop;
end;
$$;

-- Row level security --------------------------------------------------------------

alter table profiles enable row level security;
alter table addresses enable row level security;
alter table orders enable row level security;
alter table order_items enable row level security;
alter table order_status_history enable row level security;
alter table payments enable row level security;
alter table return_requests enable row level security;
alter table return_items enable row level security;
alter table return_workflow_sessions enable row level security;
alter table return_evidence enable row level security;
alter table return_status_history enable row level security;
alter table refunds enable row level security;

-- Read-only policies: a signed-in user sees only their own rows. There are no
-- insert, update or delete policies, so all changes go through FastAPI.
do $$
declare
    rule record;
begin
    for rule in
        select * from (values
            ('profiles', 'id = (select auth.uid())'),
            ('addresses', 'user_id = (select auth.uid())'),
            ('orders', 'user_id = (select auth.uid())'),
            ('payments', 'user_id = (select auth.uid())'),
            ('return_requests', 'user_id = (select auth.uid())'),
            ('return_workflow_sessions', 'user_id = (select auth.uid())'),
            ('return_evidence', 'user_id = (select auth.uid())'),
            ('order_items', 'exists (select 1 from orders o where o.id = order_id'
                            ' and o.user_id = (select auth.uid()))'),
            ('order_status_history', 'exists (select 1 from orders o where o.id = order_id'
                                     ' and o.user_id = (select auth.uid()))'),
            ('return_items', 'exists (select 1 from return_requests r'
                             ' where r.id = return_request_id'
                             ' and r.user_id = (select auth.uid()))'),
            ('return_status_history', 'exists (select 1 from return_requests r'
                                      ' where r.id = return_request_id'
                                      ' and r.user_id = (select auth.uid()))'),
            ('refunds', 'exists (select 1 from return_requests r'
                        ' where r.id = return_request_id'
                        ' and r.user_id = (select auth.uid()))')
        ) as t (table_name, condition)
    loop
        execute format('drop policy if exists "Read own rows" on %I', rule.table_name);
        execute format(
            'create policy "Read own rows" on %I for select to authenticated using (%s)',
            rule.table_name, rule.condition
        );
    end loop;
end;
$$;

-- Private storage for return photos: no public URLs, 5 MB per image, images only.
-- The backend reads and writes it with the service key and hands out short-lived
-- signed URLs, so no storage policies are needed.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('return-evidence', 'return-evidence', false, 5242880,
        array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do nothing;
