"""Display helpers for the public pages. Presentation only: stored values are never changed."""
import re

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
