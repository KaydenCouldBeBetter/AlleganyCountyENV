"""Display helpers (web/display.py). No database."""
from django.test import SimpleTestCase

from web.display import join_words, site_display_name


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
