"""Phase 7 step 2 (docs/session-11-deployment.md): HTTPS behind Caddy, the visitor's address, and email.

The HTTPS tests take their values from config/settings.py loaded with DJANGO_HTTPS=1, so they test what production
gets, not a copy. A forged header from a visitor is Caddy's to replace (step 4); here Django must ignore those headers
in development, and accept only a single valid address from X-Real-IP."""
import re
import socketserver
import threading

from django.conf import global_settings
from django.core import mail
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, override_settings
from django.utils.module_loading import import_string

from accounts.limits import network_allows_email
from config.middleware import RealClientAddressMiddleware
from tests.accounts.test_register import RegisterTestCase
from tests.accounts.test_sign_in import GOOD
from tests.pages.base import DB

from .test_production_settings import PRODUCTION, load

HTTPS_KEYS = ('SECURE_PROXY_SSL_HEADER', 'SECURE_SSL_REDIRECT', 'SECURE_HSTS_SECONDS', 'SESSION_COOKIE_SECURE',
              'CSRF_COOKIE_SECURE', 'TRUST_X_REAL_IP')
# What Caddy passes on for a browser's https:// request. Caddy keeps the visitor's Host header: without one, Django
# would build the host from the server port ("testserver:80") and the origin check would fail.
FROM_CADDY = {'HTTP_X_FORWARDED_PROTO': 'https', 'HTTP_ORIGIN': 'https://testserver', 'HTTP_HOST': 'testserver'}


def production_https():
    conf = load({**PRODUCTION, 'DJANGO_HTTPS': '1'})
    return {key: conf.get(key, getattr(global_settings, key, None)) for key in HTTPS_KEYS}   # unset: Django's default


class HttpsBehindCaddyTests(RegisterTestCase):
    def token_from(self, response):
        return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response.content.decode()).group(1)

    def sign_in_attempt(self, browser):
        page = browser.get('/accounts/login/', **FROM_CADDY)
        self.assertEqual(page.status_code, 200)
        return browser.post('/accounts/login/', {'username': 'nobody@example.org', 'password': GOOD,
                                                  'csrfmiddlewaretoken': self.token_from(page)}, **FROM_CADDY)

    def test_forms_work_over_https(self):
        """A browser on https:// sends its Origin. Without trusting Caddy's header, Django thinks the request is plain
        HTTP, the origin doesn't match, and every form is refused: the problem this step fixes."""
        self.as_web()
        with self.settings(**production_https()):
            answer = self.sign_in_attempt(Client(enforce_csrf_checks=True))
            self.assertEqual(answer.status_code, 200)               # the sign-in page again, with its error
            self.assertContains(answer, 'ae-banner--error', status_code=200)
        with self.settings(**{**production_https(), 'SECURE_PROXY_SSL_HEADER': None, 'SECURE_SSL_REDIRECT': False}):
            self.assertEqual(self.sign_in_attempt(Client(enforce_csrf_checks=True)).status_code, 403)

    def test_emailed_links_use_https(self):
        self.as_web()
        with self.settings(**production_https()), self.captureOnCommitCallbacks(using=DB, execute=True):
            self.browser.post('/accounts/register/', {
                'full_name': 'River Stone', 'email': 'river@example.org', 'organization': '',
                'password1': GOOD, 'password2': GOOD}, **FROM_CADDY)
        (message,) = mail.outbox
        self.assertRegex(message.body, r'https://testserver/accounts/verify/[A-Za-z0-9_-]{43}/')
        self.assertNotIn('http://', message.body)

    def test_hsts_and_secure_cookies(self):
        with self.settings(**production_https()):
            page = Client().get('/accounts/login/', **FROM_CADDY)
        self.assertEqual(page['Strict-Transport-Security'], 'max-age=31536000')
        self.assertTrue(page.cookies['csrftoken']['secure'])
        self.assertTrue(page.cookies['csrftoken']['httponly'])

    def test_plain_http_is_sent_to_https(self):
        with self.settings(**production_https()):
            page = Client().get('/towns/?sort=name')
        self.assertEqual(page.status_code, 301)
        self.assertEqual(page['Location'], 'https://testserver/towns/?sort=name')

    def test_in_development_the_headers_change_nothing(self):
        page = Client().get('/accounts/login/', **FROM_CADDY)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('Strict-Transport-Security', page)
        self.assertFalse(page.wsgi_request.is_secure())

    def test_an_unknown_host_is_refused(self):
        with self.settings(ALLOWED_HOSTS=['env.example.org'], DEBUG=False):
            page = Client().get('/', HTTP_HOST='attacker.example.com')
        self.assertEqual(page.status_code, 400)
        self.assertNotIn('ALLOWED_HOSTS', page.content.decode())    # no debug page


class ClientAddressTests(SimpleTestCase):
    CADDY = '10.89.0.5'

    def address(self, real_ip=None):
        request = RequestFactory().get('/', REMOTE_ADDR=self.CADDY,
                                       **({} if real_ip is None else {'HTTP_X_REAL_IP': real_ip}))
        RealClientAddressMiddleware(lambda r: HttpResponse())(request)
        return request.META['REMOTE_ADDR']

    def test_behind_caddy_the_visitor_address_is_used(self):
        with self.settings(TRUST_X_REAL_IP=True):
            self.assertEqual(self.address('203.0.113.9'), '203.0.113.9')
            self.assertEqual(self.address(' 2001:db8::7 '), '2001:db8::7')
            for bad in ('', 'junk', '203.0.113.9, 198.51.100.1', '203.0.113.9:443', None):
                with self.subTest(header=bad):
                    self.assertEqual(self.address(bad), self.CADDY)

    def test_in_development_the_header_is_ignored(self):
        with self.settings(TRUST_X_REAL_IP=False):
            self.assertEqual(self.address('203.0.113.9'), self.CADDY)

    def test_only_production_trusts_it(self):
        self.assertIs(load({**PRODUCTION, 'DJANGO_HTTPS': '1'})['TRUST_X_REAL_IP'], True)
        self.assertIs(load({**PRODUCTION, 'DJANGO_HTTPS': ''})['TRUST_X_REAL_IP'], False)
        self.assertIs(load({'DJANGO_DEBUG': '1', 'DJANGO_HTTPS': ''})['TRUST_X_REAL_IP'], False)

    def test_it_runs_before_anything_reads_the_address(self):
        from django.conf import settings
        self.assertEqual(settings.MIDDLEWARE[0], 'config.middleware.RealClientAddressMiddleware')


