"""Create the first Admin (D12, D38; A-8 in docs/session-8-accounts-plan.md).

    manage.py create_admin [--email EMAIL] [--full-name "NAME"]

Asks for what is not given, and always for the password, typed twice through getpass so it never shows on screen or
in the shell history. Refuses while an active Admin exists: later Admins are promoted in the staff site, where the
change is audited under the Admin who made it.

Writes through the migrator because row-level security lets only an Admin, or the migrator, add an Admin membership
(0009, join_analyst_or_admin). One transaction: the user (username = email, active, never a superuser), its Account
(email counted as verified) and its Admin membership. The audit log records all three with db_role envdb_migrator.
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import connections, transaction
from django.utils import timezone

from accounts.forms import EMAIL_MAX, password_problems as rule_problems
from core.models import Account

PASSWORD_TRIES = 3
User = get_user_model()


def clean_email(value):
    email = (value or '').strip().lower()  # one account per email, case-insensitive (0004)
    try:
        validate_email(email)
    except ValidationError:
        raise CommandError(f'{value!r} is not a valid email address.') from None
    if len(email) > EMAIL_MAX:  # the email is also the username, which holds 150 characters
        raise CommandError(f'That email is too long ({EMAIL_MAX} characters at most).')
    return email


def clean_name(value):
    name = ' '.join((value or '').split())
    if not name:
        raise CommandError('A full name is required.')
    if len(name) > Account._meta.get_field('full_name').max_length:
        raise CommandError('That name is too long (150 characters at most).')
    return name


def refuse_if_taken(alias, email):
    """Raise CommandError if an active Admin exists or the email is in use. Run as envdb_migrator (RLS sees all)."""
    if User.objects.using(alias).filter(is_active=True, groups__name='Admin').exists():
        raise CommandError('An active Admin already exists. Promote further Admins in the staff site (/staff/).')
    if User.objects.using(alias).filter(email__iexact=email).exists():
        raise CommandError(f'An account with the email {email} already exists.')


def password_problems(password, email, full_name):
    """The sign-up rules (accounts.forms.password_problems), checked against this email and full name."""
    problems = rule_problems(password, email=email, full_name=full_name)
    return ValidationError(problems).messages if problems else []


def create_admin(alias, email, full_name, password):
    """Create the Admin in one transaction and return the user. Checks again under a lock, so two runs at once
    cannot both create one."""
    with transaction.atomic(using=alias):
        cur = connections[alias].cursor()
        # The migrator connection runs as the owner, which RLS gives no policy (D41); drop to the login role
        # envdb_migrator, whose permissive policy applies. Ends with the transaction.
        cur.execute('SET LOCAL ROLE NONE')
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('create_admin'))")
        refuse_if_taken(alias, email)
        user = User(username=email, email=email, is_active=True, is_staff=False, is_superuser=False)
        user.set_password(password)
        user.save(using=alias)
        Account.objects.using(alias).create(user=user, full_name=full_name, email_verified_at=timezone.now())
        user.groups.add(Group.objects.using(alias).get(name='Admin'))
    return user


class Command(BaseCommand):
    help = 'Create the first Admin. Refuses while an active Admin exists.'

    def add_arguments(self, parser):
        parser.add_argument('--email', help='Sign-in email of the new Admin (asked for if left out).')
        parser.add_argument('--full-name', help='Full name, as shown on My account (asked for if left out).')
        parser.add_argument('--database', default='migrator', help='Database alias to write to (default: migrator).')

    def handle(self, *args, **options):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')

        email = clean_email(options['email'] if options['email'] is not None else input('Email: '))
        with transaction.atomic(using=alias):  # fail before asking for a password that could not be used
            connections[alias].cursor().execute('SET LOCAL ROLE NONE')
            refuse_if_taken(alias, email)
        full_name = clean_name(options['full_name'] if options['full_name'] is not None else input('Full name: '))

        password = self.ask_password(email, full_name)
        user = create_admin(alias, email, full_name, password)
        self.stdout.write(self.style.SUCCESS(
            f'Created Admin {user.email} ({full_name}). Sign in with this email at /accounts/login/.'))

    def ask_password(self, email, full_name):
        for _ in range(PASSWORD_TRIES):
            password = getpass('Password: ')
            if getpass('Password (again): ') != password:
                self.stderr.write('The passwords do not match.')
                continue
            problems = password_problems(password, email, full_name)
            if not problems:
                return password
            for problem in problems:
                self.stderr.write(problem)
        raise CommandError(f'No acceptable password after {PASSWORD_TRIES} tries; nothing was created.')
