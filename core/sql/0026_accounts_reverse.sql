-- Runs before Django drops the two tables. Audit rows already written for core_account stay: the log outlives
-- what it records.
DROP TRIGGER audit_row_change ON public.core_account;
REVOKE ALL ON core_account, core_accounttoken FROM envdb_web;
