# Chart.js 4.6.1 (vendored)

Chart library for the site pages (P-04, P-05: `static/js/site-chart.js`). Copied unchanged from the npm package so the
site loads no third-party script at runtime. Core only, no plugins (Kayden, Nov 24): standard lines and the typical-range
band are ordinary datasets (`docs/session-7-site-pages-plan.md`, D80).

| | |
|---|---|
| Version | 4.6.1 (published 2026-10-22 by the project's GitHub Actions; GitHub release `v4.6.1`) |
| Why not 4.6.2 | 4.6.2 (npm `latest`) was two days old when this was added (Nov 25, 2026). Kayden chose the five-week-old 4.6.1: a brand-new release is when a tampered package is most likely to go unnoticed. 4.6.2 is bug fixes only (e.g. #12421, responsive charts growing back in content-sized containers); update once it has aged |
| Source | https://registry.npmjs.org/chart.js/-/chart.js-4.6.1.tgz |
| Package integrity | `sha512-hJyniucsFmq//EvXYvJ6c6mahPoI3kaxdjVH8awTaJ/fDNWeSqqqArixMJWkWNN6fcYvPU3HneSANFNYtRi61g==` (matched the download) |
| License | MIT, © 2014-2024 Chart.js Contributors (see `LICENSE.md`) |
| Files | `chart.umd.min.js` (from `package/dist/`) and `LICENSE.md` (from `package/`) |

| File | SHA-256 (hex) |
|---|---|
| `chart.umd.min.js` | `87364cc2b2a76a6684929e7d6b80b18a897794db38400caff1fcf1791c6925d2` |
| `LICENSE.md` | `41a84aa2caba645f966a18d9c2056b73e6d3a81d80bc0046bc0011a2634d4cce` |

Both matched the per-file hashes jsDelivr publishes (`https://data.jsdelivr.com/v1/packages/npm/chart.js@4.6.1?structure=flat`,
base64 SHA-256) on Nov 25, 2026. unpkg's `?meta` no longer lists per-file hashes. The script contains no network calls
(`fetch`, `XMLHttpRequest`, `sendBeacon`); its only URLs are in comments.

The last line of `chart.umd.min.js` names a source map that is not copied; browsers fetch it only with developer tools
open, and a missing map changes nothing.

## Check or update

```bash
sha256sum static/vendor/chartjs/*        # compare with the table above
```
To update: download the new tarball, check it against `dist.integrity` from `https://registry.npmjs.org/chart.js/<version>`
and the files against jsDelivr's hashes, prefer a release at least a few weeks old, copy the same two files, and update
both tables. Do not edit the files here: project code goes in `static/js/site-chart.js`.
