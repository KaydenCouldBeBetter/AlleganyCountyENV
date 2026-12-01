# Phase 7 Deployment: plan

**Branch:** `feature/deployment`, from `main` at `d547fc3` · **Session:** Opus · **Status:** planned Dec 1, 2026. Nothing is built until Q1 and Q2 are answered.

**Requirements:** S2 (HTTPS only, HSTS, Secure cookies), S5, S8 (secrets only in the environment), P1, P3 (about 25 users at once, Should), M1 (can be rebuilt with Docker Compose), US-13. **Earlier decisions:** D8 (own hardware, with an Oracle VM as the fallback), D31 (Caddy, to be confirmed in this phase), D36 (Compose services: caddy, web, db, backup). Backups are on hold, so there is no backup service.

## What is wrong now
| # | Problem | How I know |
|---|---|---|
| 1 | **Behind an HTTPS proxy, every form is refused (403), sign-in included.** Emailed links start with `http://`, and HSTS isn't sent even with `DJANGO_HTTPS=1`. Django can't tell that the visitor used HTTPS | Simulated with Django's own middleware. With `SECURE_PROXY_SSL_HEADER`, all three are right |
| 2 | `SECRET_KEY` is in the code and in the repo's history (F6), `DEBUG` is on, and `ALLOWED_HOSTS` is empty | `check --deploy`: W009, W018, W020 |
| 3 | **Emails are only printed in the console, so nobody can confirm an account or reset a password** | `check --deploy`: mail.E001, an error |
| 4 | Settings don't load without the web, migrator and import passwords, so every process must have all three | `config/settings.py` |
| 5 | The hourly email limit uses `REMOTE_ADDR`. Behind a proxy that is the proxy's address, so all visitors share one limit of 10 | `accounts/limits.py` |
| 6 | Each process has its own cache, so with several processes the email limits are counted separately in each | `accounts/limits.py`, `accounts/emails.py` |
| 7 | There is no production server (Gunicorn), and `STATIC_ROOT` isn't set. Django doesn't serve static files with `DEBUG` off | `requirements.txt`, `config/settings.py` |
| 8 | Compose only has the database. Its project, container and volume names are fixed, so starting it from any checkout uses the real `envdb` | `docker-compose.yml` |

`check --deploy` also suggests HSTS for subdomains and preload (W005, W021). I'll leave both off, because they also affect other sites on the same domain. It also suggests redirecting HTTP to HTTPS in Django (W008), which the proxy does instead.

## Design
### Settings
- **Safe by default:** `DEBUG` is on only with `DJANGO_DEBUG=1`. Otherwise the site won't start without `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`. Development and tests use a key made only for them. The old key isn't used anywhere.
- **Before this is merged, every development `.env` needs `DJANGO_DEBUG=1`:** this checkout, the preview, Sonnet's and the Mac. A new key signs everyone out and ends unused password-reset links. Authenticator apps and recovery codes don't depend on it.
- **HTTPS:** `DJANGO_HTTPS=1` also sets `SECURE_PROXY_SSL_HEADER`. That is safe only if visitors can't reach Gunicorn directly and the proxy replaces any `X-Forwarded-Proto` they send. Caddy does by default, unless told to trust another proxy. With Q1's Tailscale option, TLS ends before Caddy, so Caddy would see plain HTTP. The header must then be set for that route only. Real requests will test it.
- **Visitor addresses:** the proxy passes on one address it has checked, and Django uses it only in production. A test sends a forged header. How Tailscale passes it on isn't confirmed yet.
- **Logins:** each database alias exists only if its password is set, as the superuser alias does now. Web gets only `envdb_web`, the worker and daily imports only `envdb_import`, and migrations only `envdb_migrator`. The database container still needs them all to create the roles. A test starts each process with only its own login.

