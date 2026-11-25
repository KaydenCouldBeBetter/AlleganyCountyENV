"""Display helpers (web/display.py). No database."""
from django.test import SimpleTestCase

from web.display import censored_value, join_words, site_display_name, status_display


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
