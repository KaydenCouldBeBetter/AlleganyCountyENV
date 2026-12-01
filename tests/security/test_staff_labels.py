"""Staff forms: every field has a name, and every aria-describedby points at something on the page (WCAG 1.3.1, 4.1.2;
Phase 6 finding F3). Colours and sizes (F1, F2) can't be tested here: they are measured in a browser."""
from html.parser import HTMLParser

from .test_observation_review import ReviewCase


class Page(HTMLParser):
    """Ids, labelled ids, descriptions and visible form fields inside #content."""

    def __init__(self, html):
        super().__init__()
        self.ids, self.labelled, self.described, self.fields, self.depth = set(), set(), [], [], 0
        self.in_label = 0
        self.feed(html.split('id="content"', 1)[1])

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            self.ids.add(attrs['id'])
        if tag == 'label':
            self.in_label += 1
            self.labelled.add(attrs.get('for'))
        if attrs.get('aria-describedby') is not None:
            self.described += [(tag, ref) for ref in attrs['aria-describedby'].split() or ['']]
        if tag in ('input', 'select', 'textarea') and attrs.get('type') not in ('hidden', 'submit', 'button'):
            if '__prefix__' not in attrs.get('name', ''):  # Django's hidden template row
                self.fields.append((attrs.get('name'), attrs.get('id'), bool(attrs.get('aria-label') or self.in_label)))

    def handle_endtag(self, tag):
        if tag == 'label':
            self.in_label -= 1

    def unnamed(self):
        return [name for name, pk, named in self.fields if not named and pk not in self.labelled]

    def dangling(self):
        # Django's date boxes name a warning that its script adds only for someone in another time zone.
        return [(tag, ref) for tag, ref in self.described
                if ref not in self.ids and not ref.endswith('_timezone_warning_helptext')]


class StaffFormTests(ReviewCase):
    def pages(self):
        obs = self.obs['alfred_P']
        yield 'change a Steward', self.get('kayden', f'/staff/auth/user/{self.sam}/change/')
        yield 'change an Analyst', self.get('kayden', f'/staff/auth/user/{self.jordan}/change/')
        yield 'add a reading', self.get('sam', '/staff/core/observation/add/')
        yield 'add a reading, with errors', self.post('sam', '/staff/core/observation/add/', {})
        yield 'correct a reading', self.get('sam', f'/staff/core/observation/{obs}/change/')
        yield 'reject readings', self.choose('reject_selected', obs)
        yield 'reject readings, with errors', self.reject(obs, reason='', details='')
        yield 'add a site', self.get('sam', '/staff/core/site/add/')
        yield 'add a standard', self.get('kayden', '/staff/core/standard/add/')
        yield 'add a data source', self.get('kayden', '/staff/core/datasource/add/')

    def test_every_field_has_a_name_and_every_description_exists(self):
        for name, response in self.pages():
            with self.subTest(page=name):
                self.assertEqual(response.status_code, 200)
                page = Page(response.content.decode())
                self.assertTrue(page.fields)
                self.assertEqual((page.unnamed(), page.dangling()), ([], []))

    def test_no_theme_button(self):
        """The staff site is light only, so it did nothing, and on a phone it covered the title (F10)."""
        for who in ('kayden', 'sam'):
            self.assertNotContains(self.get(who, '/staff/'), 'theme-toggle')

    def test_a_delete_box_names_its_town(self):
        page = self.get('kayden', f'/staff/auth/user/{self.sam}/change/')
        self.assertContains(page, 'aria-label="Remove Alfred"', count=1)
        self.sql("UPDATE core_locality SET name = '\"><b>x' WHERE id = %s", [self.alfred])
        html = self.get('kayden', f'/staff/auth/user/{self.sam}/change/').content.decode()
        self.assertNotIn('"><b>x', html)
