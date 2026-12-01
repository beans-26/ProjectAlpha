# Hotdog ni Besh — POS System

A point-of-sale and kitchen order-queue web app for a food stall. Cashiers take orders and payments; the kitchen works through the queue; the manager tracks sales, products and staff.

## Features

**Cashier (Orders)**
- Browse the menu, pick variants (for example Fries → Regular or Cheesy overload), set quantities and build an order.
- Cash payment with change calculation and an optional customer name.
- Receipt for each order, with a shortcut to the Order Queue.

**Order Queue**
- Live list of orders: *Preparing* → *Ready* → *Served*.
- Serving an order asks for confirmation first.

**Transactions**
- Completed orders, five at a time with *Show more*.
- Filter by date and download the list as a PDF.

**Manager (admin)**
- Dashboard with today's, weekly and monthly sales, and recent transactions.
- Sales Reports: a PDF with Daily, Weekly and Monthly totals.
- Products: add, edit, and mark items available or unavailable (with photos and variants).
- Settings: create and enable or disable cashier accounts, and change passwords.
- A reminder on the last day of each month and each Sunday to download the report.

## Roles

| Role | Can use |
| --- | --- |
| Cashier | Orders, Order Queue, Transactions |
| Manager | Everything above, plus Dashboard, Products, Sales Reports and Settings |

## Tech stack

- **Frontend:** React and Vite, a single-page app that works on phones.
- **Backend:** Django and Django REST Framework, with JWT login stored in secure cookies.
- **Data:** MongoDB Atlas is the permanent store. Each server keeps a local cache of it.
- **Hosting:** Vercel, with the frontend and backend deployed together.

## Project layout

- `frontend/` — the app screens and styling.
- `backend/` — the API, the sales and account logic, and the Atlas sync.
- `docs/` — audit records.
