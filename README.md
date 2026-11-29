# ProjectAlpha — POS System

A full-stack Point of Sale (POS) application built with **React (Vite)** and **Django REST Framework**.

## Features

- **Role-based authentication** — Admin and Cashier roles with JWT (HttpOnly cookies)
- **Dashboard** — Today's sales, total transactions, weekly/monthly charts, best-selling products, recent transactions
- **Product Management** (Admin) — Add, edit, search, filter by category, toggle availability
- **User Management** (Admin) — Create and manage cashier/admin accounts
- **Responsive UI** — Dark-themed dashboard with sidebar navigation

## Tech Stack

| Layer    | Technology                          |
| -------- | ----------------------------------- |
| Frontend | React 18, Vite, CSS                 |
| Backend  | Django 5, Django REST Framework     |
| Auth     | Simple JWT (HttpOnly cookie-based)  |
| Database | SQLite (dev) / PostgreSQL (prod)    |

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 18+

### Backend Setup

```bash
cd backend
pip install -r config/requirements.txt
python manage.py migrate
python manage.py createsuperuser   # create an admin account
python manage.py runserver
```

The API runs at `http://127.0.0.1:8000/api/`.

### Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

The dev server runs at `http://localhost:5173/` and proxies API requests to Django.

### Default Accounts (Development)

| Role    | Username | Password |
| ------- | -------- | -------- |
| Admin   | admin    | admin    |
| Cashier | cashier  | cashier  |

## Project Structure

```
ProjectAlpha/
├── backend/
│   ├── accounts/       # Auth, login, user management
│   ├── sales/          # Products, transactions, dashboard
│   ├── config/         # Django settings, URLs, requirements
│   └── manage.py
├── frontend/
│   ├── src/
│   │   ├── api/        # API client (auth.js)
│   │   └── components/ # React components
│   ├── index.html
│   └── vite.config.js
└── README.md
```

## API Endpoints

| Method | Endpoint                  | Description              | Access  |
| ------ | ------------------------- | ------------------------ | ------- |
| POST   | `/api/auth/login/`        | Login (returns JWT)      | Public  |
| POST   | `/api/auth/logout/`       | Logout (blacklist token) | Auth    |
| POST   | `/api/auth/refresh/`      | Refresh JWT              | Auth    |
| GET    | `/api/auth/me/`           | Current user info        | Auth    |
| GET    | `/api/auth/users/`        | List all users           | Admin   |
| POST   | `/api/auth/users/`        | Create user              | Admin   |
| GET    | `/api/sales/dashboard/`   | Dashboard summary        | Auth    |
| GET    | `/api/sales/products/`    | List products            | Auth    |
| POST   | `/api/sales/products/`    | Create product           | Admin   |
| PATCH  | `/api/sales/products/:id/`| Update product           | Admin   |

## License

MIT
