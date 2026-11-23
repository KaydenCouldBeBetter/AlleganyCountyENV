ROLE_ORDER = ('Admin', 'Steward', 'Analyst')


def staff_role(request):
    """The signed-in user's highest role, for the staff header. Display only: the database decides access (app_role())."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or not user.is_active:
        return {}
    names = set(user.groups.values_list('name', flat=True))
    return {'staff_role': next((role for role in ROLE_ORDER if role in names), None)}
