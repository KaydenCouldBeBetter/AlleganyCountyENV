"""S-07 Sites list and S-08 add or change a site (core/admin_sites.py, US-16).

The fixtures' county has towns Alfred (-108.0 to -107.9), Almond (-107.9 to -107.8) and Wellsville (-107.8 to -107.7),
all 42.0 to 42.5 north. sam is Alfred's Steward, casey the county's. alfred_site and almond_site come from 'Test source',
so they count as imported; `hand` below is a site entered by hand in Alfred.
"""
import json
import re
from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connections
from django.test import RequestFactory, override_settings

from core.admin_sites import SiteAdmin, SiteForm
from core.models import DataSource, Site

from .base import DB
from .staff_page import StaffPageCase

LIST = '/staff/core/site/'
ADD = '/staff/core/site/add/'
ALFRED, ALMOND, WELLSVILLE = (-107.95, 42.25), (-107.85, 42.25), (-107.75, 42.25)
BETWEEN = (-107.9, 42.25)   # on the line between Alfred and Almond
OUTSIDE = (-106.0, 42.25)


@override_settings(HOME_COUNTY_FIPS='99001')
class SiteCase(StaffPageCase):
    url = LIST

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def one(self, sql, params=()):
        return self.sql(sql, params)[0][0]

    def make_site(self, name, source_id, where, source=None, kind='stream_gage'):
        return self.one(
            'INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) '
            'VALUES (%s, %s, coalesce(%s, (SELECT id FROM core_datasource WHERE name = %s)), %s, \'\', '
            'ST_SetSRID(ST_MakePoint(%s, %s), 4326)) RETURNING id',
            [name, kind, source, DataSource.MANUAL, source_id, *where])

    def water_class(self, code):
        return self.one('SELECT id FROM core_waterclass WHERE code = %s', [code])

    def row(self, pk):
        """(name, type, source id, town id, lon, lat, class code, citation) as stored."""
        return self.sql(
            'SELECT s.name, s.site_type_id, s.source_site_id, s.locality_id, round(ST_X(s.location)::numeric, 6)::float8, '
            'round(ST_Y(s.location)::numeric, 6)::float8, c.code, s.water_class_citation FROM core_site s '
            'LEFT JOIN core_waterclass c ON c.id = s.water_class_id WHERE s.id = %s', [pk])[0]

    def count(self):
        return self.one('SELECT count(*) FROM core_site')

    def form_values(self, who, path):
        """What the form on `path` would post back unchanged, hidden initial values included."""
        response = self.get(who, path)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        html = html[html.index('id="site_form"'):]
        values = {}
        for tag in re.findall(r'<input\b[^>]*>', html):
            name = re.search(r'\bname="([^"]*)"', tag)
            value = re.search(r'\bvalue="([^"]*)"', tag)
            if name and not re.search(r'type="submit"', tag):
                values[name.group(1)] = value.group(1) if value else ''
        for name, body in re.findall(r'<select name="([^"]+)"[^>]*>(.*?)</select>', html, re.S):
            chosen = re.search(r'<option value="([^"]*)" selected', body)
            values[name] = chosen.group(1) if chosen else ''
        return values

    def new_site(self, where=ALFRED, **over):
        return {'name': 'Hand site', 'site_type': 'stream_gage', 'source_site_id': 'H-new', 'longitude': where[0],
                'latitude': where[1], 'water_class': '', 'water_class_citation': '', **over}

    def errors(self, response):
        html = response.content.decode()
        return ' '.join(re.sub(r'<[^>]+>', ' ', x) for x in re.findall(r'<ul class="errorlist[^"]*"[^>]*>(.*?)</ul>', html, re.S))

    def assertSaved(self, response):
        self.assertEqual(response.status_code, 302, self.errors(response) if response.status_code == 200 else '')
        self.assertEqual(response['Location'], LIST)

    def assertRefused(self, response, *words):
        self.assertEqual(response.status_code, 200)
        said = self.errors(response)
        for text in words:
            self.assertIn(text, said)


