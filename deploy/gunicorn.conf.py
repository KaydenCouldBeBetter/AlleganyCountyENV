"""Gunicorn in the web container (Phase 7, docs/session-11-deployment.md).

One process with threads: the email limits live in Django's cache, which is per process (accounts/limits.py), so every
request must share one. If the 25-user load test is too slow, the next step is a shared database cache, not more
processes. No access log: it would keep every visitor's address (A-3 keeps none for successful sign-ins either);
errors go to stderr, which the container keeps.
"""
bind = '0.0.0.0:8000'      # inside the container; only Caddy can reach it (compose.production.yml)
workers = 1
worker_class = 'gthread'
threads = 8
timeout = 60               # the longest page (a gage's site page since 2016) takes well under a second
graceful_timeout = 30
keepalive = 5
accesslog = None
errorlog = '-'