@override_settings(ACCOUNTS_EMAILS_PER_IP_PER_HOUR=2)
class EmailLimitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def allowed(self, real_ip):
        request = RequestFactory().get('/', REMOTE_ADDR='10.89.0.5', HTTP_X_REAL_IP=real_ip)
        RealClientAddressMiddleware(lambda r: HttpResponse())(request)
        return network_allows_email(request)

    def test_each_visitor_has_their_own_limit_behind_caddy(self):
        with self.settings(TRUST_X_REAL_IP=True):
            self.assertEqual([self.allowed('203.0.113.9') for _ in range(3)], [True, True, False])
            self.assertTrue(self.allowed('198.51.100.1'))
        cache.clear()
        with self.settings(TRUST_X_REAL_IP=False):       # what happened before: everyone was Caddy
            self.assertEqual([self.allowed('203.0.113.9') for _ in range(2)], [True, True])
            self.assertFalse(self.allowed('198.51.100.1'))

    def test_gunicorn_threads_share_the_count(self):
        with self.settings(TRUST_X_REAL_IP=True):
            results = []
            threads = [threading.Thread(target=lambda: results.append(self.allowed('203.0.113.9'))) for _ in range(3)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(sorted(results), [False, True, True])


class FakeSmtpServer(socketserver.ThreadingTCPServer):
    """Just enough SMTP for smtplib to deliver one message to this test, never to anyone else."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.envelopes, self.messages = [], []

        class Handler(socketserver.StreamRequestHandler):
            def handle(handler):
                def say(text):
                    handler.wfile.write(f'{text}\r\n'.encode())
                say('220 test mail server')
                data, lines = False, []
                for raw in handler.rfile:
                    line = raw.decode().rstrip('\r\n')
                    if data:
                        if line == '.':
                            data = False
                            self.messages.append('\n'.join(lines))
                            say('250 queued')
                        else:
                            lines.append(line)
                        continue
                    command = line.upper()
                    if command.startswith('EHLO'):
                        say('250-test')
                        say('250 8BITMIME')
                    elif command.startswith(('MAIL FROM', 'RCPT TO')):
                        self.envelopes.append(line)
                        say('250 ok')
                    elif command == 'DATA':
                        data = True
                        say('354 go on')
                    elif command == 'QUIT':
                        say('221 bye')
                        return
                    else:
                        say('250 ok')

        super().__init__(('127.0.0.1', 0), Handler)


class EmailSettingsTests(SimpleTestCase):
    def test_production_needs_a_mail_server_and_a_sender(self):
        for name in ('DJANGO_SMTP_HOST', 'DJANGO_FROM_EMAIL'):
            with self.subTest(missing=name), self.assertRaisesRegex(Exception, name):
                load({**PRODUCTION, name: ''})
        with self.assertRaisesRegex(Exception, 'DJANGO_SMTP_SECURITY'):
            load({**PRODUCTION, 'DJANGO_SMTP_SECURITY': 'tls'})

    def test_starttls_by_default_and_ssl_when_asked(self):
        options = load(PRODUCTION)['MAILERS']['default']['OPTIONS']
        self.assertEqual((options['host'], options['port'], options['use_tls'], options['use_ssl']),
                         ('smtp.example.org', None, True, False))      # Django picks port 587 for STARTTLS
        options = load({**PRODUCTION, 'DJANGO_SMTP_SECURITY': 'ssl', 'DJANGO_SMTP_PORT': '465'})['MAILERS']['default']['OPTIONS']
        self.assertEqual((options['port'], options['use_tls'], options['use_ssl']), (465, False, True))
        self.assertEqual(options['timeout'], 20)

    def test_development_prints_emails(self):
        conf = load({'DJANGO_DEBUG': '1', 'DJANGO_SMTP_HOST': '', 'DJANGO_FROM_EMAIL': ''})
        self.assertEqual(conf['MAILERS']['default']['BACKEND'], 'django.core.mail.backends.console.EmailBackend')

    def test_a_real_message_reaches_the_mail_server_from_the_sender(self):
        server = FakeSmtpServer()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conf = load({**PRODUCTION, 'DJANGO_SMTP_HOST': '127.0.0.1', 'DJANGO_SMTP_PORT': str(server.server_address[1]),
                     'DJANGO_SMTP_SECURITY': 'none'})
        mailer = conf['MAILERS']['default']
        backend = import_string(mailer['BACKEND'])(alias='default', **mailer['OPTIONS'])
        sent = backend.send_messages([EmailMessage('Confirm your account', 'The link.', conf['DEFAULT_FROM_EMAIL'],
                                                   ['river@example.org'])])
        self.assertEqual(sent, 1)
        self.assertEqual([e.lower() for e in server.envelopes[:2]], ['mail from:<noreply@env.example.org>', 'rcpt to:<river@example.org>'])
        self.assertIn('From: Allegany Env Data <noreply@env.example.org>', server.messages[0])
        self.assertIn('Subject: Confirm your account', server.messages[0])
