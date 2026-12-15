# Sashova

Free online tools for PDFs, documents, images and video: merge, split, compress, convert (PDF ↔ Word, Excel,
PowerPoint, JPG), edit, sign, protect/unlock, OCR and video compression. Everything is processed on your own
Windows server; files are deleted automatically.

Version 9 turns the local app into a public website:

* **New interface:** a home page with every tool, plus a separate page for each tool (good for Google search),
  with a simple flow: select files → options → download.
* **In-house mode (default):** no sign-up, Premium or ads, and no upload limits. Each person is asked their name once.
* **Admin activity report:** open `/admin` to see who used which tool, when, on which files, and whether it worked.
  Create the admin password the first time by opening <http://localhost:3462/admin> on the server PC.
* **Public mode (optional):** set `INHOUSE_MODE=false` for sign-up, a Premium plan through Razorpay and AdSense ads.
* **Ads:** Google AdSense slots on free pages, hidden for Premium users.
* **Public-site safety:** per-plan upload limits, rate limits, files visible only to the browser that uploaded them,
  automatic deletion, Office macros disabled, web-address fetching disabled in public mode.
* **Stable launcher:** never kills a busy server, never starts a second copy, logs errors to `logs\server.log`.

## Run on Windows

Easiest: run `SETUP_SASHOVA.ps1` (see step 1 of the guide). It installs into `D:\sashova`, sets up start-on-login and opens the app.

Manual:

```bat
cd /d D:\sashova
INSTALL_WINDOWS.bat
launch_studio.bat
```

Open <http://localhost:3462>. Settings live in `.env` (created from `.env.example`).

To put it on the internet with your own domain, follow **[docs/PUBLISH_GUIDE.md](docs/PUBLISH_GUIDE.md)**.

## Files

| File | What it does |
| --- | --- |
| `server.py` | Web server, all tool endpoints, job queue, limits, accounts and payment endpoints |
| `pdf_engine.py`, `app_services.py` | PDF, Office, image and video processing |
| `web.py` | Page rendering (home, tool pages, pricing, account, legal pages, sitemap, ads.txt) |
| `accounts.py` | Users, login sessions, Premium and Razorpay (SQLite in `data\studio.db`) |
| `activity.py`, `admin.py` | Activity log and the password-protected admin report at `/admin` |
| `site_config.py` | Reads settings from `.env` |
| `static/` | Stylesheet, scripts, tool catalog (`tools.json`), editor markup |
| `tools_src/build_catalog.py` | Edit tool names, texts and options here, then run it to rebuild `static/tools.json` |
| `manage.py` | Admin commands: stats, users, grant Premium, reset password |

## Tests

```bat
.venv\Scripts\python.exe -m unittest discover -s tests
```
