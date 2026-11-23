-- Serves the audit page's user filter and its "distinct users" list (US-22). The (table_name, row_pk) and
-- occurred_at indexes from 0007 already serve the table, row and date filters.
CREATE INDEX audit_log_user_idx ON audit.audit_log (user_id, occurred_at);
