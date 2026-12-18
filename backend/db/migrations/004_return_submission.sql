-- Phase 16: submitting return requests and uploading photo evidence.
-- Adds columns only; nothing existing is dropped or changed.

set search_path to public, extensions;

-- Sent by the browser with each submission, so a double click or a retried request
-- finds the request that was already made instead of creating a second one.
alter table return_requests add column if not exists idempotency_key uuid;
create unique index if not exists return_requests_idempotency_idx
    on return_requests (user_id, idempotency_key) where idempotency_key is not null;

-- Where the request came from: the return form or the chatbot (Phase 17).
alter table return_requests add column if not exists channel text not null default 'form';
do $$
begin
    if not exists (
        select 1 from pg_constraint where conname = 'return_requests_channel_check'
    ) then
        alter table return_requests
            add constraint return_requests_channel_check check (channel in ('form', 'chat'));
    end if;
end;
$$;

-- A photo is uploaded for one order item before the request exists, so drafts for
-- different items never mix.
alter table return_evidence
    add column if not exists order_item_id uuid references order_items (id) on delete cascade;
create index if not exists return_evidence_drafts_idx
    on return_evidence (user_id, order_item_id) where return_request_id is null;
