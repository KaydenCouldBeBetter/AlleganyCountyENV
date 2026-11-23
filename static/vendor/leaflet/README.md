# Leaflet 1.9.4 (vendored)

Map library for the public pages (P-01 home map, P-03 town map). Copied unchanged from the npm package so the
site loads no third-party script at runtime; only the OpenStreetMap tiles come from outside.

| | |
|---|---|
| Version | 1.9.4 (npm `latest`, published 2023-05-18). 2.0 was in beta when this was added (Nov 23, 2026). |
| Source | https://registry.npmjs.org/leaflet/-/leaflet-1.9.4.tgz |
| Package integrity | `sha512-nxS1ynzJOmOlHp+iL3FyWqK89GtNL8U8rvlMOsQdTTssxZwCXh8N2NB3GDQOL+YR3XnWyZAxwQixURb+FA74PA==` |
| License | BSD 2-Clause, © 2010-2023 Vladimir Agafonkin, © 2010-2011 CloudMade (see `LICENSE`) |
| Files | `leaflet.js`, `leaflet.css`, `images/` (from `package/dist/`) and `LICENSE` (from `package/`) |

`leaflet.css` loads `images/…` by relative path, so keep this folder layout.

## Check or update

Each file's SHA-256 is published per file at https://unpkg.com/leaflet@1.9.4/?meta (`integrity`); all matched on Nov 23, 2026.
To update, download the new tarball, check its `dist.integrity` from `https://registry.npmjs.org/leaflet`, copy the
same files, and update this table. Do not edit the files here: project styles go in `static/css/site.css`.
