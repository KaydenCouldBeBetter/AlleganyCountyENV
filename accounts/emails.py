"""Account emails (templates/accounts/email/, contract in docs/session-8-email-templates.md).

Each email is a subject, a plain-text body and an HTML body, sent as one multipart message. Development prints it in
the runserver console (D23); real sending is Phase 7.
"""
from functools import partial

from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string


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
