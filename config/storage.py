"""Static files in production (Phase 7, docs/session-11-deployment.md)."""
from django.contrib.staticfiles.storage import ManifestStaticFilesStorage


def _is_source_map(pattern):
    return 'sourceMappingURL' in (pattern[0] if isinstance(pattern, tuple) else pattern)


class StaticFilesStorage(ManifestStaticFilesStorage):
    """Django's hashed file names, except that sourceMappingURL comments are left as they are.

    The vendored Chart.js and Leaflet builds (static/vendor/) name .map files that aren't shipped, and Django refuses to
    hash a file whose source map is missing. Their bytes stay exactly as published, so their checked hashes still hold;
    a browser asks for the map only while its developer tools are open, and gets a 404. Every url() and @import is
    still rewritten, and a missing one is still an error."""
    patterns = tuple((ext, tuple(p for p in found if not _is_source_map(p)))
                     for ext, found in ManifestStaticFilesStorage.patterns)
