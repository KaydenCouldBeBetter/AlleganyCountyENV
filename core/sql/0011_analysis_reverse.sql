-- Reverse of 0011_analysis.sql: readonly access first, then views (they depend on the helpers), then functions.

DROP POLICY readonly_read ON core_observationqualifier;
DROP POLICY readonly_validated ON core_observation;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
        'core_sitetype', 'core_qualifier', 'core_site', 'core_welldetail', 'core_spilldetail',
        'core_remediationdetail'] LOOP
        EXECUTE format('DROP POLICY readonly_read ON %I', t);
    END LOOP;
END $$;
REVOKE SELECT ON core_locality, core_datasource, core_unit, core_parameter, core_waterclass, core_standard,
    core_sitetype, core_qualifier, core_site, core_welldetail, core_spilldetail, core_remediationdetail,
    core_observation, core_observationqualifier FROM envdb_readonly;

DROP VIEW analysis.town_latest_status;
DROP VIEW analysis.flow_condition;
DROP VIEW analysis.flow_baseline;
DROP VIEW analysis.annual_summary;
DROP VIEW analysis.monthly_summary;
DROP VIEW analysis.nearest_monitoring_site;
DROP VIEW analysis.town_pressure_density;
DROP VIEW analysis.exceedance;
DROP VIEW analysis.obs_vs_standard;
DROP VIEW analysis.usable_observation;

DROP FUNCTION analysis.trend(bigint, bigint, date, date, date, date, text);
DROP FUNCTION analysis.nearest_monitoring_sites(bigint, integer);
DROP FUNCTION analysis.pressures_near_town(bigint, numeric, text[]);
DROP FUNCTION analysis.pressures_near(bigint, numeric, text[]);
DROP FUNCTION analysis.check_radius(numeric);
DROP FUNCTION analysis.day_of_year(date);
DROP FUNCTION analysis.local_date(timestamptz);
DROP FUNCTION analysis.include_provisional();
