-- Phase 11: return policy fields on products, updated_at timestamps and unique names.
-- Existing products keep their data; new columns get safe defaults, and
-- scripts/seed_catalogue.py fills in each category's policy afterwards.

set search_path to public, extensions;

-- Shared by every table with an updated_at column.
create or replace function set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

alter table products
    -- returnable: any listed reason. defects_only: only damaged, defective, wrong or
    -- missing items (e.g. opened personal care). non_returnable: no returns at all.
    add column if not exists return_eligibility text not null default 'returnable',
    -- Counted from the delivery date, not the order date.
    add column if not exists return_window_days integer not null default 7,
    add column if not exists return_policy text not null default '',
    add column if not exists allowed_resolutions text[] not null
        default array['refund', 'replacement'],
    add column if not exists updated_at timestamptz not null default now();

-- "add constraint" has no "if not exists", so each check is added only once.
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'products_return_eligibility_check') then
        alter table products add constraint products_return_eligibility_check
            check (return_eligibility in ('returnable', 'defects_only', 'non_returnable'));
    end if;
    if not exists (select 1 from pg_constraint where conname = 'products_return_window_days_check') then
        alter table products add constraint products_return_window_days_check
            check (return_window_days between 0 and 90);
    end if;
    if not exists (select 1 from pg_constraint where conname = 'products_allowed_resolutions_check') then
        alter table products add constraint products_allowed_resolutions_check
            check (allowed_resolutions <@ array['refund', 'replacement']
                   and (cardinality(allowed_resolutions) > 0
                        or return_eligibility = 'non_returnable'));
    end if;
end;
$$;

drop trigger if exists products_set_updated_at on products;
create trigger products_set_updated_at
    before update on products
    for each row execute function set_updated_at();

-- Product names are unique (ignoring case), so seeding can never add duplicates.
create unique index if not exists products_name_key on products (lower(name));
