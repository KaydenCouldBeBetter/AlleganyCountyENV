"""Gunicorn in the web container (Phase 7, docs/session-11-deployment.md).

Four processes with four threads each. Python runs one thread at a time per process, so pages render in parallel only
across processes: one process managed 3.8 pages a second in the practice load test (docs/session-11-deployment.md).
The email limits are shared through the database cache (config/settings.py, migration 0035). No access log: it would
keep every visitor's address (A-3 keeps none for successful sign-ins either). Errors go to stderr, which the container
keeps.
"""
bind = 'unix:/run/gunicorn/gunicorn.sock'
umask = 0o077
# Unix peers are trusted by Gunicorn. Django handles Caddy's scheme header;
# HTTP headers must not set Gunicorn's WSGI routing fields or scheme.
forwarder_headers = ''
secure_scheme_headers = {}
workers = 4
worker_class = 'gthread'
threads = 4
timeout = 60               # the longest page (a gage's site page since 2016) takes well under a second
graceful_timeout = 30
keepalive = 5
accesslog = None
errorlog = '-'
control_socket_disable = True   # gunicornc's socket (25.1+) isn't used, and $HOME is read-only in the container
