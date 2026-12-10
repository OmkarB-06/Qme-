# Question Me (Q me)

Question Me — short name **Q me** — is a Flask web application for aptitude, logical-reasoning and
programming practice: progressive timed levels, mock tests, notifications, parental consent for
students under 18, and a full administrator area (members, roles, levels, question bank, mock tests,
reports, Excel exports and analytics).

This project is the upgrade of the earlier **ClimbIQ** project. Existing users, progress, feedback,
admin accounts and content are migrated automatically on first start (see *Upgrading from ClimbIQ*).

---------------------------------------------------------------------------------------------------

## 1. Quick start

Requirements: **Python 3.10+** (3.12 tested). Node.js is only needed if you rebuild the question seeds.

```bash
# 1. create an isolated environment and install dependencies
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. configure (see section 2). For a local trial this is enough:
export APP_ENV=development
export MAIL_BACKEND=file            # writes e-mails to data/dev_outbox/ instead of sending (development only)

# 3. create the Super Admin (hidden password prompt)
python manage.py create-superadmin --email you@example.com --name "Your Name"

# 4. run
python app.py                       # http://127.0.0.1:5000
```

* Students: <http://127.0.0.1:5000/signup> · Administrators: <http://127.0.0.1:5000/admin/login>
* **About** and **Help** are public: `/about`, `/help`.
* On first start the app creates `data/users.json` (the database), runs migrations and seeds the
  question bank and levels 1–100. No separate database server is needed.

Windows PowerShell equivalents: `$env:APP_ENV="development"`, `$env:MAIL_BACKEND="file"`.

---------------------------------------------------------------------------------------------------

## 2. Configuration (environment variables)

All secrets come from the environment — nothing is hard-coded. Copy `.env.example` to `.env`, fill it in
(never commit it) and load it into the environment, e.g. `set -a; source .env; set +a`.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `production` enforces `SECRET_KEY`, secure cookies, HSTS and disables the file mail backend |
| `SECRET_KEY` | *(dev: auto-generated and stored in `data/.secret_key`)* | **Required in production**, ≥32 chars. `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATA_DIR` | `./data` | Folder holding `users.json`, backups, dev outbox |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:5000` | Used to build links in parental-consent e-mails — set it to your real HTTPS address |
| `COOKIE_SECURE` | on in production | Marks the session cookie `Secure` (needs HTTPS) |
| `MAIL_BACKEND` | `smtp` | `smtp`, `file` (development/tests only) or `disabled` |
| `MAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | — / 587 | SMTP settings |
| `SMTP_USE_TLS` / `SMTP_USE_SSL` | 1 / 0 | STARTTLS (port 587) or implicit TLS (port 465) |
| `CONSENT_WINDOW_DAYS` | 7 | How long a guardian has to respond before the request expires |
| `REQUIRE_ADMIN_REVIEW_FOR_MINORS` | 0 | `1` = after the guardian consents, an administrator must also approve the account |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | unset | On start-up, creates this Super Admin **in the database with a salted hash** if it does not exist yet. The plain password is never stored or compared at login |
| `ADMIN_UPDATE_PASSWORD` | 0 | `1` = replace the stored hash with the current `ADMIN_PASSWORD` at start-up (use once to reset, then set back to 0) |

Fixed policy values (required by the specification, in `backend/config.py`): OTP length 6 digits,
expiry **5 minutes**, resend after **60 seconds**, **5** attempts, single use.

---------------------------------------------------------------------------------------------------

## 3. Database and migrations

The project keeps its original technology: one JSON document, `data/users.json`, so it runs with no
database installation. Safeguards added in this version:

* **Versioned migrations** (`backend/migrations.py`, schema version 6) run automatically at start-up.
  Before the first migration a backup `users.json.bak-v<old>-<timestamp>` is written next to the file.
* **Non-destructive**: migrations only add or normalise data. Users, question records, attempts,
  progress, feedback, reasons, profiles, notifications and admin content are preserved; legacy records
  are kept in place *and* carried into the new structures.
* **Atomic writes** (temp file + fsync + replace) and **transactions** (`db.transaction()`): a failing
  operation changes nothing. A corrupted file is preserved as `users.json.corrupt` and the app refuses
  to start — it never silently replaces your data with an empty database.
* Inspect/apply migrations manually: `python manage.py migrate`.

