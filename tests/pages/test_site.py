"""P-04 / P-05 site detail (web.views.site_detail, sites/detail.html; docs/session-7-site-pages-plan.md steps 2–3):
header, water class and citation, source and retrieval date, About, pressures within 2 km, Latest results, measure
and period. The chart and table come in later steps. Fixture county 99001: 'Alfred gage' (stream_gage, source
'Test source') has one validated, one provisional and one rejected dissolved-oxygen reading, all taken now()."""
import html
import re
from datetime import date, timedelta
from unittest import mock

from django.db import connections
from django.test import SimpleTestCase

from web.sites import (coordinates, day_number, default_measure, is_daily, pager, part_of_month, site_code,
                       standard_label, years_before)

from .base import DB, PageTestCase


def text(page):
    """The page's main content as a reader sees it: tags removed, entities decoded, spaces collapsed."""
    main = page[page.find('<main'):page.find('</main>')]
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', main))).strip()


class SiteHelperTests(SimpleTestCase):
    def test_header_code_only_where_it_reads_as_a_site_number(self):
        class FakeSite:
            def __init__(self, source_site_id):
                self.source_site_id = source_site_id
        cases = {'USGS-04221000': 'USGS 04221000', 'USGS-421300078160001': 'USGS 421300078160001',
                 '21NYDECA_WQX-24832': '', 'CHESAPEAKEMONITORINGCOOP-CMC.CSI.McHenry Valley Creek': '', 'A1': ''}
        for source_id, shown in cases.items():
            with self.subTest(source_id=source_id):
                self.assertEqual(site_code(FakeSite(source_id)), shown)

    def test_coordinates_read_as_degrees_north_and_west(self):
        from django.contrib.gis.geos import Point
        self.assertEqual(coordinates(Point(-77.9364, 42.1178)), '42.1178° N, 77.9364° W')

    def test_years_before_keeps_the_calendar_day(self):
        self.assertEqual(years_before(date(2026, 11, 25), 1), date(2025, 11, 25))
        self.assertEqual(years_before(date(2028, 2, 29), 1), date(2027, 2, 28))   # no Feb 29 in 2027
        self.assertEqual(years_before(date(2028, 2, 29), 4), date(2024, 2, 29))

    def test_daily_means_30_or_more_readings_on_half_the_days(self):
        day = date(2026, 1, 1)

        def measure(count, span_days):
            return {'count': count, 'first': day, 'last': day + timedelta(days=span_days - 1)}
        self.assertTrue(is_daily(measure(3980, 3980)))     # the Wellsville gage
        self.assertTrue(is_daily(measure(30, 60)))         # exactly half the days
        self.assertFalse(is_daily(measure(30, 61)))        # fewer than half
        self.assertFalse(is_daily(measure(12, 12)))        # too few to be a series, even if consecutive
        self.assertFalse(is_daily(measure(1, 1)))          # a single visit

    def test_default_measure(self):
        a = {'code': 'a', 'name': 'Arsenic', 'count': 2}
        b = {'code': 'b', 'name': 'Chloride', 'count': 9}
        c = {'code': 'c', 'name': 'Boron', 'count': 9}
        self.assertIs(default_measure([a, b, c], {}), c)                                       # most readings, by name
        self.assertIs(default_measure([a, b, c], {'a': date(2024, 7, 1)}), a)                  # an exceedance wins
        self.assertIs(default_measure([a, b, c], {'a': date(2020, 1, 1), 'b': date(2024, 1, 1)}), b)   # most recent

    def test_chart_helpers(self):
        self.assertEqual(day_number(date(1970, 1, 1)), 0)
        self.assertEqual(day_number(date(2016, 1, 1)), 16801)
        base = {'limit_value': 6, 'citation': '6 NYCRR 703.3'}
        self.assertEqual(standard_label({**base, 'comparator': 'min', 'compare_statistic': 'value'}, 'mg/L'),
                         'Standard: at least 6 mg/L (6 NYCRR 703.3)')
        self.assertEqual(standard_label({**base, 'comparator': 'min', 'compare_statistic': 'daily_mean'}, 'mg/L'),
                         'Standard: daily average at least 6 mg/L (6 NYCRR 703.3)')
        self.assertEqual(standard_label({**base, 'comparator': 'max', 'compare_statistic': 'value'}, 'µg/L'),
                         'Standard: at most 6 µg/L (6 NYCRR 703.3)')

    def test_dec_labels_and_status_phrases(self):
        from web.sites import dec_label, status_phrase
        self.assertEqual(dec_label('AC', {'AC': 'Active'}), 'Active')
        self.assertEqual(dec_label('CO', {'AC': 'Active'}), 'Code CO (not in DEC’s dictionary)')
        self.assertEqual(dec_label('', {}), 'Not reported')
        rows = lambda *conditions: [{'condition': c} for c in conditions]  # noqa: E731
        self.assertEqual(status_phrase(rows('exceeds', 'meets')), '1 measure exceeds')
        self.assertEqual(status_phrase(rows('exceeds', 'exceeds')), '2 measures exceed')
        self.assertEqual(status_phrase(rows('normal')), 'Normal flow')
        self.assertEqual(status_phrase(rows('lower_than_usual')), 'Lower than usual flow')
        self.assertEqual(status_phrase(rows('meets', 'no_standard')), 'Meets standards')
        self.assertEqual(status_phrase(rows('no_standard')), 'No standard')
        self.assertEqual(status_phrase([]), 'No readings yet')

    def test_part_of_month(self):
        self.assertEqual([part_of_month(date(2026, 10, d)) for d in (1, 10, 11, 20, 21, 31)],
                         ['early October', 'early October', 'mid October', 'mid October', 'late October',
                          'late October'])

    def test_pager(self):
        from django.http import QueryDict

        def pages(total, query='', size=10):
            p = pager(QueryDict(query), total, size)
            return [('…' if x.get('gap') else x['number']) for x in p['pages']], p
        for total in (0, 1, 10):                                   # everything fits: no pager
            self.assertEqual(pages(total)[0], [])
        numbers, p = pages(100, 'period=all&page=5')
        self.assertEqual(numbers, [1, '…', 4, 5, 6, '…', 10])
        self.assertEqual((p['first'], p['last'], p['total']), (40, 50, 100))
        self.assertEqual(p['pages'][0]['url'], '?period=all')    # page 1 has no ?page=, other choices are kept
        self.assertEqual((p['previous'], p['next']), ('?period=all&page=4', '?period=all&page=6'))
        self.assertEqual(pages(25, 'page=x')[1]['page'], 1)        # unreadable: the first page
        self.assertEqual(pages(25, 'page=99')[1]['page'], 3)       # past the end: the last page
        _, last = pages(25, 'page=3')
        self.assertEqual((last['first'], last['last'], last['next']), (20, 25, None))


