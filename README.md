# MoneyKonnect brokerage rate tracker

Month-on-month trail brokerage rates for every AMC, same scheme vs same scheme, with absolute (pp) and % change.
New structures come from the Gmail label **BKG STRUCTURE**: press **Sync from Gmail**, check what was read, save.

* Sign-in: Google, limited to `@moneykonnect.in`.
* Gmail: read-only, using the `info@moneykonnect.in` mailbox (connected once by that account).
* PDF reading: free code readers per AMC (`api/_parser.py`, table `CFG`). No AI or paid API.
* Storage: Upstash Redis (free tier) from the Vercel Marketplace.
* Baseline Apr–Dec 2026 data: `api/_baseline.json` (served only to signed-in users).

## One-time setup

### 1. Google Cloud (about 10 minutes, as a Workspace admin)
1. Go to https://console.cloud.google.com, create a project "Brokerage tracker".
2. APIs & Services → Library → enable **Gmail API**.
3. OAuth consent screen → User type **Internal** → app name "Brokerage tracker" → add scopes `openid`, `email`, `https://www.googleapis.com/auth/gmail.readonly`.
4. Credentials → Create credentials → **OAuth client ID** → Web application.
   * Authorized redirect URI: `https://<your-vercel-domain>/api/callback`
5. Copy the Client ID and Client secret.

### 2. Vercel
1. New Project → import this GitHub repo → Framework preset **Other** → Deploy.
2. Storage / Marketplace → add **Upstash for Redis** (free) and connect it to the project (this sets `KV_REST_API_URL` and `KV_REST_API_TOKEN`).
3. Settings → Environment Variables:

| Name | Value |
|---|---|
| `GOOGLE_CLIENT_ID` | from step 1 |
| `GOOGLE_CLIENT_SECRET` | from step 1 |
| `SESSION_SECRET` | any long random text (40+ characters) |
| `BASE_URL` | `https://<your-vercel-domain>` |
| `ALLOWED_DOMAIN` | `moneykonnect.in` |
| `GMAIL_ACCOUNT` | `info@moneykonnect.in` |
| `PDF_PASSWORDS` | firm PAN in capitals (for Axis / UTI / BOI locked PDFs); add more, comma-separated |

4. Redeploy.

### 3. First use
1. Open the site as **info@moneykonnect.in**, sign in, click **Connect Gmail** (top right) and allow read-only access.
2. Anyone else at @moneykonnect.in can now sign in and press **Sync from Gmail**.

## When an AMC changes its PDF layout
The review screen will show missing or odd numbers. Correct them by hand and save, then fix that AMC's entry in `CFG` (`api/_parser.py`): `(brand pattern, 1st-yr column index, 2nd-yr column index, scale)` counted among the numbers after the scheme name. `scale` 0.01 turns bps into %.

## Rules used
* Base trail excluding GST. 1st yr vs 1st yr, 2nd yr vs 2nd yr. One rate for years 1–3 → same in both columns.
* Quarterly / until-revised rates are carried forward month to month; two structures in a month → the later wins.
* Overdue: monthly AMCs by the 7th, quarterly by the 15th of the quarter's first month.