### Services
- **db, web, worker and caddy.** Only Caddy can be reached from outside the Compose network, and the database port stays on `127.0.0.1`. Images are pinned by digest, and our own containers don't run as root.
- **Web:** Gunicorn with **one process and several threads**, so they share one cache (problem 6). Restarting it resets the email limits. If the 25-user load test is too slow, the next step is a shared database cache, which needs a migration.
- **Gunicorn version:** pinned and hash-checked like the other packages. 26.2.0 (Aug 24) fits the rule of using releases a few weeks old. 27.0.1 came out on Nov 12. First I'll check whether 27.x fixes any security problem that affects 26.2.0.
- **Static files:** `collectstatic` adds a hash to each file name, so browsers don't keep old styles after an update (this caught us out during S-09). Caddy serves the files and compresses pages.
- **Worker:** restarts if it stops. A daily system timer runs the five import commands (answer I1). Each failure is recorded as a failed run, and one failure doesn't stop the others.
- **Order:** back up, migrate, then update the code, as for `envdb`.

### Practice run
The whole setup runs in **its own Compose project, with its own container, volume and ports**. It never uses `allegany-env-db`, its volume, or the unrelated Supabase containers. It starts empty and follows the README, which also tests M1.

## Questions for Kayden
| # | Question | Recommended |
|---|---|---|
| Q1 | How will people reach the site? | **Tailscale Funnel.** Tailscale is already installed and connected on this computer. Funnel gives a permanent public HTTPS address ending in `.ts.net`, with no domain to buy and no router ports to open. It isn't turned on yet, and you would turn it on. Its bandwidth is limited, and the site works only while this computer is on. The other choices are your own domain (with Caddy handling HTTPS and ports 80 and 443 open on your router, or a named Cloudflare Tunnel, whose domain must be on Cloudflare) or the Oracle VM (D8) |
| Q2 | How will it send email? | **A real email provider (SMTP).** You create the account and put its password in `.env`. Otherwise new people can't register themselves and nobody can reset a password. The README would have to say so, because registration is an approved feature |
| Q3 | Should the live site use a new database, or today's `envdb`? **Needed only before going live** | **A new one,** built by following the README. Development then can't affect the live site, and it proves the setup works from nothing. You would create your Admin account there again |

## Tests
- **Settings:** the site won't start without its key and hosts, development settings still work, and each process starts with only its own login.
- **Proxy:** over HTTPS, forms work, links use `https://`, HSTS is sent and cookies are Secure. Forged `X-Forwarded-Proto` and `X-Forwarded-For` headers change nothing. An unknown host gets a 400, and a 404 or 500 page shows no debug details.
- **Email:** the limits count each visitor separately, and each worker thread shares the same count. Messages go to a test mail server, never to real people.
- Break each rule on purpose, after the same tests pass unbroken.
- **Practice run:** start from nothing, sign in (with 2FA for the Admin), request an import, restart each service and reboot the stack, check that only Caddy can be reached, load-test with 25 users (P1, P3), and look at the pages at 1440 and 390 px.

## Steps (one commit each)
1. Settings and separate logins.
2. The proxy, visitor addresses and email.
3. Gunicorn, static files, and the web and worker images.
4. Compose and Caddy, then the practice run and load test.
5. The daily imports.
6. Docs (D145 onward) and a PR. **Going live is a separate step, and only when Kayden says so.**

## Not checked yet
- How Tailscale Funnel passes on the visitor's address and `X-Forwarded-Proto`, and whether its bandwidth limit is enough.
- Whether rootless Podman starts the services again after a reboot. Here it can't use ports below 1024, which affects the own-domain option only.
- Everything in the design. So far, only the problems above have been checked.

## Sources (read through search results, Dec 1)
- [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel)
- [Caddy `reverse_proxy`](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)
- [Cloudflare quick tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/): temporary addresses, for testing only, so not an option here
- [Gunicorn: deploying](https://gunicorn.org/deploy/) and [2026 changes](https://gunicorn.org/2026-news/)
