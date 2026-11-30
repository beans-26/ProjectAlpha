# Hotdog ni Besh — POS System

A full-stack Point of Sale (POS) and Order Queue web application built with **React (Vite)** and **Django REST Framework**, backed by **MongoDB Atlas** and deployed on **Vercel**.

---

## Features

- **Role-Based Access Control** — Admin and Cashier roles with JWT authentication (`HttpOnly` cookies).
- **Orders (New Sale)** — Fast POS register with product variant selection, quantity controls, customer name capture, and Cash / Card / E-Wallet checkout in **PHP (₱)**.
- **Order Queue** — Real-time kitchen and serving workflow (`Preparing` → `Served`) with a pending count indicator and automatic screen notifications.
- **Receipts & Transaction History** — Printable/reviewable receipts with **Check Queue** and **Start New Order** actions, plus searchable transaction history filtered by date and payment method.
- **Product Management (Admin)** — Create, edit, upload product images, configure variants, and toggle product availability (`Available` / `Unavailable`).
- **Dashboard & Sales Reports (Admin)** — Daily/weekly/monthly revenue analytics, best-selling products, and exportable **PDF** / **Excel (.xlsx)** sales reports.
- **User Management (Admin)** — Create and enable/disable cashier accounts.

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | React 18, Vite, CSS (Light theme, responsive for desktop, iPad, and mobile) |
| **Backend** | Django, Django REST Framework |
| **Authentication** | Simple JWT (`HttpOnly` cookie-based) |
| **Database** | MongoDB Atlas (system of record) + per-instance SQLite cache |
| **Media** | Product images stored in MongoDB Atlas (`media` collection) |
| **Deployment** | Vercel (Multi-service: React SPA + Django Serverless API) |

---

## Getting Started (Local Development)

### Prerequisites

- Python 3.12+
- Node.js 18+

### 1. Backend Setup

```bash
cd backend
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

The API runs at `http://127.0.0.1:8000/api/` (Django Admin is available at `/django-admin/`).

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

The Vite dev server runs at `http://localhost:5173/` and proxies `/api` and `/media` requests to Django.

By default, local dev uses `backend/db.sqlite3` and **does not touch MongoDB Atlas**. To run locally against Atlas, like production, set `MONGO_SYNC=1`. The cache then goes in `backend/mongo_cache.sqlite3`, which is rebuilt from Atlas on startup. Be careful: you are then working on live data.

---

## How data is stored (MongoDB Atlas)

Vercel runs the backend on several short-lived serverless instances with no shared disk. **MongoDB Atlas is the only persistent store.** Each instance's SQLite file in `/tmp` is just a cache (see `backend/sales/mongo.py`):

| When | What happens |
| --- | --- |
| Instance starts | Migrates its empty SQLite cache and loads everything from Atlas. If Atlas has no users at all, it creates the default `admin`/`cashier` accounts. Existing accounts are never modified. |
| Each API request | Pulls documents whose `updated_at` changed since the last pull (at most once per second), so changes made on other instances appear within about a second. |
| Each write | Pushed to Atlas inside the request transaction. If Atlas rejects it, the API returns **503** and the local change is rolled back. Nothing is saved on only one instance. |
| New records | Get their id from an atomic counter in Atlas (`counters` collection), so an id refers to the same order or product on every instance. |
| Image uploads | Stored in the Atlas `media` collection and served from `/media/...`. |

### Required Vercel environment variables

| Variable | Purpose |
| --- | --- |
| `MONGODB_URI` | Atlas connection string (required) |
| `MONGODB_DB_NAME` | Database name |
| `DJANGO_SECRET_KEY` | Signs login tokens. **Required.** Generate with `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DEFAULT_ADMIN_PASSWORD` / `DEFAULT_CASHIER_PASSWORD` | Optional initial passwords, only used when Atlas has no users |

---

## Security

- **Account lockout:** 5 wrong passwords lock that username for 15 minutes on every server instance (state kept in Atlas, auto-expiring).
- **Weak passwords:** logging in with a weak or default password (e.g. `admin`/`admin`) opens a "Change your password" screen; the server blocks every other action until it is changed.
- **Logout everywhere:** signed-out and rotated refresh tokens are recorded in Atlas, so they stop working on all instances.
- **No double charges:** each checkout sends an `Idempotency-Key`; a retry after a dropped connection returns the original order instead of creating a second one.
- **Uploads:** max 5 MB, re-encoded to a compact WebP (max 800 px), so only real image data is stored.
- **Production:** HTTPS/HSTS, a content-security policy (`vercel.json`), per-user rate limits, and no `/django-admin/`.

## Maintenance commands

| Command | What it does |
| --- | --- |
| `python manage.py migrate` | Apply database changes locally (Vercel does this automatically). |
| `python manage.py changepassword <username>` | Set a local account's password. |
| `python manage.py seed_default_users` | Create `admin`/`cashier` if missing (`--reset-passwords` resets them to the defaults). |
| `python manage.py compact_atlas` | Preview converting old orders in Atlas to the compact format; add `--apply` **only after** deploying the new code. |
| `pip install -r requirements-dev.txt && python manage.py test` | Run the backend tests. |

---

## Project Structure

```text
ProjectAlpha/
├── backend/
│   ├── accounts/          # Auth, JWT cookies, cashier user management
│   ├── config/            # Django settings, URLs, WSGI/ASGI, requirements
│   ├── media/products/    # Product images
│   ├── sales/             # Products, checkout, order queue, reports, Atlas sync (mongo.py)
│   └── manage.py
├── frontend/
│   ├── src/
│   │   ├── api/           # API client (auth.js)
│   │   └── components/    # POS, Order Queue, Products, Reports, Settings
│   ├── index.html
│   └── vite.config.js
├── vercel.json            # Multi-service Vercel routing
└── README.md
```

---

## Key API Endpoints

| Method | Endpoint | Description | Access |
| --- | --- | --- | --- |
| `POST` | `/api/auth/login/` | Login with username & password | Public |
| `POST` | `/api/auth/logout/` | Logout & blacklist token | Auth |
| `GET` | `/api/auth/me/` | Current authenticated user | Auth |
| `GET` / `POST` | `/api/auth/users/` | List or create cashier accounts | Admin |
| `GET` / `POST` | `/api/sales/products/` | List or create products | Auth / Admin |
| `PATCH` | `/api/sales/products/:id/` | Update product or availability | Admin |
| `POST` | `/api/sales/checkout/` | Complete payment & add order to queue | Auth |
| `GET` | `/api/sales/queue/` | List active or served queue orders | Auth |
| `PATCH` | `/api/sales/queue/:id/` | Update queue status (`preparing`, `ready`, `served`) | Auth |
| `GET` | `/api/sales/transactions/` | List completed transactions | Auth |
| `GET` | `/api/sales/reports/` | Sales report data & exports | Admin |
