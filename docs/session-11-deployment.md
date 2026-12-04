# Phase 7 Deployment: plan

**Branch:** `feature/deployment` · **Session:** Opus · **Planned:** Dec 1, 2026; revised Dec 2 after #40 (`main` `a24015b`). Since the first version, `main` has changed only tests, staff pages and docs, so the problems below still apply. On Dec 2, `check --deploy` gave the same errors and warnings as before.

**Requirements:** S2 (HTTPS only, HSTS, Secure cookies), S5, S8 (secrets only in the environment), P1, P3 (about 25 users at once, Should), M1 (can be rebuilt with Docker Compose), US-05b (email confirmation), US-13. **Earlier decisions:** D8 (own hardware), D31 (Caddy, to be confirmed in this phase), D36 (Compose services). Backups are on hold, so there is no backup service.

## Kayden's answers (Dec 1)
| # | Question | Answer |
|---|---|---|
| Q1 | How will people reach the site? | **Answered Dec 2:** `allegany.streiffseas.com`, a subdomain of Kayden's existing domain, through its own Cloudflare Tunnel (D154, step 6 below). Before: **not decided.** Most likely a named Cloudflare Tunnel, once Kayden has a domain on Cloudflare (a free or student one). Tailscale Funnel is the fallback and needs no domain. The design below works with either one in front, so building can start now |
| Q2 | How will it send email? | **Answered Dec 2:** Resend's free plan, over SMTP, from `noreply@allegany.streiffseas.com` (D155, step 7 below). Before: **Kayden will set up an email provider** (SMTP). Pick the domain first: providers usually ask you to verify the domain you send from |
| Q3 | A new database for the live site? | Not asked yet; needed only before going live. Recommended: a new one, built by following the README |

## What is wrong now
| # | Problem | How I know |
|---|---|---|
| 1 | **Behind an HTTPS proxy, every form is refused (403), sign-in included.** Emailed links start with `http://`, and HSTS isn't sent even with `DJANGO_HTTPS=1`. Django can't tell that the visitor used HTTPS | Simulated with Django's own middleware (Dec 1). With `SECURE_PROXY_SSL_HEADER`, all three are right |
| 2 | `SECRET_KEY` is in the code and in the repo's history (F6), `DEBUG` is on, and `ALLOWED_HOSTS` is empty | `check --deploy`: W009, W018, W020 |
| 3 | **Emails are only printed in the console, so nobody can confirm an account or reset a password** | `check --deploy`: mail.E001, an error |
| 4 | **No sender address is set**, so mail would come from Django's default, `webmaster@localhost`, which providers refuse | No `DEFAULT_FROM_EMAIL` in `config/settings.py` (Dec 2) |
| 5 | **No logging is set up.** With `DEBUG` off, Django emails 500 errors to `ADMINS`, which is empty, so they would be lost | No `LOGGING` or `ADMINS` in settings (Dec 2) |
| 6 | Settings don't load without the web, migrator and import passwords, so every process must have all three | `config/settings.py` |
| 7 | The hourly email limit uses `REMOTE_ADDR`. Behind a proxy that is the proxy's address, so all visitors share one limit of 10 | `accounts/limits.py` |
| 8 | Each process has its own cache, so with several processes the email limits are counted separately in each | `accounts/limits.py`, `accounts/emails.py` |
| 9 | There is no production server (Gunicorn), and `STATIC_ROOT` isn't set. Django doesn't serve static files with `DEBUG` off | `requirements.txt`, `config/settings.py` |
| 10 | Compose only has the database. Its project, container and volume names are fixed, so starting it from any checkout uses the real `envdb` | `docker-compose.yml` |
| 11 | **After a reboot, nothing starts until Kayden logs in.** `docker` here is rootless Podman 5.8.9 (through its socket, with Docker Compose 5.7.1). "Linger" is off for the user and `podman-restart.service` isn't enabled | `docker info`, `loginctl`, `systemctl --user` (Dec 2) |

`check --deploy` also suggests HSTS for subdomains and preload (W005, W021). I'll leave both off, because they also affect other sites on the same domain.

