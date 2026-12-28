# Akash Fitness — Gym ERP & Supplement Store

A production-ready, client-handover-grade full-stack **Gym ERP & Supplement Store** built with **Python, Django 5.2, PostgreSQL (Supabase-ready), Tailwind CSS, and Flowbite**. Designed for **300–400+ active members** with indexed database queries, role-based access control (RBAC), atomic financial/inventory transactions, printable receipts, QR check-in, and zero spreadsheet dependencies.

---

## Key Features

- **Role-Based Access Control (`apps.accounts`)**: Admin / Gym Owner, Reception / Staff, and Member portal logins, password reset workflow, profile management, and staff account toggle.
- **Members & Membership Plans (`apps.members`)**: Collision-free `member_id` generation (`GYM-YYYY-0001`), emergency contact, plan assignment, computed status (`active`, `expiring_soon`, `expired`, `suspended`), indexed fast search/filter, CSV & Excel (`.xlsx`) exports, and printable QR ID cards.
- **Attendance Tracking (`apps.attendance`)**: Fast check-in/check-out terminal by Member ID, phone number, or QR payload (`GYMERP:<member_id>`), daily log with date selector, live duration calculation, and prominent visual alerts for expired/suspended members.
- **Fees & QR Renewal Workflow (`apps.billing`)**: Configurable real UPI QR image upload and UPI ID via **Gym & QR Settings** (`/settings/`) or `.env` (no hardcoded demo QR; shows a clear notice if unconfigured), manual UTR/reference & screenshot approval workflow (no automated payment webhooks), conditional unique UTR constraint, **admission fee logic** (New Admission = Plan + one-time ₹1,000 admission fee, e.g. Monthly ₹1,000 + ₹1,000 = ₹2,000; Renewals = Plan fee only), **atomic `transaction.atomic()` + `select_for_update()` expiry extension**, and itemized printable/PDF-ready receipts.
- **Supplement Store & Inventory (`apps.store`)**: Categories (`Protein`, `Creatine`, `Pre-Workout`, `Accessories`), optional variants/SKUs, image uploads via storage path/URL (never DB blobs), low-stock badges, `+/-` stock adjustment with immutable `StockMovement` audit log, member cart/checkout, **atomic stock deduction on order placement** with automatic rollback on insufficient stock, and **idempotent stock restoration on cancellation**.
- **Dashboard & Optional Automation (`apps.dashboard`)**: Executive KPI cards (active members, expiring soon, monthly revenue split, pending QR approvals, low-stock items), **Gym & QR Settings** (`/settings/`), a role-guarded **Website Content** editor (`/dashboard/website-content/`) for the sign-in showcase, daily CSV export, and optional token-authenticated JSON endpoints (`/api/summary/` and `/api/expiring/`) for external tools like n8n.

---

## Project Structure

```text
gym_erp/
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── config/
│   ├── settings.py          # Reads .env & DATABASE_URL (PostgreSQL/Supabase + SQLite fallback)
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── apps/
│   ├── accounts/            # Custom User (ADMIN, STAFF, MEMBER), auth, RBAC mixins/decorators
│   ├── members/             # MembershipPlan, Member, MemberSequence, CSV/XLSX export
│   ├── attendance/          # Attendance check-in/out desk, QR PNG endpoint
│   ├── billing/             # Payment, atomic approve/reject services, UPI QR & receipt views
│   ├── store/               # Category, Product, ProductVariant, StockMovement, Cart, Order
│   └── dashboard/           # Role-aware KPIs, GymSettings, automation JSON APIs
├── templates/               # Tailwind CSS + Flowbite CDN responsive templates (dark sidebar)
├── static/css/app.css       # Print stylesheet & subtle overrides
└── media/                   # Uploaded product images & payment screenshots (gitignored)
```

---

## 1. Local Setup (Quick Start)

```bash
cd gym_erp

# Create & activate virtual environment (already created if running from handover workspace)
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env and set a strong SECRET_KEY

# Run migrations (starts completely empty — no dummy/seed data)
python manage.py migrate

# Create the real Owner / Admin account
python manage.py createsuperuser

# Collect static assets
python manage.py collectstatic --noinput

# Start local dev server
python manage.py runserver
```

Visit `http://127.0.0.1:8000/`.

### Admin Account Setup
This project ships with **no pre-seeded accounts, fixtures, or dummy data**. The public login page does not display any credentials. Always create the owner account with:
```bash
python manage.py createsuperuser
```
After signing in, configure Akash Fitness branding, UPI ID, real QR image, and one-time admission fee under **Gym & QR Settings** (`/settings/`), then add membership plans (`/members/plans/`), store categories (via `/django-admin/store/category/`), and products (`/store/inventory/`).

---

## 2. Connecting to Supabase PostgreSQL

`config/settings.py` automatically uses PostgreSQL whenever `DATABASE_URL` is set, and falls back to local `db.sqlite3` only when `DATABASE_URL` is blank.

