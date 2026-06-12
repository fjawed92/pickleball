# CourtTime — Pickleball Court Booking (Phase 1)

A Flask web app for a pickleball facility: user accounts, court booking,
memberships with included hours, and Stripe payments.

- **Deploying to Render:** see [DEPLOY.md](DEPLOY.md)
- **Connecting Stripe:** see [STRIPE_SETUP.md](STRIPE_SETUP.md)

## Running locally

```bash
# 1. One-time setup
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then fill in your Stripe test keys

# 2. Create the database and starter data
export FLASK_APP=wsgi.py
flask db upgrade
python seed.py                # prints the admin password — save it!

# 3. Run the app
flask run                     # → http://localhost:5000
```

To test card payments locally you also need the Stripe CLI forwarding
webhooks — see STRIPE_SETUP.md section 4.

## Running the tests

```bash
RUN_SCHEDULER=0 python -m pytest tests/
```

The tests cover the money-critical paths: double-booking prevention,
included-hours deduction and return, member discounts, and webhook
idempotency (the same Stripe event never being processed twice).

## How it's organized

```
app/
├── __init__.py     create_app() — wires everything together
├── extensions.py   db, login, CSRF, rate limiter
├── models/         database tables (one file per group)
├── auth/           register / login / logout / password reset
├── bookings/       calendar + booking rules (services.py = business logic)
├── memberships/    plans, subscribe, manage billing
├── payments/       Stripe checkout + the webhook (source of truth for money)
├── admin/          owner dashboard
├── api/            /api/v1 JSON endpoints for a future mobile app
├── templates/      Jinja2 + Bootstrap 5 pages
└── static/         custom CSS
```

Key rules baked into the code:

- All timestamps are stored in **UTC**; every page displays **facility time**
  (an admin setting, default `America/Chicago`) with the zone labeled.
- A booking only becomes **confirmed** when the **Stripe webhook** says the
  payment succeeded — never on the success-page redirect.
- The database has a unique index that makes double-booking a court slot
  physically impossible, even under simultaneous requests.