## Design
```
visitor ─HTTPS─▶ front (Cloudflare Tunnel's cloudflared container, or Tailscale Funnel) ─▶ Caddy ─▶ Gunicorn (web) ─▶ PostgreSQL
                                                                                          worker ─▶ PostgreSQL
```
### Settings
- **Safe by default:** `DEBUG` is on only with `DJANGO_DEBUG=1`. Otherwise the site won't start without `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`. Development and tests use a key made only for them. The old key isn't used anywhere.
- **Before this is merged, every development `.env` that runs a dev server needs `DJANGO_DEBUG=1`:** this checkout, the preview (before it's updated), Sonnet's and the Mac. Tests don't need it: they always use the development key. A new key signs everyone out and ends unused password-reset links. Authenticator apps and recovery codes don't depend on it.
- **HTTPS:** TLS ends at the front, so Caddy sees plain HTTP. Caddy accepts `X-Forwarded-Proto` only from the front's address and replaces it from anyone else, and Django trusts it only when `DJANGO_HTTPS=1`. Django also redirects to HTTPS, so a visitor who types `http://` is moved to HTTPS whichever front is used.
- **Visitor addresses:** Caddy finds the visitor's address once and passes it on in a header it always replaces (`X-Real-IP`). With Cloudflare, Caddy reads it from `CF-Connecting-IP`, but only on requests from the cloudflared container. Django reads that header only in production, and the email limits use it. A test sends forged headers.
- **Email:** the SMTP host, port, user and password come from the environment, with TLS on. `DEFAULT_FROM_EMAIL` uses Kayden's domain. Development keeps the console.
- **Logging:** errors and warnings go to the container's log (stderr), with no personal data beyond what Django already logs. `docker compose logs web` shows them.
- **Logins:** each database alias exists only if its password is set, as the superuser alias does now. Web gets only `envdb_web`, the worker and daily imports only `envdb_import`, and migrations only `envdb_migrator`. The database container still needs them all to create the roles. A test starts each process with only its own login.

### Services (a Compose file for production, separate from development)
- **db, web, worker, caddy, and cloudflared if Cloudflare is chosen.** No port is published to the outside. Caddy is published only on `127.0.0.1` (for Tailscale Funnel), and the database port isn't published at all. Images are pinned by digest, and our own containers don't run as root.
- **Its own project, container and volume names,** so it never touches the development `envdb` or its `allegany-env-db` container.
- **Web:** Gunicorn with **four processes of four threads**, sharing the email limits through Django's database cache (migration 0035). One process was too slow in the load test (step 4).
- **Gunicorn ingress:** Caddy and web share a named volume for the Unix socket. Caddy mounts it read-only. Recreate web and Caddy together when switching to the socket or reverting to TCP, since both ends must use the same transport.
- **Web database connections:** Compose enables 60-second reuse with a health check on first database use per request. Django checks age at request boundaries. Four Gunicorn processes of four threads use up to 16 web connections, or 32 if two generations overlap. Budget another connection for the import worker's dedicated advisory-lock session and one for the sequential daily jobs, plus headroom for manual tools, backups and monitoring. Check this budget against PostgreSQL's connection limit before adding web replicas, processes or threads. Set `DJANGO_DB_REUSE=0` in the production env file and recreate web to disable reuse.
- **Gunicorn version: 27.0.1** (Nov 12), pinned and hash-checked. No published advisory affects 26.2.0 (GitHub's advisory database lists none after 22.0.0), but 27.0 rejects malformed `Transfer-Encoding`, `Content-Length` and header lines, which are request-smuggling defences, and fixes the `gthread` worker used here.
- **Host header:** Caddy, and cloudflared before it, must pass on the visitor's `Host` header unchanged (both do by default). Django checks a form's origin against it, so a changed host would refuse every form.
- **Static files:** `collectstatic` adds a hash to each file name, so browsers don't keep old styles after an update (this caught us out during S-09). Caddy serves them and compresses pages.
- **Worker:** `run_import_requests`, restarted if it stops.
- **Daily jobs (a systemd user timer):** the five import commands (answer I1), each recorded as its own run, so one failure doesn't stop the others; and `purge_unconfirmed` (D93).
- **Starting after a reboot:** turn on linger for the user and enable `podman-restart.service`. Check it with a real reboot.
- **Order for an update:** back up, migrate, then update the code, as for `envdb`.

## What must be done before going live
| # | Item | Who | Waits for |
|---|---|---|---|
| 1 | Settings: safe defaults, new key, hosts, separate logins, logging | Opus | **Built Dec 2** (below) |
| 2 | HTTPS behind a proxy, visitor addresses, email settings and sender | Opus | **Built Dec 2** (below) |
| 3 | Gunicorn, static files, the web and worker images | Opus | **Built Dec 2** (below) |
| 4 | Production Compose and Caddy, without the front; a practice run in its own project | Opus | **Built and run Dec 2** (below) |
| 5 | Daily jobs, and starting after a reboot | Opus | **Built Dec 2** (below); a real reboot is still to check |
| 6 | The front: cloudflared's container and the tunnel (Cloudflare Tunnel; Funnel isn't possible from the server's `vmbr1`) | Opus, then Kayden in the dashboard | **Done Dec 2** (below) |
| 7 | An email account, with the domain verified (SPF and DKIM records) | Kayden | **Done Dec 2** (below) |
| 8 | The production `.env`: a new key, new database passwords, SMTP details. Never pasted into a chat | Kayden, from a list | **Done Dec 2**: the key and passwords were generated on the server, and Kayden pasted the tunnel token and the Resend key there |
| 9 | The live database (Q3), then the county, towns and imports | Kayden runs the commands | Q3 |
| 10 | The Admin account and its 2FA on the live site | Kayden | 9 |
| 11 | Checks on the live site (below) | Opus and Kayden | 10 |
| 12 | Docs: README (running it in production), `docs/security.md`, the project record, D145 onward, and the cover page notes (backups left out) | Opus | 11 |

Every development `.env` that runs a dev server needs `DJANGO_DEBUG=1` before step 1 is merged. Going live is a separate step, and only when Kayden says so.

## Tests
- **Settings:** the site won't start without its key and hosts, development settings still work, and each process starts with only its own login.
- **Proxy:** over HTTPS, forms work, links use `https://`, HSTS is sent, cookies are Secure, and `http://` redirects. Forged `X-Forwarded-Proto`, `X-Forwarded-For`, `X-Real-IP` and `CF-Connecting-IP` headers change nothing. An unknown host gets a 400, and a 404 or 500 page shows no debug details.
- **Email:** the limits count each visitor separately, and each worker thread shares the same count. Messages go to a test mail server, never to real people. The sender is the configured address.
- **Logging:** a 500 error appears in the log.
- Break each rule on purpose, after the same tests pass unbroken.
- **Practice run (step 4):** start from nothing in its own project, following the README (M1); sign in (with 2FA for the Admin); request an import; restart each service; check that the database and Gunicorn can't be reached from outside; load-test with 25 users (P1, P3); look at the pages at 1440 and 390 px.
- **On the live site (step 11):** a real HTTPS request through the front (proxy headers, visitor address, redirect); a real confirmation email and password reset; a reboot; the Phase 6 checks that waited for this (S2, P3, US-05b email arrives, M1). A person still checks Firefox, Safari, Edge, a screen reader and a real phone.

## Step 1: built (Dec 2)
- `config/settings.py`: `DEBUG` only with `DJANGO_DEBUG=1`. Production refuses to start without `DJANGO_SECRET_KEY` (50 characters or more, never the development key) and `DJANGO_ALLOWED_HOSTS`. The committed key is gone. Each database login exists only where its password is set; without the web login, `default` is Django's placeholder, which refuses every query. Production logs warnings and errors to stderr. `.env.example` lists the new variables.
- `tests/security/test_production_settings.py`, 15 tests. The web, import and migrator logins each start Django on their own in a new process, against the test database, with read-only commands only (`check`, `import_status`, `migrate --check`). The real worker isn't started, because a waiting request would make it fetch real data.
- Broken on purpose 9 ways, after the same tests passed unbroken, and each was caught: the development key accepted in production, no host check, any value turning `DEBUG` on, the web or the import login always defined, the migrator losing its owner role, no production logging, Django's logger silenced, and tests needing the production key (the run refuses to start).

## Step 2: built (Dec 2)
- **HTTPS:** with `DJANGO_HTTPS=1`, Django trusts `X-Forwarded-Proto` from Caddy and redirects plain HTTP to HTTPS. Forms work over HTTPS (the 403 is gone), emailed links start with `https://`, and HSTS and Secure cookies are sent. In development the header changes nothing.
- **Visitor addresses:** `config/middleware.py`, first in `MIDDLEWARE`, puts Caddy's `X-Real-IP` in `REMOTE_ADDR`, only with `DJANGO_HTTPS=1` and only when the header is a single valid address. The email limit and django-axes read `REMOTE_ADDR`, so each visitor now has their own limit (before, everyone shared Caddy's).
- **Email:** `DJANGO_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_SECURITY` (STARTTLS by default) and `DJANGO_FROM_EMAIL`, with a 20-second timeout. Production won't start without the host and the sender. Development still prints emails.
- `check --deploy` with production values reports only W005 and W021, which are left off on purpose (above).
- `tests/security/test_proxy_and_email.py`, 16 tests, including a real SMTP conversation with a fake mail server in the test. Broken on purpose 10 ways, and each was caught by the test meant for it: no proxy header, no redirect, development trusting `X-Real-IP`, any header text accepted, the middleware after `SecurityMiddleware`, production falling back to the console, STARTTLS off, the sender ignored, production without a sender, and no timeout.
- In tests, requests "from Caddy" carry a `Host` header. Without one, Django builds the host from the port (`testserver:80`) and refuses the form's origin. That is why the Host header note above matters.

## Step 3: built (Dec 2)
- **Gunicorn** (`deploy/gunicorn.conf.py`): one process, the `gthread` worker with 8 threads, errors to stderr, and **no access log**, because it would keep every visitor's address.
- **Static files:** `STATIC_ROOT` (`staticfiles/`, ignored by git), with hashed names in production. `config/storage.py` leaves `sourceMappingURL` comments alone. Without that, Django refuses to run, because the vendored Chart.js and Leaflet name `.map` files we don't ship. Their bytes stay as published, so the hashes checked when they were vendored still hold.
- **`Dockerfile`:** one `app` image for web and worker, with Python 3.14.10 slim (Debian trixie) pinned by digest, Debian's GDAL 3.10.3, GEOS 3.13.1 and PROJ, packages installed with `--require-hashes --only-binary=:all:`, `collectstatic` at build time, and user `app` (uid 10001), which can't write to the code. `.dockerignore` keeps `.env`, `.git`, `docs` and the mockups out. Built with `docker build --load` (this machine's builder doesn't keep the image without `--load`): 452 MB, no `.env` inside, and a coordinate transform through GDAL and PROJ works.
- `tests/security/test_production_static.py`, 6 tests: collectstatic with production's storage, every `{% static %}` a template names, rewritten CSS references, vendored scripts byte for byte, and Gunicorn's settings. Broken on purpose 6 ways, and each was caught.

## Step 4: built and run (Dec 2)
- **`compose.production.yml`:** db, web, worker, caddy, `tools` (profile; the migrator login, for migrate, add_locality, create_admin and the other account commands) and `cloudflared` (profile, step 6). It is always started with its own env file, which names the project (`deploy/production.env.example` lists every value). There are four networks:
  - `data` (internal): the database, the app and the tools;
  - `app` (internal): Caddy and the web app;
  - `edge`: Caddy's port and cloudflared;
  - `egress`: the web app's mail, and the worker's and the tools' downloads.

  App containers are read-only, drop every capability, and can't gain privileges.
- **`deploy/Caddyfile`:** plain HTTP on :8080 (published on 127.0.0.1 only), compression, a year's caching for hashed static files, no `Server` header, admin API off. It trusts forwarded headers from private addresses only, reads the visitor's address from `CADDY_CLIENT_IP_HEADER` (`CF-Connecting-IP` for Cloudflare; otherwise `X-Forwarded-For`, read from the right), and always replaces `X-Real-IP`. Caddy runs as uid 10001 from an image that carries the static files.
- **Images:** this machine's builder keeps an image only with `--load`, so build with `docker build --load --target app -t <project>-app .` and the same for `caddy`, then `up -d --no-build`.
- **Practice run** (project `alleganyenv-practice`, env file `~/.config/alleganycountyenv/practice.env`, mode 600, with throwaway secrets; `deploy/compose.practice.yml` adds a Mailpit test mail server). It started from an empty volume and followed the README:
  - migrate, `add_locality` (29 towns), and the five imports as one-off worker containers (2,686 wells, 18 cleanup sites, 1,616 spills, 890 water-quality results, 14,754 USGS daily values), then `create_admin`.
  - Through Caddy, acting as the front, **20 of 20 checks passed**: plain HTTP redirects; HSTS; no `Server` header; Secure and HttpOnly cookies; compression; a hashed CSS file cached for a year; an unknown host gets 400; a 404 page with no debug details; the visitor's address recorded by django-axes (a forged `X-Real-IP` and a made-up left-hand `X-Forwarded-For` were both ignored); registration emailed from the configured sender with an `https://` link that confirmed the account; the Admin's password, then 2FA set up with a code computed from the shown key; the staff home; an import asked for in the staff site and run by the worker container.
  - Restarting each service, and `down` then `up`, kept the data (15,644 readings) and the site answering. Only Caddy (8090) and the practice-only Mailpit (8026) are published, both on 127.0.0.1. The database has no internet, Caddy can't reach the database, and the web app can send mail. The development `allegany-env-db` kept running untouched.
  - `import_status` reports "Census TIGER/Line" as STALE, because `add_locality` records no import run. That was already the case and is unchanged.
- **Load (NFR P1, P3),** through Caddy, 25 visitors at once on the home map and table, the town list, a town, the busiest gage (3,987 readings), a water site, Methods and search:

  | | 1 process | 4 processes |
  |---|---|---|
  | 3 to 10 s on each page | median 0.36 s, 95th percentile 2.07 s, 18 of 328 over 2 s | median 0.34 s, 95th percentile 0.96 s, slowest 1.5 s, **none over 2 s** |
  | No pauses (stress) | 3.8 pages/s, median 5.9 s | 11.1 pages/s, median 1.4 s |

  One process renders one page at a time, because Python runs one thread at a time per process. Hence four processes, and the shared cache: **migration 0035** adds `django_cache` (outside RLS like `django_session`; only the web login writes it, and the backup login reads it like every table). `tests/security/test_shared_cache.py` has 5 tests, and 4 breaks were each caught. The map pages (home, towns, a town) are the heaviest, at about 0.25 s of CPU each; they could be cached if the live machine is slower.
- **After this is merged:** back up `envdb`, then apply 0035 there, as for earlier migrations. The Mac: done Dec 2, after a backup (it was also missing 0032 to 0034); its `.env` now has `DJANGO_DEBUG=1`, and all 1,527 tests pass there.

## Step 5: built (Dec 2)
- **`deploy/daily-jobs.sh <env file>`:** the five imports, each as a one-off worker container with the import login, then `purge_unconfirmed --days 7` with the migrator login. Each job runs even if an earlier one failed, the failures are named at the end, and the exit code is 1 if any failed.
- **`deploy/systemd/alleganyenv-daily@.service` and `.timer`:** a systemd user timer, daily at 05:30 Eastern (`America/New_York`, so daylight saving time doesn't move it), up to 15 minutes later at random, and `Persistent`, so a run missed while the computer was off happens at the next start. The instance name is the deployment: `alleganyenv-daily@live` uses `~/.config/alleganycountyenv/live.env` and runs the checkout named in `live.checkout`. The unit sets `DOCKER_HOST` to the Podman socket, which a user service doesn't get from the shell.
- **Checked with the practice stack:** `systemctl --user start alleganyenv-daily@practice.service` ran all six jobs in 20 s, every one succeeded, and the re-runs changed nothing (0 added, 0 updated). With one job name broken on purpose, that job failed and was named, the other five still ran, and the exit code was 1.
- **Starting after a reboot:** linger is on for the user (`loginctl enable-linger`), and `podman-restart.service` is enabled. It starts every container whose restart policy is `unless-stopped` or `always`, so the development database (`allegany-env-db`) and Docker's build helper start at boot too. **Not yet checked with a real reboot.** After the next reboot, check before logging in (over SSH) or right after:
  ```bash
  systemctl --user status podman-restart.service
  docker ps --format '{{.Names}} {{.Status}}'
  curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: env.practice.test' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8090/towns/
  ```
- **Daily jobs for the live site** (when it exists): `echo <live checkout> > ~/.config/alleganycountyenv/live.checkout`, copy both unit files to `~/.config/systemd/user/`, then `systemctl --user daemon-reload && systemctl --user enable --now alleganyenv-daily@live.timer`. `systemctl --user list-timers` shows the next run, and `journalctl --user -u alleganyenv-daily@live` shows what happened.
- A daily import and an import someone asked for can run at the same time, because commands have no lock (D142). Imports are safe to repeat, so the worst case is one of them recorded as failed.

## The server (Dec 2)
Kayden chose to host the live site on his Proxmox server (`streiffserver` on his Tailscale network), not on this development computer. Development stays on Fedora.

- **Host:** Proxmox VE 9.2 on Debian 13, x86-64, 12 cores, 23 GB of memory. It already runs `site1` (LXC 110), a site published through Cloudflare Tunnel from `vmbr1`.
- **Container:** LXC **103, `alleganyenv`**: unprivileged Debian 13 with `nesting` and `keyctl` (needed for Docker), 4 cores, 4 GB of memory and 1 GB of swap, 32 GB on `local-lvm`. It starts with the host (`onboot`, order 4).
- **Network:** `vmbr1`, at **10.10.20.30**. Like `site1`, it reaches the internet through the host's NAT, can't reach the other networks, and accepts no connection from outside. So the site is published only through Cloudflare Tunnel (cloudflared connects outward). Tailscale Funnel isn't possible from `vmbr1`, which blocks Tailscale's addresses.
- **Software:** Debian updates; Docker Engine 29.10.1 and Compose 5.8.1 from Docker's Debian repository, its signing key checked against Docker's published fingerprint (`9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88`). Docker runs as root's system service inside the container, so its restart policies bring the stack back at boot with no linger.
- **Code:** `/opt/alleganyenv`, copied from this computer with `git archive origin/main | ssh root@streiffserver "pct exec 103 -- tar -x -C /opt/alleganyenv"`, so the server needs no GitHub access. `DEPLOYED_COMMIT` there names the commit (`5382867`).
- **Secrets:** `/root/.config/alleganycountyenv/live.env` (mode 600), generated inside the container; its values never left it. Two values were stand-ins until steps 6 and 7 replaced them on Dec 2 (below): `DJANGO_ALLOWED_HOSTS=pending.invalid`, and the mail server (the Mailpit overlay, `deploy/compose.practice.yml`). The earlier versions are kept beside it as `live.env.before-tunnel` and `live.env.before-email`.
- **Built and loaded** there with the README's commands: images in 47 s; migrations through 0035; the county and its 29 towns; the five imports (the same counts as the practice run). No Admin yet: `create_admin` refuses once an active Admin exists, so Kayden makes the first one.
- **Checks on the server,** through Caddy:
  - 14 of the practice checks passed: the redirect, HSTS, no `Server` header, Secure cookies, compression, hashed static files cached for a year, unknown host 400, a 404 with no debug details, and registration with its `https://` link through Mailpit.
  - With `CADDY_CLIENT_IP_HEADER=CF-Connecting-IP`, the address in that header was recorded, and a forged `X-Real-IP` and `X-Forwarded-For` were ignored. (The practice check that sends only `X-Forwarded-For` fails here by design.)
- **Load,** 25 visitors pausing 3 to 10 s: median 0.48 s, 95th percentile 0.92 s, slowest 1.6 s, none over 2 s.
- **Reboot:** `pct reboot 103` brought all five services back, and the site answered within 25 s.
- **Daily jobs:** the units are system units in the container (`/etc/systemd/system`), with a drop-in, `alleganyenv-daily@.service.d/docker.conf`, that points `DOCKER_HOST` at Docker's socket. `alleganyenv-daily@live.timer` is enabled; a manual run succeeded.
- **Before going live:** the registration and failed sign-ins from these checks are test rows in this database. Wipe and rebuild it at go-live (`down -v`, then the README's steps, about 2 minutes), with the real host name and mail server in the env file.
- **To update the server later:** back up, then copy the new `main` with the same `git archive` command, rebuild both images, migrate with `tools`, and `up -d --no-build`.

## Step 6: the front (Dec 2)
- **Address:** `https://allegany.streiffseas.com` (D154). `streiffseas.com` is Kayden's domain for another site and already uses Cloudflare's nameservers. Cloudflare's free certificate (Universal SSL) covers the domain and one level of subdomain, so a deeper name such as `allegany.app.streiffseas.com` would need a paid certificate.
- **Its own tunnel, `alleganyenv`** (ID `d9fb0003-…`), not the other site's. That tunnel's connector runs in `site1` (LXC 110), which can't reach Caddy: Caddy listens only on 127.0.0.1 inside LXC 103, and the route names `caddy` by its Compose name. Every connector of a tunnel serves all its routes, so sharing one would send each site's visitors to the other's container too.
- **Set up:** in the dashboard (now **Networking → Tunnels**, no longer under Zero Trust), the Docker option, with only its token kept. The token is `TUNNEL_TOKEN` in `live.env`, and the stack runs with `--profile cloudflare`. One route: **Published application** `allegany.streiffseas.com` → `http://caddy:8080`, which also made the DNS record. `cloudflared` logged four connections (Chicago and Newark) and `Updated to new configuration` with that one route and a 404 for anything else. Its ICMP warnings (`ping_group_range`) only mean it can't proxy ping, which isn't used.
- **The first route didn't save**: the tunnel was Healthy with 0 routes, and Cloudflare answered NXDOMAIN for the name. Adding the route again from the tunnel's page worked. A tunnel with no route answers nothing, so check the Routes count after setup.
- **Checks through the real tunnel,** from the Mac, all passed:

  | Check | Result |
  |---|---|
  | HTTPS | 200, TLS 1.3, HTTP/2 |
  | `http://` | 301 to `https://`, sent by Cloudflare itself (Server: cloudflare, no Django headers), before Caddy |
  | HSTS, cookies | `max-age=31536000` for this host only; `Secure; HttpOnly; SameSite=Lax` |
  | A form over HTTPS | The sign-in form was accepted (no 403), so `X-Forwarded-Proto` reaches Django as `https` |
  | The visitor's address | django-axes recorded the Mac's own public address, the one Cloudflare's `/cdn-cgi/trace` gave |
  | Forged `X-Real-IP`, `X-Forwarded-For` | Ignored: the real address was recorded each time |
  | Forged `X-Forwarded-Proto: http` | Ignored: the form still worked |
  | Forged `CF-Connecting-IP` | Refused by Cloudflare (403, error 1000) before reaching the server |
  | Static files, compression | Hashed CSS cached for a year with gzip; pages with zstd |
  | 404 | No debug details |

- The site is public from here on, still with the test data of the server checks.

## Step 7: email (Dec 2)
- **Provider: Resend, free plan** (D155): 3,000 emails a month and 100 a day, far above confirmations and resets for about 25 users. Cloudflare Email Service was checked first: on the free plan it sends only to addresses verified in the account, so anyone else needs Workers Paid. Brevo (300 a day, account approval first) is the fallback. Ports 587 and 465 to `smtp.resend.com`, and 587 to Brevo, are open from LXC 103.
- **Sending domain: `allegany.streiffseas.com`, not `streiffseas.com`,** so its records stay apart from the other site's (a domain may have only one SPF record). Region US East. The records Resend asked for were added in Cloudflare (`streiffseas.com` → DNS → Records, DNS only): DKIM `resend._domainkey.allegany` (TXT), and `send.allegany` and `rsend.allegany` (CNAMEs to Resend's servers, which give the SPF and bounce records). Kayden added DMARC by hand: `_dmarc.allegany`, `v=DMARC1; p=none;`. Resend showed the domain Verified within minutes.
- **The key** has sending access only, for that domain. It is `DJANGO_SMTP_PASSWORD` in `live.env`, pasted there by Kayden. The rest: `DJANGO_SMTP_HOST=smtp.resend.com`, port 587, user `resend`, `starttls`, and `DJANGO_FROM_EMAIL=Allegany Env Data <noreply@allegany.streiffseas.com>`.
- **Mailpit is gone**: the stack now starts without `deploy/compose.practice.yml`, with `--remove-orphans`:
  ```bash
  cd /opt/alleganyenv
  docker compose -f compose.production.yml --env-file /root/.config/alleganycountyenv/live.env --profile cloudflare up -d --no-build --remove-orphans
  ```
- **Checks, to Kayden's Gmail** (the test account used a `+alleganytest` address, which Gmail delivers to the same inbox):
  - `manage.py sendtestemail` from the web container: arrived in the inbox.
  - Registration through the site: the confirmation email arrived in the inbox, from the configured sender, and its link confirmed the account.
  - Password reset through the site: the email arrived, its link set a new password, and signing in with it worked.
  - The first reset request sent nothing, and the first sign-ins failed, because the address was typed without `+alleganytest`, and that one has no account. That is the intended behaviour (the same page either way, and lockouts by address), not a fault.
- **Gunicorn's control socket** (new in 25.1, for `gunicornc`) was logging `Read-only file system: '/home/app'` at every start, because it is made under `$HOME`. Nothing uses it, so it is turned off (D156, #49). It reaches the server with the next deploy.
- **Test rows now in the live database:** the server checks' registration, the sign-in failures of steps 6 and 7, and the `+alleganytest` account. All go with the rebuild before going live.

## Not checked yet
- ~~What cloudflared sends as `X-Forwarded-Proto` and `CF-Connecting-IP`~~: checked Dec 2 (step 6). Tailscale Funnel isn't used (D153).
- ~~Whether Cloudflare can serve plain `http://` through the tunnel~~: it redirects to HTTPS itself (step 6).
- Whether rootless Podman starts everything after a real reboot with linger and `podman-restart.service` (step 5 has the commands).
- Everything in the design. So far, only the problems above have been checked.

## Sources (read through search results, Dec 1 and 2)
- [Cloudflare Tunnel: get started](https://developers.cloudflare.com/tunnel/get-started/) and [routing](https://developers.cloudflare.com/tunnel/concepts/routing/) (a domain on Cloudflare; several hostnames on one tunnel)
- [Cloudflare HTTP request headers](https://developers.cloudflare.com/fundamentals/reference/http-request-headers/) (`CF-Connecting-IP`; `X-Forwarded-For` is appended to)
- [cloudflared issue 1426](https://github.com/cloudflare/cloudflared/issues/1426) (forged `X-Forwarded-For` entries reach the origin), which is why Caddy reads `CF-Connecting-IP` instead
- Caddy forum threads on [Caddy behind Cloudflare Tunnel](https://caddy.community/t/caddy-cloudflare-tunnel-not-getting-correct-remote-ip-and-client-ip/26254) and [`trusted_proxies`](https://caddy.community/t/multiple-trusted-proxies-directives/23765): trust the cloudflared container's address, not Cloudflare's address ranges
- [Caddy `reverse_proxy`](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)
- [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel)
- [Gunicorn: deploying](https://gunicorn.org/deploy/) and [27.0.0 release notes](https://newreleases.io/project/pypi/gunicorn/release/27.0.0)
- Dec 2: [Universal SSL limitations](https://developers.cloudflare.com/ssl/edge-certificates/universal-ssl/limitations/) (one level of subdomain), [adding a published application to a tunnel](https://developers.cloudflare.com/cloudflare-one/networks/routes/add-routes/), [Cloudflare Email Service limits](https://developers.cloudflare.com/email-service/platform/limits/) (free plan: verified addresses only), [Resend's free plan](https://markrelay.com/research/site.resend.com-pricing-free-plan) and [Brevo's](https://markrelay.com/research/site.brevo.com-pricing-free-plan); Gunicorn's `control_socket` settings read from the installed 27.0.1 (`gunicorn/config.py`)

## Lab 1 release and database recovery

The submission site serves commit `352ea3bf41ecb0f88497ebbd7389216e71a3fc05` from LXC 103. The release uses PostgreSQL 18.7, PostGIS 3.7.0, Django 6.1.4, system libpq 17.12, and OpenSSL 3.5.10. The live Compose project is `alleganyenv-candidate`. The daily job still enters through `/opt/alleganyenv`, which resolves to `/opt/alleganyenv-release-352ea3b`.

- **Backup and restore rehearsal.** A full physical `pg_basebackup` with fetched WAL was checksummed and restored into a separate volume using the previous PostgreSQL image. The restored cluster started and had 30 locality records, 4,374 sites, and 15,652 readings. A copy upgraded to PostgreSQL 18.7 and PostGIS 3.7.0. The extension version check, database role checks, and fingerprints of boundaries, site locations, and reading values and statuses passed after reindexing.
- **Cutover.** After stopping the old write services, a second full backup was captured and restored into the new live volume. The extension upgrade, reindex, version checks, role checks, and fingerprint comparison passed again. Django found no pending migrations. The return path before new writes was the previous Compose stack on its original volume. Both the old volume and the cutover backup are retained.
- **Recover to a separate volume.** The protected server directory `/root/alleganyenv-backup-352ea3b/` contains `base.tar.gz` and `cutover.tar.gz` with their SHA-256 manifests. Verify the relevant manifest, extract the backup into `18/docker` in an unused volume mounted at `/var/lib/postgresql`, set PostgreSQL ownership and mode `0700` on the data directory, and start the matching PostgreSQL 18.6 image on an isolated network. Check the database before exposing it. To recover the upgraded service from this backup, repeat the release's PostgreSQL/PostGIS upgrade and checks. The archives are local to LXC 103. Restoring either archive would omit later writes, including the live grader accounts.
- **Live checks.** HTTPS served the new home page, sign-in, and the 29-town CSV. Both verification and password-reset emails reached the designated test inbox. The import worker reconnected after a database restart and held its PostgreSQL advisory lock. The daily timer is active and the login-retention service ran successfully. A host reboot and a fresh deployed load test were outside these checks.
- **Grader roles.** The Analyst has a saved Wellsville–Alfred comparison and follows the Wellsville streamgage. The Steward is scoped to Wellsville and can review the clearly labeled synthetic reading from the Staff review queue. The full validation and audit-history flow was rehearsed on the copy, and the live reading is still provisional. Admin authenticator enrollment and TOTP sign-in were rehearsed on the copy. The live Admin is ready for first-time enrollment by the grader. Deliver the credentials privately.