class AccessTests(SiteCase):
    def test_only_stewards_and_admins_get_the_screens(self):
        change = f'{LIST}{self.alfred_site}/change/'
        for who in (None, 'jordan', 'pat'):
            for path in (LIST, ADD, change):
                with self.subTest(who=who, path=path):
                    self.assertNotEqual(self.get(who, path).status_code, 200)
            before = self.count()
            self.post(who, ADD, self.new_site())
            self.assertEqual(self.count(), before)
        for who in ('sam', 'casey', 'kayden'):
            for path in (LIST, ADD, change):
                with self.subTest(who=who, path=path):
                    self.assertEqual(self.get(who, path).status_code, 200)

    def test_the_screen_itself_names_who_may_do_what(self):
        """The staff site's own door already stops these roles; the screen does not lean on that."""
        screen = admin.site.get_model_admin(Site)
        for who, allowed in (('jordan', False), ('sam', True), ('kayden', True)):
            with self.subTest(who=who):
                request = RequestFactory().get(LIST)
                self.act_as(who)
                request.user = get_user_model().objects.using(DB).get(pk=self.users[who])
                self.assertEqual((screen.has_view_permission(request), screen.has_add_permission(request),
                                  screen.has_change_permission(request), screen.has_delete_permission(request)),
                                 (allowed, allowed, allowed, False))

    def test_nobody_deletes(self):
        site = self.make_site('Hand', 'H1', ALFRED)
        self.assertNotIn('deletelink', self.get('kayden', f'{LIST}{site}/change/').content.decode())
        self.assertEqual(self.get('kayden', f'{LIST}{site}/delete/').status_code, 403)
        self.assertNotIn('name="action"', self.get('kayden').content.decode())


class ListTests(SiteCase):
    def names(self, who, **params):
        return self.col(self.get(who, **params), 'name')

    def test_a_steward_lists_their_towns_and_an_admin_every_site(self):
        self.assertEqual(self.names('sam'), ['Alfred gage'])
        self.assertEqual(self.names('casey'), ['Alfred gage', 'Almond gage'])
        self.assertIn('Almond gage', self.names('kayden'))

    def test_search_and_filters(self):
        self.make_site('Hand well', 'ZZ-9', ALMOND, kind='groundwater_well')
        self.sql("UPDATE core_site SET water_class_id = %s, water_class_citation = 'x' WHERE id = %s",
                 [self.water_class('C'), self.alfred_site])
        self.assertEqual(self.names('casey', q='ZZ-9'), ['Hand well'])
        self.assertEqual(self.names('casey', town=self.alfred), ['Alfred gage'])
        self.assertEqual(self.names('casey', **{'class': 'yes'}), ['Alfred gage'])
        self.assertEqual(self.names('casey', **{'class': 'no'}), ['Almond gage', 'Hand well'])
        self.assertEqual(self.names('casey', site_type__code__exact='groundwater_well'), ['Hand well'])

    def test_the_town_filter_offers_a_stewards_own_towns(self):
        sidebar = self.get('sam').content.decode()
        sidebar = sidebar[sidebar.index('id="changelist-filter"'):]
        self.assertIn(f'town={self.alfred}', sidebar)
        self.assertNotIn(f'town={self.almond}', sidebar)

    def test_columns_count_readings_and_escape_imported_text(self):
        self.sql("UPDATE core_site SET name = '<b>x</b>' WHERE id = %s", [self.alfred_site])
        response = self.get('sam')
        self.assertEqual(self.col(response, 'readings'), ['3'])
        self.assertEqual(self.col(response, 'town_text'), ['Alfred'])
        self.assertNotIn('<b>x</b>', self.rows(response))