### Upgrading from ClimbIQ
1. Stop the old app and back up its `data/` folder.
2. Copy your existing `data/users.json` into this project's `data/` folder (or set `DATA_DIR`).
3. Start the app once. Migrations run, a backup is created, and:
   * every existing learner gets a unique `username` (from the e-mail name) and keeps their password
     hash, progress, feedback and history — they can still sign in with their e-mail and password and
     see "Welcome back";
   * levels 1–100 are created as **Published** (they were already visible) with the new 15/15 and 30/30 rules;
   * old admin accounts are mapped: `admin → Manager`, `analyst`/`support → Limited Access Admin`, each with explicit permissions;
   * old free-text questions and "tests" become *Needs review* questions and *Draft/Published* mock tests; old announcements become notifications.

---------------------------------------------------------------------------------------------------

## 4. Administrator accounts and roles

There is **no public admin registration**.

**Create the first Super Admin securely**

```bash
python manage.py create-superadmin --email you@example.com --name "Your Name"   # prompts for the password
python manage.py list-admins
python manage.py reset-admin-password --email you@example.com
```
For automation set `QME_ADMIN_PASSWORD` instead of typing it. Or simply set `ADMIN_EMAIL` and
`ADMIN_PASSWORD` in the environment: the app saves that admin to the database (hashed) when it starts.
After that the admin signs in with the database hash and can change the password in *My Profile*.

**Roles** (enforced on the server for every request, not just hidden in the UI)

| Role | Access |
|---|---|
| Super Admin | Everything, including *Admin Members* (create/edit/remove admins, roles, permissions) |
| Manager | Only the permissions a Super Admin ticked for them |
| Limited Access Admin | Only the permissions explicitly assigned (default: overview only) |

Permissions: overview, view members, manage members (suspend / consent review), add users, levels,
question bank, mock tests, notifications, feedback, reports, analytics, activity log. `admins.manage`
can never be granted to anyone but a Super Admin. Role/permission/password changes end that admin's
open sessions immediately. The last Super Admin cannot be removed, demoted or deactivated. Important
changes are written to the **Activity log**.

---------------------------------------------------------------------------------------------------

## 5. Parental verification and consent (students under 18)

Flow: the student registers with date of birth and the guardian's name, relationship and e-mail →
the account is created **inactive** → the guardian gets an e-mail with a secure link and a 6-digit
code → on the page they enter the code, read the privacy information and **explicitly give or decline
consent** → only then is the account activated (and optionally reviewed by an admin).

* Codes: 6 digits, stored **only as HMAC hashes**, 5-minute expiry, single use, 5 attempts, resend
  after 60 s (a new code invalidates the old code *and* the old link), rate limits on every endpoint.
* Declined or expired (default 7 days) → the account stays inactive. The student's *waiting* page lets
  them resend, **correct the guardian e-mail** (needs their password) or request a new verification
  after expiry. Admins can reopen declined/expired requests.
* **Withdrawal**: after consent the guardian gets a link to withdraw; it requires a fresh e-mail code.
  Withdrawal deactivates the account at once (open sessions end) and flags it for data review/erasure.
* The guardian is **not** asked to verify again at each student login.
* Codes are never written to logs or sent to the browser.
* Every step is recorded (status, timestamps, consent-text version) and visible to authorised admins.

### E-mail provider setup
Any SMTP service works. Example values:

| Provider | `SMTP_HOST` | `SMTP_PORT` | TLS |
|---|---|---|---|
| Generic / Brevo / Mailgun / SES / SendGrid | the host from the provider dashboard | 587 | `SMTP_USE_TLS=1` |
| Gmail / Google Workspace | `smtp.gmail.com` (use an *app password*) | 587 | `SMTP_USE_TLS=1` |
| Implicit TLS | provider host | 465 | `SMTP_USE_SSL=1`, `SMTP_USE_TLS=0` |

Set `MAIL_FROM` to an address your provider has verified, then test:
`python manage.py send-test-mail --to you@example.com`. If e-mail is not configured, registration of
students under 18 is refused with a clear message (adults are unaffected).

### ⚠ Legal compliance — read this
An e-mail code proves **access to an inbox**. It does **not** prove that the person is an adult or the
student's legal parent/guardian. This software implements a consent *process*; it has **not** been
reviewed by a lawyer and nothing here claims compliance with India's Digital Personal Data Protection
Act, 2023 or its Rules (which require *verifiable* parental consent for children). Before real use:
have the consent text (`templates/privacy.html`, `static/js/consent.js`) and process reviewed by
qualified counsel; consider `REQUIRE_ADMIN_REVIEW_FOR_MINORS=1` and an offline identity/relationship
check; define retention and erasure procedures (withdrawal only *flags* data for erasure); and
publish your own privacy policy. The consent text carries a version (`CONSENT_TEXT_VERSION`) that is
stored with each consent so wording changes can be tracked.

