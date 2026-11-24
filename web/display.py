"""Display helpers for the public pages. Presentation only: stored values are never changed."""
import re
from decimal import Decimal

# Map layers in panel order (P-01 mockup): (SiteType code, panel label, legend label, panel group).
# Plain language on public pages (design-system README). Only types with sites are shown (hide until data exists).
MAP_LAYERS = [
    ('water_quality_site', 'Water-quality sites', 'Water-quality site', 'monitoring'),
    ('stream_gage', 'Stream gages', 'Stream gage', 'monitoring'),
    ('groundwater_well', 'Groundwater wells', 'Groundwater well', 'monitoring'),
    ('oil_gas_well', 'Oil and gas wells', 'Oil and gas well', 'pressure'),
    ('spill', 'Spills', 'Spill', 'pressure'),
    ('remediation_site', 'Cleanup sites', 'Cleanup site', 'pressure'),
]

# Lowercase inside a name ("Root Creek at Davis Street at Bolivar NY"), except as the first word.
SMALL_WORDS = {'a', 'an', 'and', 'at', 'above', 'below', 'by', 'for', 'in', 'near', 'nr', 'of', 'on', 'or', 'the', 'to'}
# Kept in capitals: state codes and agency abbreviations that appear in source names.
KEEP_UPPER = {'NY', 'PA', 'US', 'USA', 'USGS', 'DEC', 'NYS'}


def join_words(words):
    """['a'] -> 'a'; ['a', 'b'] -> 'a and b'; ['a', 'b', 'c'] -> 'a, b and c'."""
    words = list(words)
    if len(words) < 2:
        return ''.join(words)
    return f"{', '.join(words[:-1])} and {words[-1]}"


def _capitalize(word):
    """'CREEK,' -> 'Creek,'; '(BELMONT)' -> '(Belmont)'; 'WILKES-BARRE' -> 'Wilkes-Barre'."""
    return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), word.lower())


def site_display_name(name):
    """Tidy an ALL-CAPS source name for reading: 'GENESEE RIVER AT WELLSVILLE NY' -> 'Genesee River at Wellsville NY'.

    Names with any lowercase letter are returned unchanged: someone already chose their capitals.
    """
    if name != name.upper():
        return name
    words = []
    for i, word in enumerate(name.split()):
        core = word.strip(',.;:()')
        if core in KEEP_UPPER or any(ch.isdigit() for ch in core):
            words.append(word)
        elif i > 0 and core.lower() in SMALL_WORDS:
            words.append(word.lower())
        else:
            words.append(_capitalize(word))
    return ' '.join(words)


def format_number(value):
    """A stored number for reading: trailing zeros dropped, thousands grouped. 82.200000 -> '82.2', 1267 -> '1,267'."""
    if value is None:
        return ''
    return format(Decimal(str(value)).normalize(), ',f')


# condition (analysis.town_latest_status) -> (StatusBadge modifier, words, icon). Exceeds is the only solid badge;
# readings compared with a site's own history are informational, not a standard verdict.
CONDITION_BADGES = {
    'exceeds': ('exceeds', 'Exceeds standard', 'alert'),
    'meets': ('meets', 'Meets standard', 'check'),
    'lower_than_usual': ('nostd', 'Lower than usual', 'minus'),
    'normal': ('nostd', 'Within typical range', 'minus'),
    'higher_than_usual': ('nostd', 'Higher than usual', 'minus'),
    'no_baseline': ('nostd', 'No typical range yet', 'minus'),
    'no_standard': ('nostd', 'No standard', 'minus'),
}


def status_display(row):
    """Wording for one web.queries.town_status row: {value, compared, compared_caption, badge, badge_text, icon}."""
    unit, condition = row['unit'], row['condition']
    lo, hi = row['lower_limit'], row['upper_limit']
    if condition in ('exceeds', 'meets'):
        if lo is not None and hi is not None:
            compared = f'{format_number(lo)}–{format_number(hi)} {unit}'
        elif hi is not None:
            compared = f'Max {format_number(hi)} {unit}'
        else:
            compared = f'Min {format_number(lo)} {unit}'
        caption = row['citation']
    elif condition in ('lower_than_usual', 'normal', 'higher_than_usual'):
        compared = f'Typical range {format_number(row["p10"])}–{format_number(row["p90"])} {unit}'
        caption = (f'10th–90th percentile for this time of year, '
                   f'{row["baseline_first_year"]}–{row["baseline_last_year"]}')
    elif condition == 'no_baseline':
        compared, caption = 'No typical range yet', 'Too little history at this site'
    else:
        compared, caption = 'No standard', 'Shown as measured'
    badge, text, icon = CONDITION_BADGES.get(condition, CONDITION_BADGES['no_standard'])
    return {'value': f'{format_number(row["value"])}', 'compared': compared, 'compared_caption': caption,
            'badge': badge, 'badge_text': text, 'icon': icon}
