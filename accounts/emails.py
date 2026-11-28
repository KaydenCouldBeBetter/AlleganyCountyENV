"""Account emails (templates/accounts/email/, contract in docs/session-8-email-templates.md).

Each email is a subject, a plain-text body and an HTML body, sent as one multipart message. Development prints it in
the runserver console (D23); real sending is Phase 7.
"""
from functools import partial
from hashlib import sha256

from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string

from .tokens import RESEND_AFTER


def build(name, to, context):
    """Render templates/accounts/email/<name>{_subject.txt,.txt,.html} into a message to one address."""
    subject = ''.join(render_to_string(f'accounts/email/{name}_subject.txt', context).splitlines())
    message = EmailMultiAlternatives(subject=subject, body=render_to_string(f'accounts/email/{name}.txt', context),
                                     to=[to])
    message.attach_alternative(render_to_string(f'accounts/email/{name}.html', context), 'text/html')
    return message


def send_after_commit(name, to, context):
    """Render now, so a template mistake fails the request that caused it, but send only once the request's
    transaction commits: nobody gets a link to an account that was rolled back."""
    transaction.on_commit(partial(build(name, to, context).send))


def once_a_minute(kind, address):
    """True the first time in RESEND_AFTER that this kind of email may go to this address, False after that.

    cache.add succeeds only while the key is absent, so two requests at once can't both get True. The key holds a hash,
    not the address. The default cache lives in the server process (one process in development); Phase 7 with several
    workers needs a shared cache for the limit to hold across them."""
    key = f'accounts.{kind}:' + sha256(address.lower().encode()).hexdigest()
    return cache.add(key, 1, timeout=int(RESEND_AFTER.total_seconds()))