---------------------------------------------------------------------------------------------------

## 6. Levels, tests and the question bank

* **Rules** — levels **1–10: 15 questions / 15 minutes**; level **11 onward: 30 questions / 30 minutes**.
  Enforced by the server-side engine (selection, timer deadline, scoring, results, history), not just
  labels. Administrators may override an individual level; "Apply standard rule" restores the defaults.
* **Server-side engine** — questions are drawn and **shuffled for every new attempt**; the order is
  stored with the attempt, so **resuming** restores the same order, answers and position. The browser
  never receives the correct answers until the test is submitted. The timer deadline is held by the
  server (an expired attempt is auto-submitted). Scoring uses the stored order, so shuffling never
  affects accuracy. Existing attempts keep the settings they started with when an admin edits a level.
* **Unlocking** — a level unlocks when the previous *published* level is passed (pass mark 40% by default, configurable).
* **Level status** — *Draft* (new levels default to this), *Published*, *Unpublished*. Only Published
  levels are visible to students; admins see all. Publishing is blocked if the level cannot supply enough questions.
* **Mock tests** — admins create tests (name, description, duration, question count, marks, negative
  marking, difficulty, categories, target courses/categories, availability window). Publishing or
  changing an important setting notifies **only relevant students**, once (de-duplicated by content fingerprint).
* **Notifications** — one shared store; students see read/unread in *Progress → Notifications*; admins
  see recipients and read counts live in *Notifications*.
* **Question bank** — 285 curated questions from the original project (kept unchanged) plus 165
  supplementary questions so levels 11–20 have the 30 questions they now need (level 17 previously had none).
  Supplementary answers were produced by computation or by *executing* the code (Python, Node.js,
  SQLite) — see `tools/build_seed.py`. Levels 1–20 use their own questions; **levels 21–100 reuse the
  hard-tier pool** (as the original project did) because no dedicated questions exist for them yet.
* **Import / PDF** — *Admin → Question Bank*: download the **Question Bank Demo PDF** (20 sample
  questions + instructions, `static/downloads/Question_Bank_Demo.pdf`), download the CSV template, and
  import CSV/XLSX (with a "check only" mode, row-by-row errors, duplicate detection). The demo
  questions are also in `static/downloads/Question_Bank_Demo.csv`.

---------------------------------------------------------------------------------------------------

## 7. Reports, exports and analytics

* **Reports & Export** replaces the old Learner / Test Attempt / Level Clear / Questions cards: eight
  report types (learners, attempts, level completion, question bank, student progress, test
  performance, course & institute, feedback) with filters (date range, course, institute, level, test,
  student, status…). The preview and the **.xlsx export use the same code and filters**.
* **Member Management** and **Feedback** have their own Excel exports. Exports never include passwords,
  hashes or dates of birth (only an age group).
* **Analytics** — KPI cards and charts (registrations, activity, course/institute distribution, level
  completion, performance, results/grades, star ratings) computed from stored records with filters;
  empty states are shown when there is no data. "Active students" = signed in or took a test within the
  selected range (default: the last 30 days).

---------------------------------------------------------------------------------------------------

## 8. Security summary

Password hashing (scrypt) · 10–128 character passwords with a common-password check · CSRF token on every
state-changing request · HttpOnly + SameSite=Lax session cookie (browser-session lifetime; `Secure` in
production) · server-side authorisation and RBAC · failed-login rate limiting · strict Content-Security-Policy
(no inline scripts), `X-Frame-Options`, `nosniff`, HSTS in production · all user data escaped in the UI
(verified with an HTML payload in a browser) · generic error pages (no stack traces) · uploads limited to
1 MB `.csv/.xlsx` · no secrets in the repository · open-redirect protection · answers never sent before submission.

Production checklist: `APP_ENV=production`, a real `SECRET_KEY`, HTTPS in front (nginx/Caddy) with
`PUBLIC_BASE_URL=https://…`, **one** worker process
(`gunicorn -w 1 --threads 4 "app:app"`, see limitations), regular backups of `data/`, and never `FLASK_DEBUG=1`.

