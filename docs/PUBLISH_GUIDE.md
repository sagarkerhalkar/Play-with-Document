# Publish Sashova on the internet from your Windows PC

This guide puts the app online at your own web address (for example `https://sashova.com`). It uses
**Cloudflare Tunnel**, which is free, gives you HTTPS automatically, needs no router or port-forwarding changes,
and keeps your PC's real IP address hidden.

Sashova starts in **in-house mode** (`INHOUSE_MODE=true`): no sign-up, Premium or ads, and the admin report at
`/admin` shows who used which tool. Steps 6 and 7 (ads and payments) only apply if you set `INHOUSE_MODE=false`.

You need: the PC that runs the app, about ₹800–1,000 a year for a domain name, and about one hour.

---

## Step 1 — Install Sashova (one command)

Open **PowerShell as Administrator** (Start menu → type PowerShell → right-click → *Run as administrator*) and paste:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force; Invoke-WebRequest https://raw.githubusercontent.com/sagarkerhalkar/Play-with-Document/main/SETUP_SASHOVA.ps1 -UseBasicParsing -OutFile $env:TEMP\setup_sashova.ps1; & $env:TEMP\setup_sashova.ps1
```

The script:
1. stops the old app on port 3462 and removes the old startup task,
2. downloads Sashova from GitHub into `D:\sashova`,
3. installs it (`INSTALL_WINDOWS.bat`),
4. lists the old `D:\play_with_document_v4/v5/v6` folders and deletes them **only if you type `DELETE`**,
5. creates a startup task `Sashova_Autoboot` so it starts when you log in,
6. starts Sashova and opens <http://localhost:3462>.

To update later, run the same command again. Your `.env` settings and `data` folder are kept.

## Step 2 — Buy a domain and add it to Cloudflare

1. Create a free account at <https://dash.cloudflare.com>.
2. Buy a domain. The simplest way is in Cloudflare itself (*Domain Registration → Register Domains*).
   If you buy it elsewhere (GoDaddy, Hostinger, …), add it to Cloudflare (*Add a domain*, Free plan) and change the
   domain's **nameservers** at your registrar to the two Cloudflare nameservers it shows you.

## Step 3 — Create the tunnel

1. In Cloudflare open **Zero Trust → Networks → Tunnels → Create a tunnel** → choose **Cloudflared** → name it `studio`.
2. Choose **Windows**. Cloudflare shows a command like `cloudflared.exe service install eyJh...`.
   Install `cloudflared` on the PC (PowerShell as Administrator):
   ```powershell
   winget install --id Cloudflare.cloudflared
   ```
   then run the command Cloudflare showed you, in the same Administrator PowerShell. The tunnel now runs as a
   Windows service and starts automatically with the PC.
3. Back in Cloudflare, add a **Public hostname**: Subdomain empty (or `www`), Domain = your domain,
   Service = `HTTP`, URL = `localhost:3462`. Save.

## Step 4 — Switch the app to public mode

Open `D:\sashova\.env` in Notepad and set:

```ini
PUBLIC_BASE_URL=https://sashova.com
CONTACT_EMAIL=support@sashova.com
HOST=127.0.0.1
PUBLIC_MODE=true
TRUST_PROXY_HEADERS=true
# Cloudflare's free plan accepts at most 100 MB per upload
MAX_REQUEST_MB=95
FREE_MAX_FILE_MB=50
FREE_MAX_VIDEO_MB=95
PREMIUM_MAX_FILE_MB=95
PREMIUM_MAX_VIDEO_MB=95
INHOUSE_MAX_FILE_MB=95
INHOUSE_MAX_VIDEO_MB=95
```

Save, then restart the app (`STOP_PORT_3462.bat`, then `launch_studio.bat`). Open `https://sashova.com` from your phone
on mobile data to check that it works.

`HOST=127.0.0.1` means only the tunnel can reach the app, so it's no longer open to your network. If you still want to
use it at `http://156.156.40.51:3462` inside your office, keep `HOST=0.0.0.0`. Either way, remove the firewall rule
added during troubleshooting unless you need office access:

```powershell
Remove-NetFirewallRule -DisplayName "Sashova 3462"
```

## Step 5 — Keep it running

* **Power settings:** set *Sleep* to **Never** (Settings → System → Power).
* **Start after restart:** the setup script created the task `Sashova_Autoboot`, which starts Sashova when you log in.
  Turn on automatic sign-in for this PC, or log in after each restart. If App Hub also starts the old app, remove that
  entry or point it to `D:\sashova\launch_studio.bat`, so only one launcher runs.
* **Problems?** Check `logs\server.log` (errors from the app) and `logs\launcher_crash.log`.
* **Back up** `data\studio.db` (user accounts and payments) every week.

## Step 6 — Earn from ads (Google AdSense)

1. Go to <https://adsense.google.com>, sign up with your domain.
2. AdSense gives you a publisher ID like `ca-pub-1234567890123456`. Put it in `.env` as `ADSENSE_CLIENT=` and restart.
   The verification code and `ads.txt` are added automatically.
3. Wait for approval (days to a few weeks). The site already has About, Contact, Privacy, Terms, and a how-to section
   on every tool page, which AdSense looks for.
4. In AdSense → *Privacy & messaging*, create the **GDPR consent message** (required for visitors from Europe/UK).
5. After approval create three **Display ad units** (*Ads → By ad unit*), and copy their numbers into
   `ADSENSE_SLOT_TOP`, `ADSENSE_SLOT_SIDE` and `ADSENSE_SLOT_RESULT`. Restart.
   To preview the ad positions before approval, set `AD_PLACEHOLDERS=true` (then set it back to `false`).

Premium users never see ads.

## Step 7 — Take Premium payments (Razorpay)

1. Create an account at <https://razorpay.com> and complete KYC (PAN, bank account). Razorpay checks that your site has
   pricing, contact, terms, privacy and refund pages. They are at `/pricing`, `/contact`, `/terms`, `/privacy` and `/refund-policy`.
2. In Razorpay, switch to **Test mode**, open *Account & Settings → API keys*, generate keys and put them in `.env`:
   `RAZORPAY_KEY_ID=rzp_test_...` and `RAZORPAY_KEY_SECRET=...`. Restart.
3. *Account & Settings → Webhooks → Add*: URL `https://sashova.com/api/billing/webhook`, events **payment.captured** and
   **order.paid**, choose a secret and put the same secret in `RAZORPAY_WEBHOOK_SECRET`.
4. Test: sign up on your site, go to Pricing, pay with a Razorpay test card. Your account should show Premium.
5. When it works, generate **Live** keys, replace the test keys in `.env`, restart.

Prices are set by `PREMIUM_MONTHLY_INR` and `PREMIUM_YEARLY_INR`.

## Admin commands

Run in the app folder (`cd /d D:\sashova`):

```bat
.venv\Scripts\python.exe manage.py stats
.venv\Scripts\python.exe manage.py users
.venv\Scripts\python.exe manage.py grant-premium someone@example.com 30
.venv\Scripts\python.exe manage.py reset-password someone@example.com
```

## Optional engines

Some tools need extra free programs on the PC. If one is missing, that tool page shows a notice.

* **OCR PDF:** install Tesseract OCR (add it to PATH; add Hindi/Marathi language data if you want those).
* **PDF to PDF/A:** install Ghostscript.
* **Office to PDF:** Microsoft Office (already preferred) or LibreOffice.
