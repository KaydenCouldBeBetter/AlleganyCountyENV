"""G-11 Methods and disclaimer (templates/pages/methods.html)."""
import re

from .base import PageTestCase

# Anchors other pages link to (town page, site pages, analysis pages); renaming one breaks those links.
LINKED_FROM_OTHER_PAGES = ('pressures', 'standards', 'typical-ranges', 'data-status')


class MethodsPageTests(PageTestCase):
    def setUp(self):
        super().setUp()
        self.html = self.get('/methods/').content.decode()

    def test_on_this_page_links_match_the_sections_in_order(self):
        toc = re.search(r'<nav class="site-toc"[^>]*>(.*?)</nav>', self.html, re.S).group(1)
        self.assertEqual(re.findall(r'href="#([^"]+)"', toc), re.findall(r'<section id="([^"]+)"', self.html))

    def test_anchors_used_by_other_pages_exist(self):
        for anchor in LINKED_FROM_OTHER_PAGES:
            with self.subTest(anchor=anchor):
                self.assertIn(f'<section id="{anchor}">', self.html)

    def test_disclaimer_wording_is_exact(self):
        self.assertIn('<p>Indicative only: shows proximity and screening comparisons, not cause.</p>', self.html)

    def test_every_status_has_icon_and_word(self):
        # StatusBadge: status is never shown by color alone.
        for status, word in [('validated', 'Validated'), ('provisional', 'Provisional'), ('rejected', 'Rejected')]:
            with self.subTest(status=status):
                self.assertRegex(self.html, rf'<span class="ae-badge ae-badge--{status}"><svg class="ae-icon"[^>]*>.*?</svg>{word}</span>')

    def test_explains_which_standards_apply_and_readings_below_detection(self):
        """D74-D77 on the public page: what is compared where, and how a non-detect is shown and judged."""
        for text in ('Only where the water is a drinking-water source: Classes A and AA, and groundwater (Class GA)',
                     'Water temperature, conductance, alkalinity, phosphorus</td><td>No standard',
                     'We show that amount with a less-than sign, such as &lt; 1 µg/L. Such a reading never counts as '
                     'exceeding a maximum.',
                     'Can’t compare',
                     'A site without a known class is not compared.'):
            with self.subTest(text=text[:40]):
                self.assertIn(text, self.html)

    def test_distances_explain_the_site_pages_and_spills_known_only_to_their_town(self):
        """Pressures within 2 km (P-04), the 3 nearest monitoring sites (P-06), and D67 in words."""
        section = re.search(r'<section id="distances">(.*?)</section>', self.html, re.S).group(1)
        for text in ('counts the pressures within 2 km of it', 'lists the 3 monitoring sites nearest to it',
                     'are not drawn on maps and have no distances'):
            with self.subTest(text=text):
                self.assertIn(text, section)

    def test_air_quality_is_not_shown_and_says_why(self):
        """D78 (A-1): no monitor in the county; the nearest is named with its distance, and the reader is pointed on."""
        row = re.search(r'<tr><td>Air quality</td>(.*?)</tr>', self.html, re.S).group(1)
        self.assertIn('There is no air-quality monitor in Allegany County', row)
        self.assertIn('Pinnacle State Park in Steuben County, is 44 km beyond the county line', row)
        self.assertIn('href="https://www.airnow.gov/"', row)
        self.assertNotIn('planned', self.html.lower().split('<section id="standards">')[1].split('</section>')[0])
