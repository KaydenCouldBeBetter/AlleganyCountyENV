-- Phase 7 (docs/session-11-deployment.md): the cache table Django's DatabaseCache uses in production, so several
-- Gunicorn processes share the email limits (accounts/limits.py, accounts/emails.py). The same columns and index as
-- `manage.py createcachetable`. Outside row-level security, like django_session: the limits are counted before the
-- database knows who is asking, and the keys are SHA-256 hashes, never an address. Only the web app uses it. Not
-- audited: short-lived counters.
CREATE TABLE django_cache (
    cache_key varchar(255) NOT NULL PRIMARY KEY,
    value text NOT NULL,
    expires timestamp with time zone NOT NULL
);
CREATE INDEX django_cache_expires ON django_cache (expires);
GRANT SELECT, INSERT, UPDATE, DELETE ON django_cache TO envdb_web;
