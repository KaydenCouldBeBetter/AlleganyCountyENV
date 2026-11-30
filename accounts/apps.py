from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Sign in, register, verify, reset and My account (G-02 to G-09; docs/session-8-accounts-plan.md).
    Views, forms and templates only: the models (Account, AccountToken) live in core, so every migration stays in
    one numbered sequence."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'
