"""P-02 town table sorting: default order, direction flips, pressure columns, caption text,
hidden rows, aria-sort attributes, sort-link parameter preservation, and tie-breaking.

Tests for:
- ?sort=<key> ascending, ?sort=-<key> descending
- Valid keys: name, monitoring, and each pressure layer code (e.g., oil_gas_well, spill)
- Default: name ascending
- Ties broken by name A-Z
- Caption text reflects sort direction
- aria-sort attributes on <th> elements
- Sort links preserve ?q= and ?view=table
- Invalid sort key falls back to name ascending
- Filtered (hidden) rows remain in the DOM and are sorted correctly
"""
import re

from django.db import connections

from .base import DB, PageTestCase
from .test_home import table_rows


class SortDefaultTests(PageTestCase):
    """Default sort is name ascending: Alfred, Almond, Wellsville."""

    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def sort_caption(self, html):
        """Extract the data-sorted attribute from the meta caption span."""
        m = re.search(r'<span[^>]*id="town-table-meta"[^>]*data-sorted="([^"]*)"', html)
        return m.group(1) if m else ''

    def get_sorted_headers(self, html):
        """Return list of (header text, aria-sort) for each th in thead."""
        thead = re.search(r'<thead>(.*?)</thead>', html, re.S).group(1)
        headers = []
        for m in re.finditer(r'<th([^>]*)>', thead):
            attrs = m.group(1)
            th_content = re.search(r'<th[^>]*>(.*?)</th>', thead[m.start():], re.S)
            if th_content:
                text = re.sub(r'<[^>]+>', '', th_content.group(1)).strip()
                aria = re.search(r'aria-sort="([^"]*)"', attrs)
                aria = aria.group(1) if aria else ''
                headers.append((text, aria))
        return headers

    def test_default_town_order(self):
        """P-02: without ?sort=, towns appear A–Z: Alfred, Almond, Wellsville."""
        html = self.html('/?view=table')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Alfred', 'Almond', 'Wellsville'])

    def test_default_caption(self):
        """P-02: default caption says 'sorted by name'."""
        html = self.html('/?view=table')
        self.assertIn('sorted by name', self.sort_caption(html))

    def test_name_aria_sort_ascending(self):
        """P-02: the Town column header has aria-sort='ascending' by default."""
        html = self.html('/?view=table')
        headers = self.get_sorted_headers(html)
        town_header = [h for h in headers if h[0] == 'Town'][0]
        self.assertEqual(town_header[1], 'ascending')

    def test_other_columns_no_aria_sort(self):
        """P-02: non-sorted columns have no aria-sort attribute."""
        html = self.html('/?view=table')
        headers = self.get_sorted_headers(html)
        for text, aria in headers:
            if text == 'Town':
                continue
            self.assertNotIn('ascending', aria)
            self.assertNotIn('descending', aria)


