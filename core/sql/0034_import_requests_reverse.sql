-- As in 0009. (The request table, with its grants and policies, is dropped by the migration.)
GRANT INSERT, UPDATE ON core_importrun TO envdb_web;
CREATE POLICY staff_insert ON core_importrun FOR INSERT TO envdb_web WITH CHECK (
    (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND run_by_id = (SELECT app_user_id())));
CREATE POLICY staff_update ON core_importrun FOR UPDATE TO envdb_web USING (
    (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND run_by_id = (SELECT app_user_id())))
  WITH CHECK (
    (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND run_by_id = (SELECT app_user_id())));
