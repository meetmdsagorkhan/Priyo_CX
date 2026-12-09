# Vercel preview (review deployments)

The Vercel project `priyo_cx` deploys only the workspace frontend
(`apps/workspace`) and the bridge API (`services/bridge`). There is
no Zammad, no Postgres and no second process on Vercel, so the bridge
runs in **preview mode** there: it serves the same synthetic sample
workspace the local preview script serves, entirely in-process.

## How it works

- `BRIDGE_PREVIEW=true` makes the bridge lifespan (`api.create_app`)
  migrate a local SQLite database, seed it once with synthetic
  workspace records, and install an in-process fake native service
  (`priyo_bridge.preview`, served through `httpx.MockTransport`).
  Production never takes this path: explicit migration is mandatory
  there and no preview transport is installed.
- The frontend's "Open sample workspace" button posts
  `/cx/preview/session` (or `/cx/preview/customer-session` for the
  customer portal). Those routes return 404 unless preview mode is
  on, and set the `priyo_preview` cookie the fake native checks.
- In preview mode, `native.mutation()` accepts an Origin that is the
  request's own host (same-origin) as well as the configured
  `public_origin`, because every Vercel deployment gets a fresh URL.
  Preview holds only synthetic data, so this is confined to the
  sample workspace. Non-preview behaviour is unchanged.
- The sample data, fake native dispatcher and seed live in
  `services/bridge/priyo_bridge/preview.py`. The local preview script
  (`scripts/preview_workspace.py`) is a thin runner over the same
  module, so local and Vercel previews serve identical data.

## Required Vercel env vars (preview environment only)

| Name | Value |
| --- | --- |
| `BRIDGE_DATABASE_URL` | `sqlite:////tmp/priyo-preview.db` |
| `BRIDGE_WEBHOOK_SECRET` | random 64-hex (never commit or share the value) |
| `BRIDGE_OPERATOR_TOKEN` | random 64-hex (never commit or share the value) |
| `BRIDGE_PREVIEW` | `true` |
| `BRIDGE_PUBLIC_ORIGIN` | the stable dev-branch preview domain |

`BRIDGE_ZAMMAD_URL` is **not** needed in preview mode: the
in-process transport intercepts every native call, so the default
is never reached. Do not set these vars on the production
environment: `priyocx-one.vercel.app` is the production domain of
this project and serves the `main` branch; it is intentionally left
without them.

Note: `BRIDGE_PUBLIC_ORIGIN` is only a fallback. In preview mode
`mutation()` accepts any same-origin Origin, which is what actually
gates writes on Vercel (every deployment has its own URL). The value
set on 8 Dec 2026 (`https://priyo-cx-git-dev-meetsagorkhans-projects.vercel.app`)
is unverified: a fetch of that host returned 404 that day, so it may
not be a live branch alias. If it matters, confirm the branch alias
in the Vercel dashboard and update the var; nothing breaks while it
is wrong.

## What works on the Vercel preview

- Sign-in gate → "Open sample workspace" → seeded workspace as
  Nadia Rahman (sample supervisor): tickets 101–106, customers,
  knowledge, incidents, approvals, forms, guides, reviews, shifts,
  SLA policies, routing rules, macros, community, consents, time
  entries.
- `/priyo/cx/status` returns JSON with `preview: true`.
- Customer portal sample session as Nusrat Jahan.

## What does NOT work on the Vercel preview

- Real Zammad sign-in: there is no Zammad behind Vercel. Any real
  account sign-in returns 401.
- Live chat backend: the sample chat websocket is local-only; the
  chat panel has no live backend on Vercel.
- Persistence: the SQLite file lives in `/tmp` on a serverless
  instance, so data resets on redeploy and is not shared between
  instances. Treat the preview as a demo, not a shared workspace.
- Vercel SSO protection (if still enabled) blocks the team before
  the app loads; that is a separate access decision, not a code fix.

## Tests

`services/bridge/tests/test_preview_vercel.py` covers status,
agent/customer sample sessions, the 404 when preview is off,
cross-origin rejection, seed idempotence, and seeded records.