1. In your **Supabase Dashboard**, open **Project Settings → Database → Connection string**.
2. Copy the **Transaction Pooler** URI (port `6543`, recommended for cloud deployments) or **Session Pooler** URI (port `5432`).
3. Set these variables in your `.env` (or hosting provider's environment settings):

```env
DATABASE_URL=postgresql://postgres.<project-ref>:<DB-PASSWORD>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
DB_SSL_REQUIRE=True
DB_CONN_MAX_AGE=60
DB_DISABLE_SERVER_SIDE_CURSORS=True
```

4. Run migrations & create your production admin:

```bash
python manage.py migrate
python manage.py createsuperuser
```

---

## 3. Running Automated Tests

```bash
python manage.py test apps.billing apps.store apps.dashboard -v 2
```

Tests verify:
- Atomic QR renewal expiry calculation (expired starts from today; active extends from existing expiry without losing days).
- Prevention of double payment approval and duplicate active UTR references.
- Rejection leaves membership expiry untouched.
- Atomic supplement order placement deducts stock across simple products and variants and rolls back completely if any line item lacks stock.
- Order cancellation restores stock **exactly once** and logs `StockMovement` audit entries.
- Negative manual stock adjustment protection.
- RBAC boundaries across Admin, Staff, and Member views.
- Expired-member attendance alert and optional automation API token authentication.

---

## 4. Optional Automation Endpoints (n8n / Cron)

No external automation is required for the ERP to operate. If you later wish to connect **n8n** or a scheduled script (e.g., WhatsApp expiry reminders):

1. Set `AUTOMATION_API_KEY=<strong-random-token>` in `.env`.
2. Call with the `X-API-Key: <strong-random-token>` request header. Query-string API keys are not accepted:
   - `GET /api/summary/` — Daily KPI snapshot JSON.
   - `GET /api/expiring/?days=7` — List of members expiring in the next `N` days.

---

## 5. Production Deployment & Backups

### Recommended Production Settings
```env
DJANGO_ENV=production
DEBUG=False
SECRET_KEY=<generate-50+-random-chars>
ALLOWED_HOSTS=erp.yourgymdomain.com
CSRF_TRUSTED_ORIGINS=https://erp.yourgymdomain.com
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<server-only-service-role-key>
SUPABASE_STORAGE_BUCKET=gym-media
EMAIL_HOST=smtp.yourgymdomain.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_USE_SSL=False
EMAIL_HOST_USER=<smtp-user>
EMAIL_HOST_PASSWORD=<smtp-password>
DEFAULT_FROM_EMAIL=no-reply@yourgymdomain.com
# Leave EMAIL_BACKEND unset to select SMTP when EMAIL_HOST is set.
```
Run with Gunicorn:
```bash
gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
```
Set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_STORAGE_BUCKET` in Render. Create the named Supabase Storage bucket as private; the Django storage backend uploads and serves expiring signed URLs so payment screenshots are not publicly addressable. Production startup fails when these upload settings or `SECRET_KEY` are missing. Local development uses filesystem storage when Supabase credentials are absent.

### Database Backups
- **Supabase PostgreSQL:** Automated daily backups are built into Supabase Pro; for manual snapshots run:
  ```bash
  pg_dump "$DATABASE_URL" -Fc -f "backup_$(date +%Y%m%d).dump"
  ```
- **Local SQLite Dev:** Copy `db.sqlite3` and the `media/` directory.
- **CSV / Excel Exports:** Admins and Staff can download filtered member sheets directly from `/members/` and daily KPI CSVs from `/reports/daily.csv`.

---

## 6. Client Handover Checklist

- [ ] Replace `SECRET_KEY`, set `DEBUG=False`, configure `ALLOWED_HOSTS` & `CSRF_TRUSTED_ORIGINS`.
- [ ] Update gym branding in `.env` (`GYM_NAME`, `GYM_PHONE`, `GYM_EMAIL`, `GYM_ADDRESS`, `GYM_UPI_ID`, `GYM_UPI_NAME`, `CURRENCY_SYMBOL`).
- [ ] Configure SMTP environment variables (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` or `EMAIL_USE_SSL`, and `DEFAULT_FROM_EMAIL`) for password reset emails. Leave `EMAIL_BACKEND` unset to select SMTP when `EMAIL_HOST` is configured.
- [ ] Connect production `DATABASE_URL` (Supabase PostgreSQL) and run `python manage.py migrate`.
- [ ] Create real owner account via `createsuperuser` and flush any staging test data before launch.
- [ ] Configure branding, UPI ID, and real QR code image in `/settings/` (**Gym & QR Settings**).
- [ ] Verify automated backup schedule for both database and `media/` uploads.
- [ ] Create a private Supabase Storage bucket and set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_STORAGE_BUCKET` in the production environment.
- [ ] Populate `/dashboard/website-content/` with the actual gym owner, trainers, equipment, photos, and YouTube training videos.

---

## 7. Flushing / Resetting Existing Test Data

To wipe all test rows from an already-populated database and start fresh:

### Option A — Local SQLite
```bash
rm -f db.sqlite3
python manage.py migrate
python manage.py createsuperuser
```

### Option B — Supabase PostgreSQL (preserves schema & migrations)
```bash
python manage.py flush --no-input
python manage.py createsuperuser
```
Optionally remove any old test payment screenshots under `media/payment_screenshots/` while keeping `media/branding/akash_fitness_qr.jpg` (if you want to reuse the uploaded QR).
