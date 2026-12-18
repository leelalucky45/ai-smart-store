-- Phase 19 security review: the browser never talks to the database. Supabase's
-- API roles (anon: visitors, authenticated: signed-in users) still held TRUNCATE,
-- TRIGGER and REFERENCES on every table. Row-level security doesn't apply to
-- TRUNCATE, so take these away. Nothing is deleted or changed in the data.

revoke truncate, trigger, references on all tables in schema public from anon, authenticated;

-- Tables created later by this project's migrations don't get them either.
alter default privileges in schema public revoke truncate, trigger, references on tables from anon, authenticated;
