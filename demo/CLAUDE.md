# Dispersed camping finder demo: working rules

Static walkthrough of the tool's results for San Luis Obispo County, for visitors to the owner's website. Branch `demo`; the run-it-yourself tool lives on `main` (`src/`). Served by its own Cloudflare Worker from `demo/public/` at https://dispersed-demo.nick.burgnon.com.

- Vanilla HTML/CSS/JS, no framework, no bundler, no build step. MapLibre is vendored in `public/vendor/` (4.7.1, pinned). Ask before adding a dependency, service, account or token.
- Look follows `burgnon/STYLE.md` (Tools palette, Barlow and Barlow Condensed, 2 px radius, double-rule neatline, one accent). Every colour is a token in `css/tokens.css`; map paint reads the `--m-*` tokens through `js/theme.js`. No hex in `app.css` (a test checks).
- The demo reads only `public/snapshot/` (made by `tools/freeze_demo.py` from a pipeline run). It never runs the pipeline. Don't edit `src/` from here; merge `main` into `demo` instead.
- Every result in the text is a `{placeholder}` filled from `snapshot/stats.json`. If new data changes a finding, change the sentence too.
- Links open in a new tab with `rel="noopener"`. Contact is LinkedIn only; never an email address or phone number. Public-safe: no secrets, personal data or `workers.dev` URLs (a test checks).
- Preview: `cd demo && npm run serve` (http://localhost:8765). Tests: `cd demo && npm test`. Real-browser check: Playwright against the served page (the page sets `body[data-ready]` and exposes `window.__map`).
- Ask the owner before: pushing, the first deploy, the hub listing in the `burgnon` repo, and anything involving the Mapbox token or hostname.
