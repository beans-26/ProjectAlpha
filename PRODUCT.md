# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

There are only two kinds of user: the cashier and the admin. Kitchen staff do not use the app.

- **Cashier** (primary): takes orders and cash payments at the counter of a single food stall, on a phone, and moves each order through the Order Queue (*Preparing* → *Ready* → *Served*). Works under rush-hour pressure with a line forming, so ordering has to be fast and need few taps.
- **Manager (admin)**: tracks sales, manages products and cashier accounts, and downloads reports, on a phone or a laptop.

## Product Purpose

Hotdog ni Besh is a point-of-sale and order-queue app for a real, operating food stall in the Philippines. It replaces manual order-taking and tallying: the cashier builds an order, takes cash and tracks it until it is served, and the manager gets sales totals they can trust.

Success means fast, error-free orders at the counter and sales numbers the owner can rely on. A double-charged sale, a duplicate order in the queue or a wrong total is a real cost to a real business.

## Positioning

A POS built for one specific stall's actual flow instead of a generic retail system: phone-first counter ordering with menu variants (for example Fries → Regular or Cheesy overload), an order queue tied directly to each sale, and manager reporting sized to a small food business.

## Operating Context

- Live business use. Real money and a real queue of customers.
- Rush hour is the hardest moment: the cashier is often one-handed, interrupted and hurried.
- Cash payments only, with change calculation and a required customer name (confirmed 2026-12-01); a receipt follows each order.
- Payment has a deliberate second step: after Confirm Payment, the cashier must answer "Did you receive ₱X in cash?" with "Yes, Payment Received" before the order is saved. The owner added it on purpose; do not remove or merge it (confirmed 2026-12-01).
- Currency is Philippine peso (₱), locale `en-PH`, time zone `Asia/Manila`.
- Each Sunday and on the last day of each month, the manager is reminded to download the sales report (PDF).
- Connectivity can drop. Checkout is idempotent, so a cashier can safely tap Confirm again after a lost connection (see `docs/polish/07-double-submits.md`).

## Capabilities and Constraints

- Roles: **Cashier** can use Orders, Order Queue and Transactions. **Manager** can use everything, plus Dashboard, Products, Sales Reports and Settings.
- Orders: menu browsing, variants, quantities, cash payment, receipt, shortcut to the Order Queue.
- Order Queue: Preparing → Ready → Served; serving asks for confirmation.
- Transactions: completed orders, five at a time with *Show more*; date filter; PDF export.
- Manager: dashboard (today, weekly and monthly sales, recent transactions), PDF sales reports (daily, weekly, monthly), product management (photos, variants, availability), cashier account management, password changes.
- Stack (existing): React + Vite SPA (`frontend/`), Django + DRF with JWT in secure cookies (`backend/`), MongoDB Atlas as the permanent store with a per-server local cache, deployed on Vercel.
- UI copy is English. Filipino/Taglish copy has not been requested.
- Undecided: card or e-wallet payments, multiple branches, offline ordering.

## Brand Commitments

- Name: **Hotdog ni Besh**.
- Logo: `frontend/src/assets/logo.jpg`; favicon: `frontend/src/assets/favicon.png`.
- No voice or tone guidelines have been confirmed.

## Evidence on Hand

- Menu product photos in `backend/media/products/` (for example Cheesy Burger, Cheesy Hotdog, Fries, Cheese Sticks, Chicken Poppers). Some files there are AI-generated images or screenshots, not real photography of the stall's food.
- Polish audit record: `docs/polish/07-double-submits.md`.
- No testimonials, sales figures, customer counts or press. Do not invent any.

## Product Principles

1. **The counter at rush hour comes first.** When choices conflict, optimize for the cashier taking the next order quickly, one-handed, on a phone.
2. **Money must be exact.** A sale is recorded once, totals reconcile, and a retry never double-charges or duplicates an order in the queue.
3. **Each role sees its own job.** Cashiers get only what they need; management tools stay with the manager.
4. **Plain words, recoverable mistakes.** State what happened and what to do next; risky actions such as serving an order or confirming payment are confirmed or reversible.

## Accessibility & Inclusion

Mobile touch use under time pressure: large touch targets and legible text on phone screens. No formal standard has been specified beyond that.