class SitePageTests(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT id FROM core_waterclass WHERE code = 'C(T)'")
        c_t = cur.fetchone()[0]
        cur.execute("UPDATE core_site SET water_class_id = %s, water_class_citation = '6 NYCRR 821.6 Table I, item 5' "
                    "WHERE id = %s", [c_t, cls.alfred_site])
        # A made-up minimum for the fixture's dissolved oxygen in class C(T): the 5 mg/L readings fall below it.
        cur.execute("INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, "
                    "averaging_period, citation, effective_from) "
                    "VALUES (%s, %s, 'min', 6, 'value', 'single_sample', 'Test citation 703.3', '2008-06-12')",
                    [cls.param, c_t])
        # A succeeded import three days ago, then a failed one yesterday: the page shows the success (0025, D81).
        for days_ago, status in ((3, 'succeeded'), (1, 'failed')):
            cur.execute("INSERT INTO core_importrun (data_source_id, started_at, finished_at, status, rows_added, "
                        "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) "
                        "VALUES (%s, now() - %s * interval '1 day', now() - %s * interval '1 day', %s, 1, 0, 0, 0, '', '')",
                        [cls.source, days_ago, days_ago, status])
        cur.execute("SELECT ((now() - interval '3 days') AT TIME ZONE 'America/New_York')::date")
        cls.retrieved = cur.fetchone()[0]

        def place(name, site_type, lon, lat, precision='exact'):
            cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, "
                        "location, location_precision) VALUES (%s, %s, %s, %s, '', ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s) "
                        "RETURNING id", [name, site_type, cls.source, name, lon, lat, precision])
            return cur.fetchone()[0]
        cls.near_well = place('Near well', 'oil_gas_well', -107.94, 42.25)            # about 0.8 km from the gage
        cls.far_cleanup = place('Far cleanup', 'remediation_site', -107.95, 42.30)     # about 5.5 km
        cls.town_spill = place('Town spill', 'spill', -107.96, 42.26, precision='town')   # D67: no real point
        cls.bare_well = place('Bare well', 'oil_gas_well', -107.92, 42.30)             # no detail row (step 7)
        # P-06 details. 'CO' is a status code missing from DEC's dictionary (11 such Allegany wells, Nov 2026).
        cur.execute("INSERT INTO core_welldetail (site_id, site_type_code, api_well_number, well_type, well_status, "
                    "spud_date, total_depth_ft) VALUES (%s, 'oil_gas_well', '31-003-99999-00-00', 'OD', 'CO', "
                    "'1998-06-02', 1840)", [cls.near_well])
        cur.execute("INSERT INTO core_remediationdetail (site_id, site_type_code, dec_site_number, program, "
                    "classification, status) VALUES (%s, 'remediation_site', '999001', 'HW', '04', '')",
                    [cls.far_cleanup])
        cur.execute("INSERT INTO core_spilldetail (site_id, site_type_code, spill_number, spill_date, "
                    "material_spilled, quantity_gallons, closed_date) "
                    "VALUES (%s, 'spill', '9900001', '2016-10-12', 'hydraulic oil', 1, NULL)", [cls.town_spill])
        cls.empty_well = place('Empty well', 'groundwater_well', -107.94, 42.24)       # no readings at all
        cls.unchecked_well = place('Unchecked well', 'groundwater_well', -107.93, 42.24)
        cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                    "entered_by_id, status, reject_reason) VALUES (%s, %s, now(), 7, %s, %s, 'provisional', '')",
                    [cls.unchecked_well, cls.param, cls.source, cls.kayden])           # Public must never see it

        # Measure and period (D79). A second measure with no standard, in the fixture's unit.
        cur.execute("INSERT INTO core_parameter (code, name, canonical_unit_id, plausible_min, plausible_max) "
                    "SELECT 'WT', 'Water temperature (test)', canonical_unit_id, 0, 25 FROM core_parameter WHERE id = %s "
                    "RETURNING id", [cls.param])
        cls.temp = cur.fetchone()[0]

        def readings(site, parameter, value, days_ago):
            # Noon New York time on the local day d days back, so each reading has its own local day whatever the
            # hour the tests run (at 11 PM, "now minus d days" put two readings on the day the clocks went back).
            for d in days_ago:
                cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                            "entered_by_id, status, reject_reason) "
                            "VALUES (%s, %s, ((now() AT TIME ZONE 'America/New_York')::date - %s + time '12:00') "
                            "AT TIME ZONE 'America/New_York', %s, %s, %s, 'validated', '')",
                            [site, parameter, d, value, cls.source, cls.kayden])
        # Sampled: one dissolved-oxygen reading below the C(T) minimum, three temperature readings (no standard).
        cls.sampled = place('Sampled stream', 'water_quality_site', -107.96, 42.24)
        cur.execute('UPDATE core_site SET water_class_id = %s, water_class_citation = %s WHERE id = %s',
                    [c_t, '6 NYCRR 821.6 Table I, item 5', cls.sampled])
        readings(cls.sampled, cls.param, 5, [700])
        readings(cls.sampled, cls.temp, 12, [900, 800, 600])
        # A non-detect, "< 8", 500 days ago: against the minimum of 6 it can't be compared (D76).
        readings(cls.sampled, cls.param, 8, [500])
        cur.execute("INSERT INTO core_observationqualifier (observation_id, qualifier_id) "
                    "SELECT o.id, q.id FROM core_observation o, core_qualifier q "
                    "WHERE o.site_id = %s AND o.parameter_id = %s AND o.value = 8 AND q.code = '<'",
                    [cls.sampled, cls.param])
        # Trout spawning: only a daily-mean minimum of 9, so the plain 8 exceeds through its day's mean alone.
        cls.trout = place('Trout stream', 'water_quality_site', -107.98, 42.24)
        cur.execute("SELECT id FROM core_waterclass WHERE code = 'C(TS)'")
        c_ts = cur.fetchone()[0]
        cur.execute('UPDATE core_site SET water_class_id = %s, water_class_citation = %s WHERE id = %s',
                    [c_ts, '6 NYCRR 821.6 Table I, item 393', cls.trout])
        cur.execute("INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, "
                    "averaging_period, citation, effective_from) "
                    "VALUES (%s, %s, 'min', 9, 'daily_mean', 'daily_average', 'Test daily 703.3', '2008-06-12')",
                    [cls.param, c_ts])
        readings(cls.trout, cls.param, 8, [100])
        # Daily: 40 readings on 40 consecutive days.
        cls.daily_well = place('Daily well', 'groundwater_well', -107.97, 42.24)
        readings(cls.daily_well, cls.temp, 10, range(1, 41))
        # Stream gage (P-05): streamflow rising from 1 (40 days ago) to 40 ft³/s (yesterday). Each day's band is
        # its ±7-day neighbours (analysis.flow_baseline): yesterday is higher than usual, day 20 normal, day 40 lower.
        # Chart (step 5b): three dissolved-oxygen readings in class C(T) (minimum 6): 5 beyond it, '< 8', and 7.
        cls.charted = place('Charted stream', 'water_quality_site', -107.96, 42.23)
        cur.execute('UPDATE core_site SET water_class_id = %s, water_class_citation = %s WHERE id = %s',
                    [c_t, '6 NYCRR 821.6 Table I, item 5', cls.charted])
        readings(cls.charted, cls.param, 5, [300])
        readings(cls.charted, cls.param, 8, [200])
        readings(cls.charted, cls.param, 7, [100])
        cur.execute("INSERT INTO core_observationqualifier (observation_id, qualifier_id) "
                    "SELECT o.id, q.id FROM core_observation o, core_qualifier q "
                    "WHERE o.site_id = %s AND o.value = 8 AND q.code = '<'", [cls.charted])
        # Step 6: a provisional 9 mg/L, 50 days ago. Public never sees it; an Analyst only with ?provisional=1.
        cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                    "entered_by_id, status, reject_reason) "
                    "VALUES (%s, %s, ((now() AT TIME ZONE 'America/New_York')::date - 50 + time '12:00') "
                    "AT TIME ZONE 'America/New_York', 9, %s, %s, 'provisional', '')",
                    [cls.charted, cls.param, cls.source, cls.kayden])
        cls.flow_gage = place('Flow gage', 'stream_gage', -107.99, 42.24)
        cur.execute("SELECT id FROM core_parameter WHERE code = 'streamflow'")
        streamflow = cur.fetchone()[0]
        for d in range(1, 41):
            readings(cls.flow_gage, streamflow, 41 - d, [d])

    def page(self, site=None, who=None):
        r = self.get(f'/sites/{site or self.alfred_site}/', who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_header_names_the_site_its_town_class_and_source(self):
        page = self.page()
        self.assertIn('<title>Alfred gage — Allegany Env Data</title>', page)
        self.assertIn('<h1>Alfred gage</h1>', page)
        shown = text(page)
        for words in ('Home Towns Town of Alfred Alfred gage',                     # breadcrumb
                      'Stream gage',
                      'Water class C(T) · 6 NYCRR 821.6 Table I, item 5',
                      f'Source: Test source · retrieved {self.retrieved:%Y-%m-%d}',
                      'Indicative only: shows proximity and screening comparisons, not cause.'):
            with self.subTest(words=words):
                self.assertIn(words, shown)
        self.assertIn('href="/towns/9900101000/"', page)

    def test_a_site_without_a_class_or_an_import_says_so(self):
        page = text(self.page(self.almond_site))
        self.assertIn('No water class', page)
        self.assertIn('Water class None assigned', page)

    def test_about_counts_only_what_the_page_shows(self):
        """Validated readings only: Public never sees the provisional or rejected one, and an Analyst sees the same
        until the provisional toggle (a later step) is on (D46)."""
        for who in (None, 'jordan', 'kayden'):
            with self.subTest(who=who):
                shown = text(self.page(who=who))
                self.assertIn('Measures Dissolved oxygen', shown)
                self.assertRegex(shown, r'Readings 1, \d{4}')

    def test_live_when_the_site_reported_in_the_last_three_days(self):
        self.assertIn('ae-badge--live', self.page())

    def test_pressures_within_2_km(self):
        """The well 0.8 km away counts; the cleanup site 5.5 km away does not; the spill known only to its town is
        reported apart (D67)."""
        shown = text(self.page())
        self.assertIn('Pressures within 2 km 1 oil and gas well', shown)
        self.assertNotIn('cleanup site', shown.split('Pressures within 2 km')[1].split('Straight-line')[0])
        self.assertIn('1 spill in the Town of Alfred is known only to the town, so not counted here.', shown)
        self.assertIn('href="/?town=9900101000"', self.page())

    def latest(self, site=None, who=None):
        """The 'Latest results' panel as a reader sees it."""
        shown = text(self.page(site, who))
        return shown.split('Latest results', 1)[1].split('What does “exceeds” mean here?')[0]

    def test_latest_results_compare_each_measure_with_its_standard(self):
        """Kayden, Nov 25: the site opens with each measure's latest reading, worded as on the town page."""
        page = self.page()
        self.assertIn('<caption class="ae-visually-hidden">Latest results at this site</caption>', page)
        self.assertIn('Dissolved oxygen 5 mg/L Min 6 mg/L Test citation 703.3 Exceeds standard', self.latest())

    def test_latest_results_name_only_the_measure(self):
        """The page is the site, so the first column has no site name or code (unlike the town page)."""
        latest = self.latest()
        self.assertNotIn('Alfred gage', latest)
        self.assertNotIn('Site and measure', latest)
        self.assertIn('Measure Latest value Compared with Status Date', latest)

    def test_latest_results_has_no_links(self):
        """The town page shares this table and links each site's name; here the page is the site, so the first column
        is only the measure, and nothing in the table is a link."""
        table = re.search(r'<caption[^>]*>Latest results at this site</caption>.*?</table>', self.page(), re.S).group(0)
        self.assertIn('Dissolved oxygen', table)
        self.assertNotIn('<a ', table)

    def test_latest_results_at_a_site_without_a_class_are_not_compared(self):
        """Almond gage has no water class, but dissolved oxygen has a standard (for C(T)): 'Not compared', not
        'No standard' (Kayden, Nov 25)."""
        latest = self.latest(self.almond_site)
        self.assertIn('Dissolved oxygen 5 mg/L Not compared This site has no water class yet Not compared', latest)
        self.assertNotIn('No standard', latest)

    def test_latest_results_never_show_provisional_readings_to_public(self):
        """RLS hides the well's only (provisional) reading from Public, also with ?provisional=1 in the URL."""
        for path in (f'/sites/{self.unchecked_well}/', f'/sites/{self.unchecked_well}/?provisional=1'):
            with self.subTest(path=path):
                r = self.get(path)
                self.assertEqual(r.status_code, 200)
                shown = text(r.content.decode())
                self.assertIn('Latest results No validated readings here yet.', shown)
                self.assertNotIn('7 mg/L', shown)

    def test_latest_results_empty_when_a_site_has_no_readings(self):
        self.assertIn('No validated readings here yet.', self.latest(self.empty_well))

    def selected(self, page, name):
        """The value of the selected option of <select name=name>."""
        select = page[page.find(f'name="{name}"'):]
        return re.search(r'<option value="([^"]+)" selected>', select[:select.find('</select>')]).group(1)

    def today(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT (now() AT TIME ZONE 'America/New_York')::date")
        return cur.fetchone()[0]

    def test_a_sampled_site_opens_on_its_exceedance_since_2016(self):
        """D79: the measure with the most recent exceedance wins over the one with more readings; sampled measures
        open on 'Since 2016'."""
        page = self.page(self.sampled)
        self.assertEqual((self.selected(page, 'measure'), self.selected(page, 'period')), ('DO', 'all'))
        self.assertIn(f'Showing Dissolved oxygen from 2016-01-01 to {self.today():%Y-%m-%d} (since 2016).', text(page))

    def test_a_daily_series_opens_on_the_last_12_months(self):
        page = self.page(self.daily_well)
        self.assertEqual((self.selected(page, 'measure'), self.selected(page, 'period')), ('WT', '12m'))
        today = self.today()
        self.assertIn(f'from {today.replace(year=today.year - 1):%Y-%m-%d} to {today:%Y-%m-%d} (last 12 months).',
                      text(page))

    def test_the_url_chooses_the_measure_and_period(self):
        page = self.get(f'/sites/{self.sampled}/?measure=WT&period=5y').content.decode()
        self.assertEqual((self.selected(page, 'measure'), self.selected(page, 'period')), ('WT', '5y'))
        self.assertIn('Showing Water temperature (test) from', text(page))

    def test_unknown_choices_fall_back_to_the_defaults(self):
        page = self.get(f'/sites/{self.sampled}/?measure=nope&period=forever').content.decode()
        self.assertEqual((self.selected(page, 'measure'), self.selected(page, 'period')), ('DO', 'all'))

    def test_the_controls_are_a_get_form_listing_every_measure(self):
        page = self.page(self.sampled)
        form = page[page.find('<form class="site-controls"'):page.find('</form>')]
        self.assertIn('method="get"', form)
        self.assertIn('<option value="DO" selected>Dissolved oxygen (mg/L)</option>', form)
        self.assertIn('<option value="WT">Water temperature (test) (mg/L)</option>', form)
        for code, label in (('12m', 'Last 12 months'), ('5y', 'Last 5 years'), ('all', 'Since 2016')):
            self.assertIn(f'value="{code}"', form)
            self.assertIn(label, form)

    def test_no_controls_without_readings_the_visitor_may_see(self):
        """No readings at all, or only a provisional one Public cannot see: nothing to choose from."""
        for site in (self.empty_well, self.unchecked_well):
            with self.subTest(site=site):
                self.assertNotIn('Readings over time', self.page(site))

    # --- the readings table (step 3e) ---

    def readings(self, page):
        """The readings panel as a reader sees it, from 'Readings over time' to its source caption."""
        shown = text(page)
        return shown.split('Readings over time', 1)[1].split('Showing validated readings only.')[0]

    def test_two_readings_get_a_sentence_and_the_table_newest_first(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT (now() AT TIME ZONE 'America/New_York')::date - 700 + time '12:00', "
                    "(now() AT TIME ZONE 'America/New_York')::date - 500 + time '12:00'")  # as readings() places them
        older, newer = cur.fetchone()
        shown = self.readings(self.page(self.sampled))
        self.assertIn(f'Only two dissolved oxygen readings in this period ( {older:%Y-%m-%d} and {newer:%Y-%m-%d} ), '
                      'so there’s no chart; they’re listed below.', shown)
        self.assertIn('Date and time Value Status Compared with the standard Notes '
                      f'{newer:%Y-%m-%d %H:%M} < 8 mg/L Validated Can’t compare '
                      f'{older:%Y-%m-%d %H:%M} 5 mg/L Validated Exceeds standard', shown)

    def test_a_daily_series_has_dates_no_sentence_and_one_page(self):
        shown = self.readings(self.page(self.daily_well))
        self.assertIn('Date Value Status Compared with the standard Notes', shown)
        self.assertEqual(shown.count('Validated No standard'), 40)
        self.assertNotIn('Only', shown)
        self.assertNotIn('ae-pager', self.page(self.daily_well))

    def test_an_empty_period_says_so_and_offers_the_way_out(self):
        page = self.get(f'/sites/{self.sampled}/?period=12m').content.decode()
        self.assertIn('No dissolved oxygen readings from', self.readings(page))
        self.assertIn('Samples at this site are taken a few times a year at most, and none fall in this period.',
                      self.readings(page))
        self.assertIn('href="?period=all">Show 2016–', page)
        self.assertIn('href="?">Back to the default view</a>', page)
        self.assertNotIn('<table class="ae-table">', page)

    def test_long_tables_are_paged_newest_first(self):
        from unittest import mock
        with mock.patch('web.sites.PAGE_SIZE', 15):
            first = self.get(f'/sites/{self.daily_well}/').content.decode()
            last = self.get(f'/sites/{self.daily_well}/?page=3').content.decode()
        self.assertIn('Showing 1–15 of 40 readings', text(first))
        self.assertIn('Showing 31–40 of 40 readings', text(last))
        self.assertEqual(self.readings(first).count('Validated No standard'), 15)
        self.assertEqual(self.readings(last).count('Validated No standard'), 10)
        self.assertIn('<a class="ae-page" href="?page=2">2</a>', first)
        self.assertIn('aria-current="page">3</a>', last)
        today = self.today()   # the daily well's readings are 1 to 40 days old: page 1 starts with yesterday
        self.assertTrue(self.readings(first).split('Notes ', 1)[1].startswith(f'{today - timedelta(days=1):%Y-%m-%d}'))

    def test_public_tables_never_hold_provisional_or_rejected_readings(self):
        for path in (f'/sites/{self.alfred_site}/', f'/sites/{self.alfred_site}/?provisional=1'):
            with self.subTest(path=path):
                shown = self.readings(self.get(path).content.decode())
                self.assertEqual(shown.count('5 mg/L'), 1)
                self.assertNotIn('Provisional', shown)

    def test_the_source_caption_says_validated_only(self):
        self.assertIn(f'Source: Test source, retrieved {self.retrieved:%Y-%m-%d}. Showing validated readings only.',
                      text(self.page()))

    # --- the stream gage variant (P-05, step 4) ---

    def days_ago(self, n):
        """The local (New York) date n days before today, the day readings() puts a reading on."""
        cur = connections[DB].cursor()
        cur.execute("SELECT (now() AT TIME ZONE 'America/New_York')::date - %s", [n])
        return cur.fetchone()[0]

    def test_a_gage_shows_its_latest_daily_flow_against_its_typical_range(self):
        yesterday = self.days_ago(1)
        shown = text(self.page(self.flow_gage))
        self.assertIn(f'Latest daily flow, {yesterday:%Y-%m-%d} 40 ft³/s Higher than usual for {part_of_month(yesterday)}',
                      shown)
        self.assertRegex(shown, r'Typical range then: 33\.7–39\.3 ft³/s \(p10–p90, \d{4}–\d{4}\) Flow classes:')

    def test_a_gage_table_compares_each_day_with_the_typical_range(self):
        page = self.page(self.flow_gage)
        shown = self.readings(page)
        self.assertIn('Compared with the typical range', shown)
        for n, value, words in ((1, 40, 'Higher than usual'), (20, 21, 'Within typical range'),
                                (40, 1, 'Lower than usual')):
            with self.subTest(days_ago=n):
                self.assertIn(f'{self.days_ago(n):%Y-%m-%d} {value} ft³/s Validated {words}', shown)
        self.assertIn('No regulatory standard applies to stream flow', shown)
        self.assertIn('href="/methods/#typical-ranges">How typical ranges work</a>', page)

    def test_other_daily_series_have_no_typical_range(self):
        """Only streamflow has a band (flow_baseline): a daily groundwater series is shown against its standard."""
        page = self.page(self.daily_well)
        self.assertNotIn('Latest daily flow', page)
        self.assertNotIn('No regulatory standard applies to stream flow', page)
        self.assertIn('Compared with the standard', self.readings(page))

    # --- the chart (step 5b) ---

    def chart(self, page):
        """The chart payload from the page's json_script block, or None."""
        import json
        found = re.search(r'<script id="site-chart-data" type="application/json">(.*?)</script>', page, re.S)
        return json.loads(found.group(1)) if found else None

    def test_the_chart_payload_matches_the_readings(self):
        """Oldest first: [x, value, sign, beyond the standard, provisional]; x is the local day (plus time of day)."""
        data = self.chart(self.page(self.charted))
        self.assertFalse(data['daily'])
        self.assertEqual(data['unit'], 'mg/L')
        self.assertEqual([p[1:] for p in data['points']], [[5.0, '', 1, 0], [8.0, '<', 0, 0], [7.0, '', 0, 0]])
        for point, n in zip(data['points'], (300, 200, 100)):
            self.assertEqual(int(point[0]), day_number(self.days_ago(n)))     # the day; the fraction is the time
        self.assertEqual(data['min'], day_number(date(2016, 1, 1)))
        self.assertEqual(data['max'], day_number(self.today()) + 1)
        self.assertEqual(data['standards'], [{'label': 'Standard: at least 6 mg/L (Test citation 703.3)', 'limit': 6.0,
                                              'from': data['min'], 'to': data['max']}])
        self.assertEqual(data['band'], [])

    def test_the_figure_waits_for_the_script_and_names_what_it_shows(self):
        page = self.page(self.charted)
        figure = page[page.find('<figure'):page.find('</figure>')]
        self.assertIn('id="site-chart" hidden', figure)     # shown by site-chart.js only once drawn
        self.assertEqual(re.findall(r'</svg>([^<]+)</li>', figure),
                         ['Dissolved oxygen, each sample', 'Beyond the standard',
                          'Below detection limit (shown at the limit)', 'Standard: at least 6 mg/L (Test citation 703.3)'])
        first, last = self.days_ago(300).year, self.days_ago(100).year
        years = f'{first}–{last}' if first != last else f'{first}'
        self.assertIn(f'<canvas role="img" aria-label="Dissolved oxygen, 3 readings {years}, 1 beyond the standard. '
                      'The table lists every reading.">', figure)
        self.assertIn('<button type="button" aria-pressed="true" data-view="chart">', figure)
        self.assertIn('vendor/chartjs/chart.umd.min.js', page)
        self.assertIn('js/site-chart.js', page)
        self.assertIn('<div id="site-table">', page)

    def test_no_chart_below_three_readings_or_without_any(self):
        for path in (f'/sites/{self.sampled}/', f'/sites/{self.alfred_site}/', f'/sites/{self.sampled}/?period=12m'):
            with self.subTest(path=path):
                page = self.get(path).content.decode()
                self.assertIsNone(self.chart(page))
                self.assertNotIn('<figure', page)
                self.assertNotIn('chart.umd.min.js', page)     # no library for a page without a chart

    def test_a_daily_series_is_a_line_and_a_gage_has_its_band(self):
        well = self.page(self.daily_well)
        self.assertTrue(self.chart(well)['daily'])
        self.assertIn('Water temperature (test), daily', well)
        gage = self.chart(self.page(self.flow_gage))
        self.assertEqual(len(gage['band']), 40)
        self.assertEqual([b[0] for b in gage['band']], [p[0] for p in gage['points']])    # one band day per reading
        self.assertTrue(all(b[1] <= b[2] for b in gage['band']))
        self.assertIn('Typical range for the time of year (p10–p90)', self.page(self.flow_gage))

    def test_standard_lines_start_when_the_standard_does(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, "
                    "averaging_period, citation, effective_from) "
                    "VALUES (%s, NULL, 'max', 20, 'value', 'single_sample', 'Newer', %s)",
                    [self.temp, self.days_ago(700)])
        data = self.chart(self.get(f'/sites/{self.sampled}/?measure=WT').content.decode())
        self.assertEqual(data['standards'], [{'label': 'Standard: at most 20 mg/L (Newer)', 'limit': 20.0,
                                              'from': day_number(self.days_ago(700)), 'to': data['max']}])

    # --- "Include provisional data" (step 6; D46, D52) ---

    def toggle(self, page):
        """The provisional switch's <input>, or None when the page has no switch."""
        found = re.search(r'<input type="checkbox" role="switch" name="provisional" value="1"( checked)?>', page)
        return None if not found else ('on' if found.group(1) else 'off')

    def test_public_never_gets_the_switch_or_provisional_readings(self):
        for path in (f'/sites/{self.charted}/', f'/sites/{self.charted}/?provisional=1'):
            with self.subTest(path=path):
                page = self.get(path).content.decode()
                self.assertIsNone(self.toggle(page))
                self.assertEqual(len(self.chart(page)['points']), 3)
                self.assertNotIn('Provisional', self.readings(page))
                self.assertIn('Showing validated readings only.', text(page))

    def test_the_switch_never_gets_past_rls(self):
        """If the view wrongly let Public switch provisional on, the database still hides provisional rows from
        Public (D14): the switch only widens analysis.usable_observation, never core_observation's policy."""
        with mock.patch('web.views._may_include_provisional', return_value=True):
            page = self.get(f'/sites/{self.charted}/?provisional=1').content.decode()
        self.assertEqual(self.toggle(page), 'on')                                # the view's check is broken...
        self.assertEqual([p[1] for p in self.chart(page)['points']], [5.0, 8.0, 7.0])   # ...and RLS still holds
        rows = self.readings(page).split('newest first', 1)[1].split('Source:', 1)[0]
        self.assertNotIn('Provisional', rows)
        self.assertNotIn('9 mg/L', rows)
        latest = text(page).split('Latest results', 1)[1].split('What does “exceeds” mean here?')[0]
        self.assertIn('Dissolved oxygen 7 mg/L', latest)                         # the validated 7, not the 9

    def test_analysts_and_above_get_the_switch_off_on_every_visit(self):
        for who in ('jordan', 'sam', 'kayden'):
            with self.subTest(who=who):
                page = self.get(f'/sites/{self.charted}/', who).content.decode()
                self.assertEqual(self.toggle(page), 'off')
                self.assertEqual(len(self.chart(page)['points']), 3)       # off means validated only, as Public
                self.assertNotIn('Includes', self.readings(page))

    def test_switched_on_the_page_includes_provisional_readings(self):
        page = self.get(f'/sites/{self.charted}/?provisional=1', 'jordan').content.decode()
        self.assertEqual(self.toggle(page), 'on')
        data = self.chart(page)
        self.assertEqual([p[1:] for p in data['points']][-1], [9.0, '', 0, 1])   # newest; hollow in the chart
        shown = self.readings(page)
        self.assertIn('Includes 1 provisional reading. It hasn’t been checked by a data steward yet; '
                      'it’s shown as hollow points and may change.', shown)
        self.assertIn(f'{self.days_ago(50):%Y-%m-%d}', shown.split('Notes', 1)[1][:40])  # first row, newest first
        self.assertIn('9 mg/L Provisional Meets standard', shown)
        self.assertIn('Provisional (not yet checked)', page)                        # legend entry
        self.assertIn('Showing validated and provisional readings.', text(page))

    def test_the_whole_page_agrees_when_switched_on(self):
        """Latest results use the same setting: switched on, the provisional 9 (50 days ago) is the newest
        dissolved-oxygen reading; off, it is the validated 7 (100 days ago), for Public and the Analyst alike."""
        self.assertIn('Dissolved oxygen 7 mg/L', self.latest(self.charted))
        self.assertIn('Dissolved oxygen 7 mg/L', self.latest(self.charted, 'jordan'))
        page = self.get(f'/sites/{self.charted}/?provisional=1', 'jordan').content.decode()
        on = text(page).split('Latest results', 1)[1].split('What does “exceeds” mean here?')[0]
        self.assertIn('Dissolved oxygen 9 mg/L', on)

    def provisional_badges(self, page, panel_start):
        """How many Provisional badges one panel has, from its raw HTML. The readings table lower on the page uses the
        same badge, so counting across the whole page would prove nothing. Returns (count, panel HTML)."""
        panel = page.split(panel_start, 1)[1].split('</section>', 1)[0]
        return panel.count('class="ae-badge ae-badge--provisional"'), panel

    def test_latest_results_flag_a_provisional_reading(self):
        """D46: provisional data is always flagged. Switched on, the newest reading (the provisional 9) has the badge
        beside its verdict; off, and for Public whatever the URL says, there is none."""
        for who, query, badges in (('jordan', '?provisional=1', 1), ('jordan', '', 0),
                                   (None, '', 0), (None, '?provisional=1', 0)):
            with self.subTest(who=who, query=query):
                page = self.get(f'/sites/{self.charted}/{query}', who).content.decode()
                self.assertEqual(self.provisional_badges(page, 'id="latest-title"')[0], badges)
                if badges:
                    self.assertIn('Dissolved oxygen 9 mg/L Min 6 mg/L Test citation 703.3 Meets standard Provisional',
                                  text(page))

    def test_the_flow_box_flags_a_provisional_flow(self):
        """D46, on a stream gage: switched on, Latest daily flow is yesterday's provisional 40, with the badge; off,
        and for Public whatever the URL says, it is the validated 39 from the day before, without it."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("UPDATE core_observation SET status = 'provisional' WHERE id = (SELECT id FROM core_observation "
                    "WHERE site_id = %s ORDER BY observed_at DESC LIMIT 1)", [self.flow_gage])
        self.assertEqual(cur.rowcount, 1)
        for who, query, value, badges in (('jordan', '?provisional=1', 40, 1), ('jordan', '', 39, 0),
                                          (None, '?provisional=1', 39, 0)):
            with self.subTest(who=who, query=query):
                page = self.get(f'/sites/{self.flow_gage}/{query}', who).content.decode()
                found, panel = self.provisional_badges(page, 'aria-label="Latest daily flow"')
                self.assertIn(f'<b>{value} ', panel)
                self.assertEqual(found, badges)

    def test_the_town_page_never_shows_provisional(self):
        """The town page shares the status table but has no switch, so ?provisional=1 does nothing there."""
        for who in (None, 'jordan'):
            with self.subTest(who=who):
                page = self.get('/towns/9900101000/?provisional=1', who).content.decode()
                self.assertIn('Charted stream', page)  # the status table is there
                self.assertNotIn('ae-badge--provisional', page)

    def test_the_setting_is_never_saved(self):
        self.get(f'/sites/{self.charted}/?provisional=1', 'jordan')
        page = self.get(f'/sites/{self.charted}/', 'jordan').content.decode()
        self.assertEqual(self.toggle(page), 'off')
        self.assertEqual(len(self.chart(page)['points']), 3)

    def test_an_inactive_user_counts_as_public(self):
        page = self.get(f'/sites/{self.charted}/?provisional=1', 'pat').content.decode()   # inactive Admin
        self.assertIsNone(self.toggle(page))
        self.assertEqual(len(self.chart(page)['points']), 3)

    def test_unknown_sites_are_not_found(self):
        self.assertEqual(self.get('/sites/999999999/').status_code, 404)

    # --- pressure sites (P-06, step 7) ---

    def map_features(self, page):
        import json
        found = re.search(r'<script id="map-sites" type="application/json">(.*?)</script>', page, re.S)
        return [f['properties']['id'] for f in json.loads(found.group(1))['features']]

    def test_a_well_page_gives_dec_facts_in_dec_words(self):
        page = self.page(self.near_well)
        self.assertIn('<title>Near well — Allegany Env Data</title>', page)
        shown = text(page)
        for words in ('Pressure · oil and gas well · API 31-003-99999-00-00',
                      'Source: Test source · retrieved',
                      'Oil and gas well details API number 31-003-99999-00-00 Type Oil development '
                      'Status Code CO (not in DEC’s dictionary) Drilling started 1998-06-02 Depth 1,840 ft '
                      'Location 42.2500° N, 107.9400° W',
                      'A well on this list is a potential pressure, not evidence of a problem.'):
            with self.subTest(words=words):
                self.assertIn(words, shown)
        self.assertNotIn('Operator', shown)                                    # not stored (D82)

    def test_a_well_page_lists_the_nearest_monitoring_sites(self):
        """Alfred gage is 0.8 km away and its 5 mg/L is below the C(T) test minimum of 6."""
        page = self.page(self.near_well)
        shown = text(page).split('Nearest monitoring sites, nearest first', 1)[1]
        self.assertIn('Site Distance Latest status Alfred gage Stream gage · Alfred 0.8 km 1 measure exceeds', shown)
        self.assertEqual(shown.count(' km '), 3)
        self.assertIn(f'href="/sites/{self.alfred_site}/"', page)
        self.assertIn('Being near this oil and gas well doesn’t mean a reading was affected by it.', shown)
        features = self.map_features(page)
        self.assertEqual(len(features), 4)                      # the well and its 3 nearest monitoring sites
        self.assertIn(self.near_well, features)

    def test_a_cleanup_site_shows_program_and_class_in_full(self):
        shown = text(self.page(self.far_cleanup))
        self.assertIn('DEC site number 999001 Program State Superfund Program '
                      'Site class 04: Properly closed; requires continued site management', shown)
        self.assertIn('stays on this list as history', shown)

    def test_a_spill_known_only_to_its_town_has_no_point_or_distances(self):
        page = self.page(self.town_spill)
        shown = text(page)
        self.assertIn('Spill number 9900001 Spill date 2016-10-12 Closed Not closed by DEC Materials hydraulic oil '
                      'Amount 1 gallon Location Known only to the town', shown)
        self.assertIn('Not shown: this spill is known only to the Town of Alfred', shown)
        self.assertNotIn(' km ', shown)
        self.assertEqual(self.map_features(page), [])          # D67: never drawn
        self.assertIn('DEC records the town, not the place', shown)

    def test_a_pressure_site_without_its_details_still_has_a_page(self):
        shown = text(self.page(self.bare_well))
        self.assertIn('Details Not on record', shown)
        self.assertIn('Location 42.3000° N, 107.9200° W', shown)

    def test_pressure_pages_never_show_monitoring_panels(self):
        page = self.page(self.near_well)
        for panel in ('Latest results', 'Readings over time', 'chart.umd.min.js'):
            self.assertNotIn(panel, page)


class SiteQueryTests(SitePageTests):
    """Step 3d: web.sites.site_readings and site_standards, run as envdb_web like a page request. Subclassing reuses
    SitePageTests' fixtures (and re-runs its page tests, which is cheap)."""

    def as_visitor(self, who=None, provisional=False):
        cur = self.act_as(who)
        cur.execute("SELECT set_config('app.include_provisional', %s, true)", ['on' if provisional else ''])

    def measure(self, site, code='DO'):
        from core.models import Site
        from web.sites import site_measures
        return next(m for m in site_measures(Site.objects.using(DB).get(pk=site)) if m['code'] == code)

    def read(self, site, code='DO', start=date(2016, 1, 1), end=None, who=None, provisional=False):
        from core.models import Site
        from web.sites import site_readings
        self.as_visitor(who, provisional)
        end = end or self.today()
        return site_readings(Site.objects.using(DB).get(pk=site), self.measure(site, code), start, end)

    def test_public_gets_validated_readings_only_even_with_the_setting_forced(self):
        for provisional in (False, True):
            with self.subTest(provisional=provisional):
                rows = self.read(self.alfred_site, provisional=provisional)
                self.assertEqual([(r['status'], r['value']) for r in rows], [('validated', 5)])

    def test_analysts_see_provisional_only_with_the_toggle_and_nobody_sees_rejected(self):
        self.assertEqual([r['status'] for r in self.read(self.alfred_site, who='jordan')], ['validated'])
        for who in ('jordan', 'sam', 'kayden'):
            with self.subTest(who=who):
                rows = self.read(self.alfred_site, who=who, provisional=True)
                self.assertEqual(sorted(r['status'] for r in rows), ['provisional', 'validated'])

    def test_a_plain_reading_below_the_minimum_exceeds(self):
        row = self.read(self.alfred_site)[0]
        self.assertEqual((row['verdict'], row['censored'], row['flags']), ('exceeds', None, []))

    def test_a_bound_the_limit_cannot_settle_is_not_determinable(self):
        """'< 8' against a minimum of 6: the true value may be above or below 6 (D76). Oldest first."""
        rows = self.read(self.sampled)
        self.assertEqual([(r['value'], r['censored'], r['flags'], r['verdict']) for r in rows],
                         [(5, None, [], 'exceeds'), (8, '<', ['<'], 'not_determinable')])

    def test_the_daily_mean_standard_judges_each_reading_of_its_day(self):
        """Only a daily-mean minimum applies at the trout stream: the 8 exceeds through its day's mean."""
        self.assertEqual([r['verdict'] for r in self.read(self.trout)], ['exceeds'])

    def test_no_standard_gives_no_verdict(self):
        self.assertEqual({r['verdict'] for r in self.read(self.sampled, 'WT')}, {None})
        self.assertEqual({r['verdict'] for r in self.read(self.almond_site)}, {None})   # no water class

    def test_the_period_bounds_are_inclusive_local_dates(self):
        rows = self.read(self.sampled, 'WT')
        days = [r['local_date'] for r in rows]
        self.assertEqual(len(days), 3)
        self.assertEqual(len(self.read(self.sampled, 'WT', start=days[1], end=days[1])), 1)
        self.assertEqual(len(self.read(self.sampled, 'WT', start=days[0] + timedelta(days=1), end=days[2])), 2)
        self.assertEqual(self.read(self.sampled, 'WT', start=years_before(self.today(), 1)), [])

    def standards(self, site, code='DO', start=date(2016, 1, 1), end=None):
        from core.models import Site
        from web.sites import site_standards
        self.as_visitor()
        return [(s['comparator'], s['limit_value'], s['compare_statistic'], s['citation'])
                for s in site_standards(Site.objects.using(DB).get(pk=site), self.measure(site, code), start,
                                        end or self.today())]

    def test_standards_for_the_site_class(self):
        self.assertEqual(self.standards(self.alfred_site), [('min', 6, 'value', 'Test citation 703.3')])
        self.assertEqual(self.standards(self.trout), [('min', 9, 'daily_mean', 'Test daily 703.3')])
        self.assertEqual(self.standards(self.almond_site), [])          # no class, no all-classes rows seeded

    def test_a_class_standard_replaces_the_all_classes_one_D49(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        for comparator, limit in (('min', 1), ('max', 20)):
            cur.execute("INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, "
                        "compare_statistic, averaging_period, citation, effective_from) "
                        "VALUES (%s, NULL, %s, %s, 'value', 'single_sample', 'All classes', '2008-06-12')",
                        [self.param, comparator, limit])
        self.assertEqual(self.standards(self.alfred_site),          # C(T) has its own min: the all-classes min is out
                         [('min', 6, 'value', 'Test citation 703.3'), ('max', 20, 'value', 'All classes')])
        self.assertEqual(self.standards(self.almond_site),          # no class: both all-classes rows
                         [('min', 1, 'value', 'All classes'), ('max', 20, 'value', 'All classes')])

    def test_only_standards_in_force_during_the_period(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, "
                    "averaging_period, citation, effective_from, effective_to) "
                    "VALUES (%s, NULL, 'max', 20, 'value', 'single_sample', 'Old', '2000-01-01', '2010-12-31')",
                    [self.temp])
        self.assertEqual(self.standards(self.sampled, 'WT'), [])
        self.assertEqual(self.standards(self.sampled, 'WT', start=date(2010, 12, 31)), [('max', 20, 'value', 'Old')])
