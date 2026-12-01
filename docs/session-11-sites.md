# Session 11: S-07 and S-08 Sites (`feature/staff-sites`)

**Screens:** S-07 list `/staff/core/site/`, S-08 add and change · **Roles:** Steward, Admin · **Story:** US-16 (matrix row 11) · **Mockups:** `allegany-env-ui/screens/staff/S07-*.html`, `S08-*.html`

## What the database already does
| Rule | Where |
|---|---|
| Town set from the location; a point outside every town refused | trigger `site_set_locality` (0008) |
| Admins write any site; Stewards only in their towns, before and after the change | policies `staff_insert`, `staff_update` (0009), checked after the trigger |
| A water class needs a citation | `site_water_class_needs_citation` |
| Source ID unique within a source | `site_source_id_uniq` |
| No delete; every change audited | grants (0009), audit trigger (0007) |

Forms explain these rules first; the database still decides.

## What importers overwrite on a re-run
| Source | Overwritten | Left alone |
|---|---|---|
| USGS | name, type, location | water class, citation |
| Water Quality Portal | name, type, location | class and citation, once set (D73). A site left without a class gets one again if `water_classes.py` lists it |
| DEC wells, cleanup sites, spills | name, location (spills: also precision), detail tables | type; they never set a class |

On Fedora's `envdb`: 54 monitoring sites (USGS, WQP) and 4,324 pressure sites (DEC), no manual sites yet.

## S-07 list
- Columns: Name, Type, Town, Source, Water class, Readings. Readings are counted as the viewer may see them; pressure sites show "—".
- Search by name or source ID. Filters: type, town (a Steward's own towns only), has a water class or not. 50 to a page.
- A Steward lists only sites in their towns (`app_localities()`), as the screen notes ask. The database still lets everyone read sites; this is convenience.

## S-08 add and change
- **Add:** name, type, source ID, location, water class, citation. The source is always Manual entry (`DataSource.MANUAL`), shown and not choosable. The ID is checked against that source, because Django skips the unique check when the source isn't a form field.
- **Location:** latitude and longitude fields (the non-drag way, WCAG 2.5.7) and a Leaflet map with a pin to click or drag, kept in sync both ways. Town outlines are drawn. Without JavaScript the two fields do everything. Django's own map widget is not used: it loads OpenLayers from a CDN.
- **Town:** read-only, as saved. It doesn't change while the pin moves; it is set when saved.
- **Refusals in S-08's words:** a location in another town names that town and the Steward's towns (S08-refused); outside every town says so. The form checks first; `refusal_message` covers what only the database catches.
- **Water class:** needs a citation (field error). Not offered for pressure sites.
- **Saving writes only what the person changed** (Opus's note). The form carries the values it was loaded with (Django's `show_hidden_initial`), so a value someone else or an importer changed meanwhile is not put back. `update_fields` is passed to `save`; a Steward's refused update still raises, and is shown as a refusal.
- No delete button and no delete action.

## Files
| File | What |
|---|---|
| `core/admin_sites.py` (new) | `SiteAdmin(RoleModelAdmin)` and its form |
| `core/admin.py` | one import line at the end |
| `templates/admin/core/site/change_form.html` (new) | the map under the location fields |
| `static/js/site-pin.js`, `static/css/site-admin.css` (new) | pin and fields in sync; the map's size |
| `tests/security/test_site_page.py` (new) | below |

No migration. No change to an Opus file apart from the import line the plan allows.

## Tests
- Public and Analyst get nothing; Stewards and Admins list, add and change; nobody deletes.
- A Steward: adds in their town; refused in another town and outside every town; a county Steward adds between towns; can't change another town's site, nor move it into their own; can't move their own site out.
- A point outside the county; a class without a citation; an ID already used by Manual entry; bad coordinates.
- A Steward without towns can add nothing.
- Only changed columns are written: a name changed behind the form's back survives a save of the class.
- Imported fields can't be changed by a forged post.
- The list's filters, search and readings count; text from imports is escaped, in the map data too.

## Checks before the PR
All tests; break the important rules on purpose; both pages at 1440 and 390 px, keyboard, no JavaScript, pin and fields in sync. Browser checks need a signed-in staff user, so they will run against a throwaway local server on the test database, never `envdb`.

## Kayden's answers (Nov 30)
1. Only the three monitoring types can be added by hand.
2. On an imported site only the water class and citation can be edited; imported pressure sites are view-only.
3. The form enforces class GA for groundwater wells and refuses it elsewhere.

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D123 | Staff add only monitoring sites by hand, always with the Manual entry source. Wells, spills and cleanup sites need detail records, so they come only from imports |
| D124 | On an imported monitoring site only the water class and citation change; imported pressure sites are view-only. A town-only site (D67) shows no coordinates and no map |
| D125 | A groundwater well takes only class GA and other sites never GA. A form rule: the database allows any class |
| D126 | A site save writes only what the person changed, compared with what the form showed when opened, so it never restores a value changed since |

## Differences from the mockup
- The town doesn't change as the pin moves; it is set when saved.
- The map draws town outlines without names (OpenStreetMap shows place names).

## Checked (Nov 30)
- All 1,087 tests pass on `envdb_sonnet_test`.
- Broken on purpose, each caught: hidden initial values, whole-row save, pressure sites editable, imported fields editable, GA, citation, ID, town and outside-town checks, the Steward's list and town filter, who may view, town-only coordinates and map, the ID race message. "Who may view" first survived (the staff site's door hides it), so a test now asks the screen itself.
- Headless Chrome at 1440 and 390 px, with and without JavaScript, on pages rendered by a rolled-back test and served with the real static files: list, add, refused, hand-entered, imported, well and spill. No sideways page scroll, no script errors; click, drag and typing keep pin and fields in sync; the map and both fields are reached by Tab.
- Not checked: saving through a live server in a browser (tests post the forms); real county data on the map; Firefox, Edge, Safari; a screen reader.

## The shared staff theme (`static/css/admin-theme.css`)
Found while checking Sites; all four were already on `main` and affect other staff screens. Kayden chose to fix the first two here; the other two are the same file and made Sites hard to use. Fixed as their own commit; `bundle.css` (the design system) is unchanged.
1. Named form sections had white heading text on a light background.
2. Lists left a 260 px column empty (a grid for markup Django no longer produces), and a wide table could widen the page.
3. Long names stayed on one line; on a phone the pinned name column covered the whole table.
4. On a phone the search icon filled the search bar and left the input a few pixels wide.

Checked on the Sites list and form, the Parameters list and the Standard add form, at 1440 and 390 px. Other staff screens were not looked at. List links are still the text colour, as before.