---------------------------------------------------------------------------------------------------

## 9. Testing

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```
**74 automated tests pass** on the final code (authentication & sessions, CSRF, rate limiting, public
pages, branding, parental-consent flows incl. wrong/expired OTP, resend cooldown, attempt limit, grant,
decline, withdrawal and activation, level rules, shuffling, resume, scoring, timer, unlocking, answer
secrecy, level management, question import/PDF, mock tests, notifications and their de-duplication,
role-based access, reports/Excel exports vs filters, analytics, and migration/data preservation from a
legacy data file).

Additionally performed by hand with a scripted headless **Chromium** (Playwright): adult and under-18
registration through the real forms, guardian verification/consent page, student activation and
"Hello, welcome / Welcome back" messages, taking a level with refresh-resume, result page, Progress page
and Notifications panel (read/unread), admin sections and forms, and layouts at 1366 px, 820 px and
375/390 px widths (no horizontal overflow, no console errors). The SMTP sender was tested against a local
test SMTP server.

**Not tested:** browsers other than Chromium; a real e-mail provider (STARTTLS/authentication paths);
HTTPS/`Secure`-cookie behaviour behind a real proxy; load/concurrency testing.

---------------------------------------------------------------------------------------------------

## 10. Known limitations

* **Single-process data store.** The JSON file and the in-memory rate limiter are per process — run one
  worker. The file is fully re-read after each write; with many thousands of stored attempts (each
  keeps an answer-review snapshot) requests get slower. For larger deployments move to a real
  database (the access layer is isolated in `backend/db.py`).
* Rate limits reset when the process restarts. Login limits count failed attempts only.
* Levels 21–100 share one question pool (see section 6); add questions with the importer.
* Older free-text admin questions have no answer options, so they are imported as *Needs review* and inactive until edited.
* Withdrawal of parental consent deactivates the account and flags it; there is no automatic hard-delete.
* No "forgot password" e-mail flow yet (the original project had none). An admin can reset passwords for admin accounts via `manage.py`; student password reset is not implemented.
* The consent process is **not** legally reviewed (section 5).

---------------------------------------------------------------------------------------------------

## 11. Project layout

```
app.py                  entry point (python app.py / gunicorn app:app)
manage.py               admin CLI (create-superadmin, reset-admin-password, list-admins, migrate, send-test-mail)
backend/                application code
  app.py                app factory: security headers, CSRF, error handling
  config.py security.py db.py migrations.py mailer.py
  engine.py levels.py consent.py notify.py permissions.py reports.py options.py web.py
  routes_public.py routes_auth.py routes_student.py routes_admin.py
  seed/                 question seeds (bundled + supplementary)
templates/              Jinja templates (base_*.html + one per page)
static/css/qme.css      the design system (five-colour palette)
static/js/              page scripts (no inline JavaScript)
static/downloads/       Question_Bank_Demo.pdf / .csv
tools/                  build_seed.py, build_demo_pdf.py, legacy_question_data.js (seed source)
tests/                  pytest suite
data/                   runtime data (git-ignored; .gitkeep only)
```

### What changed from ClimbIQ
* **Removed** (replaced): `static/css/{about,about1,admin,auth,feedback,help,help1,home,progress,style}.css`,
  the old per-page scripts, `static/js/question_data.js` (it exposed every correct answer to the browser —
  the questions now live in the server database), `templates/about1.html`, `templates/help1.html`
  (`/about1` and `/help1` redirect to `/about` and `/help`), and the obsolete notes `IMPLEMENTATION_CHECKLIST.md`, `PROJECT_UPDATE_NOTES.md`.
* **Preserved**: all data (migrated), URLs such as `/login`, `/signup`, `/trail`, `/test`, `/result`, `/progress`, `/calendar`, `/feedback`, `/reasons`, `/dashboard`, `/admin`.
* The browser no longer posts progress: the server records it when a test is submitted (`POST /api/progress` was removed).

## 12. Branding
Full name **Question Me**; short name **Q me**. Palette: `#9381FF`, `#B8B8FF`, `#F8F7FF`, `#FFEEDD`,
`#FFD8BE`. Because none of the five reaches WCAG AA as small body text on a light page, text uses a dark
shade of the primary hue (`#1F1A47`, plus `#5E5A8A`/`#5A45D6` for secondary text and links); all text pairs used are ≥ 4.5:1.