class AddTests(SiteCase):
    def test_a_steward_adds_in_their_town_with_the_manual_source(self):
        c = self.water_class('C')
        self.assertSaved(self.post('sam', ADD, self.new_site(water_class=c, water_class_citation='6 NYCRR 821.6')))
        site = Site.objects.using(DB).get(source_site_id='H-new')
        self.assertEqual(site.data_source.name, DataSource.MANUAL)
        self.assertEqual(self.row(site.pk), ('Hand site', 'stream_gage', 'H-new', self.alfred, *ALFRED, 'C',
                                             '6 NYCRR 821.6'))

    def test_a_posted_source_or_town_is_ignored(self):
        self.assertSaved(self.post('sam', ADD, self.new_site(data_source=self.source, locality=self.almond)))
        site = Site.objects.using(DB).get(source_site_id='H-new')
        self.assertEqual((site.data_source.name, site.locality_id), (DataSource.MANUAL, self.alfred))

    def test_another_town_is_refused_in_plain_words(self):
        before = self.count()
        for where in (ALMOND, WELLSVILLE):
            response = self.post('sam', ADD, self.new_site(where))
            self.assertRefused(response, 'which isn’t one of your assigned towns (Alfred)', 'The site wasn’t saved.',
                               'Choose a location inside your towns.')
        self.assertIn('This location is in the Town of Wellsville', self.errors(response))
        self.assertEqual(self.count(), before)

    def test_outside_every_town_is_refused_for_everyone(self):
        before = self.count()
        for who in ('sam', 'casey', 'kayden'):
            with self.subTest(who=who):
                self.assertRefused(self.post(who, ADD, self.new_site(OUTSIDE)), 'outside every town')
        self.assertEqual(self.count(), before)

    def test_the_database_still_refuses_if_the_form_check_is_gone(self):
        before = self.count()
        with mock.patch.object(SiteForm, 'location_changed', return_value=False), \
                mock.patch.object(SiteAdmin, 'save_model', autospec=True, side_effect=self._save_at(ALMOND)):
            self.assertRefused(self.post('sam', ADD, self.new_site()), 'don’t allow this change')
        self.assertEqual(self.count(), before)

    @staticmethod
    def _save_at(where):
        from django.contrib.gis.geos import Point

        def save(admin, request, obj, form, change):
            obj.data_source = DataSource.objects.get(name=DataSource.MANUAL)
            obj.location = Point(*where, srid=4326)
            obj.save()
        return save

    def test_between_towns_and_a_county_steward(self):
        # A point on the line belongs to the town with the lower id, as in the trigger: Alfred, which sam has.
        self.assertSaved(self.post('sam', ADD, self.new_site(BETWEEN)))
        self.assertEqual(Site.objects.using(DB).get(source_site_id='H-new').locality_id, self.alfred)
        self.assertSaved(self.post('casey', ADD, self.new_site(WELLSVILLE, source_site_id='H-w')))
        self.assertEqual(Site.objects.using(DB).get(source_site_id='H-w').locality_id, self.wellsville)

    def test_a_steward_without_towns_adds_nothing(self):
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.sam])
        before = self.count()
        self.assertRefused(self.post('sam', ADD, self.new_site()), 'assigned towns (none)')
        self.assertEqual(self.count(), before)

    def test_bad_input(self):
        before = self.count()
        self.make_site('Hand', 'TAKEN', ALFRED)
        cases = {
            'no citation': (dict(water_class=self.water_class('C')), 'Give the section that sets this class.'),
            'id taken': (dict(source_site_id='TAKEN'), 'already has this ID'),
            'no latitude': (dict(latitude=''), 'This field is required.'),
            'latitude 91': (dict(latitude=91), 'less than or equal to 90'),
            'text': (dict(longitude='west'), 'Enter a number.'),
            'a pressure type': (dict(site_type='spill'), 'Select a valid choice.'),
        }
        for label, (over, message) in cases.items():
            with self.subTest(label):
                self.assertRefused(self.post('kayden', ADD, self.new_site(**over)), message)
        self.assertEqual(self.count(), before + 1)

    def test_the_same_id_from_another_source_is_fine(self):
        self.assertSaved(self.post('kayden', ADD, self.new_site(source_site_id='A1')))  # 'Test source' has A1

    def test_an_id_taken_after_the_check_is_a_form_error(self):
        self.make_site('Hand', 'TAKEN', ALFRED)
        with mock.patch.object(SiteForm, 'clean_source_site_id', lambda form: form.cleaned_data['source_site_id']), \
                mock.patch.object(Site, 'validate_constraints', lambda *a, **k: None):
            self.assertRefused(self.post('sam', ADD, self.new_site(source_site_id='TAKEN')), 'just saved with this ID')

    def test_class_ga_goes_with_groundwater_wells_only(self):
        ga, c = self.water_class('GA'), self.water_class('C')
        well = dict(site_type='groundwater_well', water_class_citation='6 NYCRR 701.15')
        self.assertRefused(self.post('sam', ADD, self.new_site(water_class=c, **well)), 'only be class GA')
        self.assertRefused(self.post('sam', ADD, self.new_site(water_class=ga, water_class_citation='x')),
                           'Class GA is for groundwater')
        self.assertSaved(self.post('sam', ADD, self.new_site(water_class=ga, **well)))


class ChangeTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.hand = self.make_site('Hand', 'H1', ALFRED)
        self.path = f'{LIST}{self.hand}/change/'

    def test_a_site_entered_by_hand_can_be_edited(self):
        data = self.form_values('sam', self.path)
        data.update(name='Renamed', site_type='water_quality_site', source_site_id='H2', latitude='42.3')
        self.assertSaved(self.post('sam', self.path, data))
        self.assertEqual(self.row(self.hand)[:6], ('Renamed', 'water_quality_site', 'H2', self.alfred, ALFRED[0], 42.3))

    def test_only_what_was_changed_is_written(self):
        """The form was opened, then someone else renamed and moved the site; saving a class keeps their work."""
        data = self.form_values('sam', self.path)
        self.sql("UPDATE core_site SET name = 'Theirs', location = ST_SetSRID(ST_MakePoint(-107.96, 42.31), 4326) "
                 'WHERE id = %s', [self.hand])
        data.update(water_class=self.water_class('C'), water_class_citation='6 NYCRR 821.6')
        self.assertSaved(self.post('sam', self.path, data))
        self.assertEqual(self.row(self.hand), ('Theirs', 'stream_gage', 'H1', self.alfred, -107.96, 42.31, 'C',
                                               '6 NYCRR 821.6'))

    def test_saving_a_name_keeps_a_class_set_since_the_form_opened(self):
        data = self.form_values('sam', self.path)
        self.sql("UPDATE core_site SET water_class_id = %s, water_class_citation = 'theirs' WHERE id = %s",
                 [self.water_class('C'), self.hand])
        data.update(name='Renamed')
        self.assertSaved(self.post('sam', self.path, data))
        self.assertEqual(self.row(self.hand)[6:], ('C', 'theirs'))

    def test_a_steward_cannot_move_a_site_out_of_their_towns(self):
        data = self.form_values('sam', self.path)
        data.update(longitude=ALMOND[0])
        self.assertRefused(self.post('sam', self.path, data), 'Town of Almond')
        self.assertEqual(self.row(self.hand)[3], self.alfred)

    def test_a_steward_cannot_take_another_towns_site(self):
        theirs = self.make_site('Theirs', 'H9', ALMOND)
        path = f'{LIST}{theirs}/change/'
        data = self.form_values('kayden', path)
        data.update(longitude=ALFRED[0], name='Mine now')
        response = self.post('sam', path, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.row(theirs)[:4], ('Theirs', 'stream_gage', 'H9', self.almond))
        # And with the list's own filtering out of the way, row-level security still refuses.
        with mock.patch.object(SiteAdmin, 'get_queryset',
                               lambda admin, request: Site.objects.select_related('site_type', 'data_source')):
            self.assertRefused(self.post('sam', path, data), 'don’t allow this change')
        self.assertEqual(self.row(theirs)[:4], ('Theirs', 'stream_gage', 'H9', self.almond))

    def test_an_imported_site_takes_only_its_water_class(self):
        path = f'{LIST}{self.alfred_site}/change/'
        html = self.get('sam', path).content.decode()
        for field in ('name', 'site_type', 'source_site_id', 'latitude', 'longitude'):
            self.assertNotIn(f'name="{field}"', html)
        before = self.row(self.alfred_site)
        data = self.form_values('sam', path)
        data.update(name='Forged', source_site_id='F', latitude=42.4, longitude=ALMOND[0], site_type='water_quality_site',
                    water_class=self.water_class('C'), water_class_citation='6 NYCRR 821.6')
        self.assertSaved(self.post('sam', path, data))
        self.assertEqual(self.row(self.alfred_site), (*before[:6], 'C', '6 NYCRR 821.6'))

    def test_pressure_sites_are_view_only(self):
        well = self.make_site('Old well', 'W1', ALFRED, source=self.source, kind='oil_gas_well')
        path = f'{LIST}{well}/change/'
        response = self.get('kayden', path)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('name="_save"', html)
        self.assertNotIn('Water class', html[html.index('id="site_form"'):])
        self.assertEqual(self.post('kayden', path, {'name': 'Forged'}).status_code, 403)
        self.assertEqual(self.row(well)[0], 'Old well')

    def test_a_town_only_site_is_never_shown_as_a_place(self):
        spill = self.make_site('Spill', 'S1', ALFRED, source=self.source, kind='spill')
        self.sql("UPDATE core_site SET location_precision = 'town' WHERE id = %s", [spill])
        html = self.get('kayden', f'{LIST}{spill}/change/').content.decode()
        self.assertIn('Town only: the source names the town, not the place.', html)
        for text in ('site-pin', '42.250000', '-107.950000'):
            self.assertNotIn(text, html)


class MapTests(SiteCase):
    def blocks(self, html, name):
        found = re.search(rf'<script id="{name}" type="application/json">(.*?)</script>', html, re.S)
        return found and json.loads(found.group(1))

    def test_the_form_has_the_map_and_the_towns(self):
        html = self.get('sam', ADD).content.decode()
        self.assertEqual(sorted(f['properties']['name'] for f in self.blocks(html, 'site-pin-towns')['features']),
                         ['Alfred', 'Almond', 'Wellsville'])
        self.assertIn('/static/js/site-pin.js', html)
        self.assertNotIn('openlayers', html.lower())
        self.assertNotRegex(html, r'<script src="https?://')
        self.assertIsNone(self.blocks(html, 'site-pin-point'))

    def test_a_view_only_point_is_given_to_the_map(self):
        html = self.get('sam', f'{LIST}{self.alfred_site}/change/').content.decode()
        self.assertEqual(self.blocks(html, 'site-pin-point'), [42.25, -107.95])
