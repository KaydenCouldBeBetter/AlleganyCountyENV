"""Display helpers (web/display.py). No database."""
from django.test import SimpleTestCase

from web.display import censored_value, in_sentence, join_words, reading_display, site_display_name, status_display


class JoinWordsTests(SimpleTestCase):
    def test_lists_read_as_prose(self):
        self.assertEqual(join_words([]), '')
        self.assertEqual(join_words(['stream gages']), 'stream gages')
        self.assertEqual(join_words(['stream gages', 'groundwater wells']), 'stream gages and groundwater wells')
        self.assertEqual(join_words(['a', 'b', 'c']), 'a, b and c')


class SiteDisplayNameTests(SimpleTestCase):
    def test_all_caps_usgs_names_are_tidied(self):
        cases = {
            'GENESEE RIVER AT WELLSVILLE NY': 'Genesee River at Wellsville NY',
            'ROOT CREEK AT DAVIS STREET AT BOLIVAR NY': 'Root Creek at Davis Street at Bolivar NY',
            'DYKE CREEK NEAR ANDOVER NY': 'Dyke Creek near Andover NY',
            'THE GULF BELOW RT 19 AT BELFAST NY': 'The Gulf below Rt 19 at Belfast NY',  # first word stays capitalised
        }
        for raw, shown in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(site_display_name(raw), shown)

    def test_codes_hyphens_and_punctuation(self):
        self.assertEqual(site_display_name('WELL AG-261, AT ALFRED NY'), 'Well AG-261, at Alfred NY')  # digits: kept
        self.assertEqual(site_display_name('SPRING (BELMONT) AT USGS SITE'), 'Spring (Belmont) at USGS Site')
        self.assertEqual(site_display_name('SCHOOLHOUSE-HILL BROOK'), 'Schoolhouse-Hill Brook')

    def test_names_with_any_lowercase_are_left_alone(self):
        for name in ('Local number, Ag-261, at Alfred NY', 'Alfred gage', 'pH test site'):
            with self.subTest(name=name):
                self.assertEqual(site_display_name(name), name)


class CensoredDisplayTests(SimpleTestCase):
    """D76: bounds are shown with their sign; an undecided comparison says why, without alarm."""

    def row(self, **kw):
        return {'unit': 'µg/L', 'condition': 'not_determinable', 'lower_limit': None, 'upper_limit': 50,
                'citation': '6 NYCRR 703.5 Table 1', 'value': 100, 'censored': '<', **kw}

    def test_values_carry_their_sign(self):
        self.assertEqual(censored_value(1, '<'), '<\u00a01')
        self.assertEqual(censored_value(7560, '>'), '>\u00a07,560')
        self.assertEqual(censored_value(1, None), '1')
        self.assertEqual(censored_value(1, '<>'), '1')   # contradictory flags: no sign rather than a wrong one

    def test_not_determinable_names_the_limit_and_the_reason(self):
        shown = status_display(self.row())
        self.assertEqual((shown['value'], shown['compared'], shown['badge'], shown['badge_text']),
                         ('<\u00a0100', 'Max 50 µg/L', 'nostd', 'Can’t compare'))
        self.assertEqual(shown['compared_caption'], 'Not detected; the detection limit is above the standard')
        self.assertEqual(status_display(self.row(censored='>', value=10))['compared_caption'],
                         'Above the reported value, which is below the standard')

    def test_a_decided_bound_keeps_the_citation(self):
        shown = status_display(self.row(condition='meets', value=10))
        self.assertEqual((shown['value'], shown['badge_text'], shown['compared_caption']),
                         ('<\u00a010', 'Meets standard', '6 NYCRR 703.5 Table 1'))


class UnclassifiedDisplayTests(SimpleTestCase):
    """Kayden, Nov 25: at a site with no water class (D73), a measure that has standards elsewhere is 'Not compared',
    not 'No standard'. A measure with no standard in any class, or a classified site, keeps 'No standard'."""

    def row(self, **kw):
        return {'unit': '\u00b5g/L', 'condition': 'no_standard', 'lower_limit': None, 'upper_limit': None,
                'citation': None, 'value': 0.9, 'censored': None, **kw}

    def words(self, **kw):
        shown = status_display(self.row(**kw))
        return shown['compared'], shown['compared_caption'], shown['badge'], shown['badge_text']

    def test_unclassified_site_with_a_measure_that_has_standards(self):
        self.assertEqual(self.words(unclassified=True, has_standard=True),
                         ('Not compared', 'This site has no water class yet', 'nostd', 'Not compared'))

    def test_measures_without_any_standard_keep_no_standard(self):
        for kw in ({'unclassified': True, 'has_standard': False}, {'unclassified': False, 'has_standard': True},
                   {'unclassified': False, 'has_standard': False}, {}):
            with self.subTest(**kw):
                self.assertEqual(self.words(**kw), ('No standard', 'Shown as measured', 'nostd', 'No standard'))


class ReadingDisplayTests(SimpleTestCase):
    """Step 3e: one row of the site page's readings table (web.display.reading_display, in_sentence)."""

    def row(self, **kw):
        from datetime import date, datetime
        return {'local_time': datetime(2024, 7, 11, 10, 0), 'local_date': date(2024, 7, 11), 'value': 5.14,
                'status': 'validated', 'censored': None, 'flags': [], 'verdict': 'exceeds', **kw}

    def show(self, measure=None, daily=False, meanings=None, **kw):
        return reading_display(self.row(**kw), measure or {'unit': 'mg/L'}, daily, meanings or {})

    def test_measure_names_inside_a_sentence(self):
        self.assertEqual(in_sentence('Dissolved oxygen'), 'dissolved oxygen')
        self.assertEqual(in_sentence('Streamflow (discharge)'), 'streamflow (discharge)')
        self.assertEqual(in_sentence('pH'), 'pH')
        self.assertEqual(in_sentence('A'), 'A')

    def test_sampled_readings_show_the_time_daily_ones_the_date(self):
        self.assertEqual(self.show()['when'], '2024-07-11 10:00')
        self.assertEqual(self.show(daily=True)['when'], '2024-07-11')

    def test_verdicts_and_status_in_words(self):
        cases = {'exceeds': 'Exceeds standard', 'meets': 'Meets standard', 'not_determinable': 'Can’t compare'}
        for verdict, words in cases.items():
            with self.subTest(verdict=verdict):
                self.assertEqual(self.show(verdict=verdict)['badge_text'], words)
        self.assertEqual((self.show()['status'], self.show()['status_text']), ('validated', 'Validated'))
        self.assertEqual(self.show(status='provisional')['status_text'], 'Provisional')

    def test_no_verdict_is_no_standard_or_not_compared_D83(self):
        self.assertEqual(self.show(verdict=None)['badge_text'], 'No standard')
        unclassified = {'unit': 'µg/L', 'unclassified': True, 'has_standard': True}
        self.assertEqual(self.show(unclassified, verdict=None)['badge_text'], 'Not compared')
        self.assertEqual(self.show({**unclassified, 'has_standard': False}, verdict=None)['badge_text'], 'No standard')

    def test_bounds_keep_their_sign_and_notes_skip_what_the_row_already_says(self):
        shown = self.show(meanings={'e': 'Estimated value', 'Ice': 'Affected by ice'}, value=1, censored='<',
                          flags=['<', 'A', 'Ice', 'P', 'Zz', 'e'])
        self.assertEqual(shown['value'], '< 1')
        self.assertEqual(shown['notes'], ['Affected by ice', 'Zz', 'Estimated value'])   # unknown code as written