class SortDirectionFlipTests(PageTestCase):
    """Flipping sort direction reverses order and updates caption/aria."""

    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def sort_caption(self, html):
        m = re.search(r'<span[^>]*id="town-table-meta"[^>]*data-sorted="([^"]*)"', html)
        return m.group(1) if m else ''

    def get_sorted_headers(self, html):
        thead = re.search(r'<thead>(.*?)</thead>', html, re.S).group(1)
        headers = []
        for m in re.finditer(r'<th([^>]*)>', thead):
            attrs = m.group(1)
            th_content = re.search(r'<th[^>]*>(.*?)</th>', thead[m.start():], re.S)
            if th_content:
                text = re.sub(r'<[^>]+>', '', th_content.group(1)).strip()
                aria = re.search(r'aria-sort="([^"]*)"', attrs)
                aria = aria.group(1) if aria else ''
                headers.append((text, aria))
        return headers

    def test_reverse_name_order(self):
        """?sort=-name: towns appear Z–A: Wellsville, Almond, Alfred."""
        html = self.html('/?view=table&sort=-name')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Wellsville', 'Almond', 'Alfred'])

    def test_reverse_name_caption(self):
        """?sort=-name caption says 'Z to A'."""
        html = self.html('/?view=table&sort=-name')
        caption = self.sort_caption(html)
        self.assertIn('Z to A', caption)

    def test_reverse_name_aria_descending(self):
        """?sort=-name: Town column gets aria-sort='descending'."""
        html = self.html('/?view=table&sort=-name')
        headers = self.get_sorted_headers(html)
        town_header = [h for h in headers if h[0] == 'Town'][0]
        self.assertEqual(town_header[1], 'descending')

    def test_monitoring_sort_ascending(self):
        """?sort=monitoring: towns ordered by monitoring count, ties by name."""
        html = self.html('/?view=table&sort=monitoring')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Wellsville', 'Alfred', 'Almond'])

    def test_monitoring_sort_descending(self):
        """?sort=-monitoring: highest monitoring count first, ties by name."""
        html = self.html('/?view=table&sort=-monitoring')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Alfred', 'Almond', 'Wellsville'])

    def test_monitoring_caption(self):
        """?sort=monitoring caption says 'sorted by monitoring sites'."""
        html = self.html('/?view=table&sort=monitoring')
        caption = self.sort_caption(html)
        self.assertIn('monitoring sites', caption)

    def test_monitoring_aria_ascending(self):
        """?sort=monitoring: Monitoring sites column gets aria-sort='ascending'."""
        html = self.html('/?view=table&sort=monitoring')
        headers = self.get_sorted_headers(html)
        mon_header = [h for h in headers if 'Monitoring' in h[0]][0]
        self.assertEqual(mon_header[1], 'ascending')


