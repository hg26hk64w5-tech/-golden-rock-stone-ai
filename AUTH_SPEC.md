# Login and roles — spec (8 Dec 2026, app 1.7.0 on gres-2.93-integration)

## Why
The platform had no authentication on any page or endpoint. Anyone with the URL could run
plans, upload client drawings, download DXFs and see approvals. The GRES approval endpoint
was protected only by one shared key, so an approval could not be tied to a real person.

## Scope (this change)
- Email + password login, one session cookie, logout.
- Three roles:
  | Role | Can |
  |---|---|
  | `engineer` | use the whole workspace: plans, shop drawings, overlays, uploads, GRES generation |
  | `reviewer` | everything an engineer can, plus create and revoke GRES approvals |
  | `admin` | everything, plus add users, change roles, reset passwords, disable users |
- Every page and endpoint needs a logged-in user, except `/health` (Railway health check),
  `/login`, `/logout`.
- GRES approvals record the **logged-in reviewer** as the actor (`Name <email>`) — no longer a
  free-text field the caller types, and no longer a shared key. Same for `revoked_by`.
- Admin page at `/admin/users` to manage users.
- **AutoCAD access key** per user, created on `/account`, for the GoldenRockBridge add-in
  (`GRLOGIN`). Sent as `Authorization: Bearer grk_…`; acts as that user with that role; stored
  as a SHA-256 hash; shown once; a new key replaces the old one; revocable. A key can never
  manage users or keys (those need a browser session).
- **Per-user project data**: `/api/cladding/last-plan` and the uploaded-drawings register
  (`/api/project/external-stone`) are kept per user. Before 1.7.0 each was one global value,
  so anyone could read the last client drawings or plan someone else worked on.
- GRES: any signed-in user can generate and download; only reviewer/admin can approve or
  revoke, and the approval records the signed-in reviewer.

## Out of scope (later)
SSO / Microsoft login, 2FA, password-reset by email, per-project permissions, audit log UI.

## Design
- **Users** in `data/users.json` (same folder as the approval store; never in git).
  Passwords hashed with `hashlib.scrypt` (stdlib, salted, n=2**14 r=8 p=1). No new dependency.
- **Sessions**: signed cookie `gr_session` = `user_id|issued_at|HMAC-SHA256`, signed with
  `GR_SECRET_KEY`. HttpOnly, SameSite=Lax, Secure when served over HTTPS, 12-hour lifetime.
  Disabling a user or changing their password ends their existing sessions
  (session is checked against the user's `session_epoch`).
- **CSRF**: SameSite=Lax cookie, plus state-changing requests whose `Origin` header names
  another site are refused (403).
- **Brute force** (failures within 15 minutes, address from Railway's `X-Real-IP`):
  5 for one email from one address → that email is locked for that address; 20 from one
  address for any emails → that address is locked; 50 for one email from any addresses →
  that email is locked everywhere. A lock lasts 15 minutes. So a stranger can't lock a
  colleague out by typing their email five times, and one address can't spray guesses.
  A successful login clears its email's counts, not the address's.
- Unauthenticated: browser page requests → redirect to `/login?next=…`; API calls → 401 JSON.
  Wrong role → 403.
- `next` only accepts same-site paths (starting with a single `/`), so login can't be used
  to redirect people to another site.

## Deployment (Railway) — set BEFORE pushing
| Variable | Value |
|---|---|
| `GR_SECRET_KEY` | long random string (keeps people logged in across restarts) |
| `GR_ADMIN_EMAIL` | first admin's email |
| `GR_ADMIN_PASSWORD` | first admin's password (12+ characters) |
| `GR_ADMIN_NAME` | optional, first admin's display name |

The first admin is created only when `data/users.json` has no users yet.
`GRES_APPROVAL_KEY` is no longer used.

**Railway storage:** `data/` must be on a Railway Volume (mounted at `/app/data`), otherwise
users and approvals are lost on every redeploy. This was already true for approvals.

## Acceptance tests (test_auth.py)
1. Every protected page redirects to /login; every protected API returns 401 without login.
2. /health, /login work without login.
3. Correct password → session → workspace and API work; wrong password → refused.
4. Logout ends the session.
5. Tampered or expired cookie → treated as logged out.
6. Disabled user / changed password → old session stops working.
7. Lockout after 5 failures.
8. Engineer cannot approve (403); reviewer can; approval actor = logged-in reviewer.
9. Only admin can list/create/update users.
10. Cross-site POST (foreign Origin) → 403.
11. `next=//evil.com` and `next=https://evil.com` → redirect to `/` instead.
12. Passwords are never stored or returned in plain text.
13. First admin bootstraps from env only when there are no users.

## Acceptance tests (test_bridge_access.py)
K1 key shown once, then only its prefix; /account offers it. K2 key works like a login;
wrong/malformed → 401. K3 even an admin key cannot manage users or keys (403). K4 new key
replaces old; delete revokes. K5 disabled user's key fails. K6 key never stored in plain text.
L1 each user pulls only their own last plan (plan and export-dxf both update it).
L2 one user's uploaded drawings are not shown to another. G1 reviewer approves, engineer
generates and downloads, anonymous gets 401.
