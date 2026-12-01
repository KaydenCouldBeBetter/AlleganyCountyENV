"""Small text helpers shared by the staff site's modules."""
from zoneinfo import ZoneInfo

DISPLAY_TZ = ZoneInfo('America/New_York')


def eastern_minute(moment):
    return moment.astimezone(DISPLAY_TZ).strftime('%Y-%m-%d %H:%M') if moment else '—'
