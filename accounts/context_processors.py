from django.utils.functional import SimpleLazyObject

from core.models import Account


def account_name(request):
    """The name in the header's account menu (G-01): the Account's full name, or the email for a user without one.
    Lazy, so a page that never shows the header (staff site, JSON) never queries."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {}

    def name():
        return Account.objects.filter(user=user).values_list('full_name', flat=True).first() or user.email or user.get_username()

    return {'account_name': SimpleLazyObject(name)}
