"""Small text helpers shared by the staff site's modules."""
from zoneinfo import ZoneInfo

DISPLAY_TZ = ZoneInfo('America/New_York')


def eastern_minute(moment):
    return moment.astimezone(DISPLAY_TZ).strftime('%Y-%m-%d %H:%M') if moment else '—'


def person_name(user):
    """Their name, never their email (a username is an email)."""
    account = getattr(user, 'account', None)
    return account.full_name if account else f'User #{user.pk}'