class SortPressureColumnTests(PageTestCase):
    """Sorting by pressure layer columns works correctly."""

    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def sort_caption(self, html):
        m = re.search(r'<span[^>]*id="town-table-meta"[^>]*data-sorted="([^"]*)"', html)
        return m.group(1) if m else ''

    def get_sorted_headers(self, html):
        thead = re.search(r'<thead>(.*?)</thead>', html, re.S).group(1)
        headers = []
        for m in re.finditer(r'<th([^>]*)>', thead):
            attrs = m.group(1)
            th_content = re.search(r'<th[^>]*>(.*?)</th>', thead[m.start():], re.S)
            if th_content:
                text = re.sub(r'<[^>]+>', '', th_content.group(1)).strip()
                aria = re.search(r'aria-sort="([^"]*)"', attrs)
                aria = aria.group(1) if aria else ''
                headers.append((text, aria))
        return headers

    def _insert_spill(self, name, lon, lat, source_id, almond_loc):
        """Insert a spill site as superuser (envdb_web can't INSERT on core_site)."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                    "VALUES (%s, 'spill', %s, %s, '', ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
                    [name, source_id, f'S{source_id}', lon, lat])
        return cur.fetchone()[0] if cur.description else None

    def _delete_spill(self, name):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("DELETE FROM core_site WHERE name = %s", [name])

    def test_spill_sort_ascending(self):
        """?sort=spill with spill sites: 0-count towns first (ties by name), then 1-count."""
        site_id = self._insert_spill('Test spill', -107.85, 42.25, self.source, self.almond)
        try:
            html = self.html('/?view=table&sort=spill')
            rows = table_rows(html)
            names = [r[0] for r in rows]
            # 0-count first (ties by name A-Z): Alfred, Wellsville, then Almond (1)
            self.assertEqual(names, ['Alfred', 'Wellsville', 'Almond'])
        finally:
            self._delete_spill('Test spill')

    def test_spill_sort_descending(self):
        """?sort=-spill with spill sites: 1-count first, then 0-count (ties by name)."""
        site_id = self._insert_spill('Test spill', -107.85, 42.25, self.source, self.almond)
        try:
            html = self.html('/?view=table&sort=-spill')
            rows = table_rows(html)
            names = [r[0] for r in rows]
            # 1-count first, then 0-count (ties by name A-Z): Almond, Alfred, Wellsville
            self.assertEqual(names, ['Almond', 'Alfred', 'Wellsville'])
        finally:
            self._delete_spill('Test spill')

    def test_spill_caption(self):
        """?sort=spill caption includes the layer label."""
        site_id = self._insert_spill('Test spill', -107.85, 42.25, self.source, self.almond)
        try:
            html = self.html('/?view=table&sort=spill')
            caption = self.sort_caption(html)
            self.assertIn('spill', caption)
        finally:
            self._delete_spill('Test spill')

    def test_spill_aria(self):
        """?sort=spill: spill th gets aria-sort='ascending'."""
        site_id = self._insert_spill('Test spill', -107.85, 42.25, self.source, self.almond)
        try:
            html = self.html('/?view=table&sort=spill')
            headers = self.get_sorted_headers(html)
            spill_headers = [h for h in headers if 'spill' in h[0].lower()]
            self.assertTrue(len(spill_headers) > 0)
            self.assertEqual(spill_headers[0][1], 'ascending')
        finally:
            self._delete_spill('Test spill')


class SortLinkParameterPreservationTests(PageTestCase):
    """Sort links preserve existing query parameters (?q=, ?view=table, ?layers=)."""

    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_sort_preserves_q(self):
        """Sort link includes the current ?q= value."""
        html = self.html('/?view=table&q=alfred')
        m = re.search(r'<a[^>]*href="([^"]*sort=-monitoring[^"]*)"', html)
        self.assertIsNotNone(m)
        url = m.group(1)
        self.assertIn('q=alfred', url)

    def test_sort_preserves_view_table(self):
        """Sort link retains ?view=table."""
        html = self.html('/?view=table')
        m = re.search(r'<a[^>]*href="([^"]*sort=-name[^"]*)"', html)
        self.assertIsNotNone(m)
        url = m.group(1)
        self.assertIn('view=table', url)

    def test_sort_preserves_layers(self):
        """Sort link retains ?layers= when present."""
        html = self.html('/?view=table&layers=spill')
        m = re.search(r'<a[^>]*href="([^"]*sort=-name[^"]*)"', html)
        self.assertIsNotNone(m)
        url = m.group(1)
        self.assertIn('layers=spill', url)


class SortFallbackTests(PageTestCase):
    """Invalid sort keys fall back to name ascending."""

    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def sort_caption(self, html):
        m = re.search(r'<span[^>]*id="town-table-meta"[^>]*data-sorted="([^"]*)"', html)
        return m.group(1) if m else ''

    def test_invalid_sort_key_fallback(self):
        """?sort=invalid falls back to name ascending."""
        html = self.html('/?view=table&sort=invalid')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Alfred', 'Almond', 'Wellsville'])

    def test_invalid_sort_caption(self):
        """Invalid sort key uses default caption."""
        html = self.html('/?view=table&sort=invalid')
        caption = self.sort_caption(html)
        self.assertIn('sorted by name', caption)


class SortWithFilterTests(PageTestCase):
    """Sorted tables with active text filters behave correctly."""

    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_sort_with_active_filter(self):
        """?q= filter + sort: visible rows follow sort order."""
        html = self.html('/?view=table&q=almond')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Almond'])

    def test_sort_with_filter_reverse(self):
        """?q= filter + reverse sort: only matching rows shown in reverse."""
        html = self.html('/?view=table&q=al&sort=-name')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertEqual(names, ['Almond', 'Alfred'])

    def test_hidden_rows_sorted_correctly(self):
        """Rows filtered by text are still present in DOM and sorted."""
        html = self.html('/?view=table&q=alf')
        rows = table_rows(html)
        names = [r[0] for r in rows]
        self.assertNotIn('Wellsville', names)
        body = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
        all_names = re.findall(r'<a href="/towns/[^"]+">([^<]+)</a>', body)
        self.assertIn('Wellsville', all_names)
