# Zoho CRM functions from GitHub

The Deluge functions in `zoho/deluge/` are deployed to Zoho CRM by GitHub Actions.
**Edit them here, not in the Zoho editor.**

| Workflow | When | What it does |
|---|---|---|
| **Zoho functions deploy** (`zoho-functions-deploy.yml`) | Push to `main` that changes `zoho/deluge/*.dg`; or run by hand | Uploads the changed files to CRM and publishes them, then downloads them again to confirm. |
| **Zoho functions drift check** (`zoho-functions-drift.yml`) | Daily ~6-7am MT; or run by hand | Compares every function in CRM with `main`. If any were edited in the Zoho editor, opens a PR on branch `zoho-drift` with the live code. |

`zoho/functions.json` maps each repo file to its Zoho **API name**. A file that isn't listed there is never deployed.
The API name isn't always the name in the code's first line. For example, `create-almo-product.dg` declares `createalmoproduct`, but its API name is `create_almo_product`.

## Making a change

1. Edit the `.dg` file and merge it to `main`.
2. **Actions → Zoho functions deploy** runs on its own. A green run means the code is live.
3. If Zoho rejects the code (for example a syntax error), the run turns red with Zoho's message, and the live function is left unchanged.

**Adding a function:** create it once in Zoho so it has an API name, save its code here, add a line to `zoho/functions.json`, and push.

## Safety checks

- **Edits made in Zoho are never overwritten silently.** Before uploading, the live code is compared with every version of the file ever committed. If it matches none of them, someone edited the function in Zoho, so the deploy stops for that file. (A deploy that Zoho rejected doesn't block the next one.) To fix it, run the drift check, merge its PR, put your change on top, and push again. Or, if you really want the repo version, run the deploy by hand with **force**.
- **Running the deploy by hand** (Actions → Zoho functions deploy → Run workflow) is a **dry run by default**. Untick *Dry run* to upload. Leave *files* blank to check every mapped function; ones already live are skipped.
- **Emergency hot-fix in Zoho:** that's fine. The next drift check opens a PR so the fix gets saved here. Merge it before your next change to that function.
- Only whitespace differences are ignored: line endings, trailing spaces, and the space the Zoho editor adds after `try`.
- **Zoho reformats code when it saves it.** For example, it turns `a || (b && c)` into `a || b && c`, which means the same thing. After each upload, the deploy saves Zoho's version back to `main` in a commit from github-actions, so the repo always matches what is live. Pull before your next edit.

## One-time setup

### 1. Create a Zoho Self Client and refresh token

Sign in as a Zoho CRM administrator, because the functions API needs admin rights.

1. Go to https://api-console.zoho.com → **GET STARTED** (or **ADD CLIENT**) → **Self Client** → **CREATE NOW** → **OK**.
2. On the **Client Secret** tab, copy the **Client ID** and **Client Secret**.
3. On the **Generate Code** tab:
   - Scope: `ZohoCRM.settings.functions.ALL`
   - Time duration: 10 minutes
   - Description: `GitHub function deploy`
   - Click **CREATE**, pick the CRM organization if asked, and copy the code it shows.
4. Within 10 minutes, exchange the code for a refresh token. In PowerShell:

   ```powershell
   $r = Invoke-RestMethod -Method Post -Uri "https://accounts.zoho.com/oauth/v2/token" -Body @{ grant_type="authorization_code"; client_id="PASTE_CLIENT_ID"; client_secret="PASTE_CLIENT_SECRET"; code="PASTE_CODE" }; $r | Format-List
   ```

   The output must include `refresh_token`. If it only shows `error : invalid_code`, the code expired or was already used, so generate a new one. The refresh token doesn't expire. Treat it like a password.

If step 3 says the scope is invalid, use `ZohoCRM.settings.ALL` instead (broader, but it works).

### 2. Add the GitHub secrets

In GitHub, open `go-clear-vista/clearvista-product-catalog` → **Settings → Secrets and variables → Actions → New repository secret**, and add:

| Name | Value |
|---|---|
| `ZOHO_CLIENT_ID` | Client ID from step 1.2 |
| `ZOHO_CLIENT_SECRET` | Client Secret from step 1.2 |
| `ZOHO_REFRESH_TOKEN` | `refresh_token` from step 1.4 |

### 3. Let Actions open pull requests

Go to **Settings → Actions → General → Workflow permissions** and tick **Allow GitHub Actions to create and approve pull requests**. The drift check needs this.

If that box is greyed out or won't stay ticked, the organization blocks it. Turn it on first under **github.com/organizations/go-clear-vista/settings/actions → Workflow permissions**, then in the repo. Until then, the drift check still pushes its changes to the `zoho-drift` branch, but the run fails with "GitHub Actions is not permitted to create or approve pull requests". To open the PR yourself, use **Compare & pull request** on that branch.

### 4. Test

1. **Actions → Zoho functions drift check → Run workflow.** The summary shows each function as *matches* or *DIFFERS*. Anything that differs comes back as a PR.
2. **Actions → Zoho functions deploy → Run workflow** with *Dry run* ticked. Every function should say *already live*.

## Running it locally

```powershell
$env:ZOHO_CLIENT_ID="..."; $env:ZOHO_CLIENT_SECRET="..."; $env:ZOHO_REFRESH_TOKEN="..."
python zoho/deploy/zoho_functions.py check
python zoho/deploy/zoho_functions.py deploy zoho/deluge/create-almo-product.dg --base-ref HEAD --dry-run
```
