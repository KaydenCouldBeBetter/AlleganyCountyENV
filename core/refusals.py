"""What to tell someone when the database refuses a change (docs/security.md, section 6).

Forms check first and say more; row-level security, triggers and constraints have the last word, and this puts their
answer in plain words instead of a 500. Only refusals that are rules are translated. Anything else, such as a missing
grant, is a bug and must stay an error.
"""
from django.core.exceptions import ObjectNotUpdated

NOT_ALLOWED = 'Your role or your assigned towns don’t allow this change. Nothing was saved.'


def sqlstate(error):
    return getattr(error.__cause__, 'sqlstate', None)


def refusal_message(error):
    """Plain words for a DatabaseError that is one of the database's rules, or None for any other error."""
    if isinstance(error, ObjectNotUpdated):
        return NOT_ALLOWED  # an UPDATE that row-level security hid the row from: no error, no rows
    state = sqlstate(error)
    said = (error.__cause__.diag.message_primary or '') if state else ''
    if state == '42501' and 'row-level security' in said:
        return NOT_ALLOWED  # not "permission denied", which is a missing grant
    if state in ('23514', '23001') and said.startswith('envdb: '):
        words = said.removeprefix('envdb: ')
        return f'{words[:1].upper()}{words[1:]}. Nothing was saved.'
    return None
