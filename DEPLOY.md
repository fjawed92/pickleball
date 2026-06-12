# Deploying CourtTime to Render

Plain-language steps from "code on your computer" to "live website".

## 1. Push the code to GitHub

If the code is already in your GitHub repository, skip ahead. Otherwise:

1. Create a new repository on [github.com](https://github.com) (private is fine).
2. In your project folder, run:

   ```
   git init
   git add .
   git commit -m "CourtTime Phase 1"
   git branch -M main
   git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO.git
   git push -u origin main
   ```

## 2. Create the Render services

1. Sign up / log in at [render.com](https://render.com).
2. Click **New → Blueprint**.
3. Connect your GitHub account and pick your repository.
4. Render reads `render.yaml` from the repo and offers to create:
   - a **web service** called `courttime` (runs the app with gunicorn), and
   - a **PostgreSQL database** called `courttime-db`.
5. Click **Apply**. The first deploy starts automatically.

The database connection (`DATABASE_URL`) and a strong `SECRET_KEY` are wired
up automatically by the blueprint. Database migrations run automatically
before every deploy (the `preDeployCommand` runs `flask db upgrade`).

## 3. Set the Stripe environment variables

The three Stripe keys are secrets, so you set them by hand:

1. In Render, open the `courttime` web service → **Environment** tab.
2. Add:
   - `STRIPE_SECRET_KEY` = your `sk_test_...` key
   - `STRIPE_PUBLISHABLE_KEY` = your `pk_test_...` key
   - `STRIPE_WEBHOOK_SECRET` = leave a placeholder for now; you'll get the
     real value in step 5
3. Click **Save** — Render redeploys with the new variables.

(Where to find each key: see STRIPE_SETUP.md.)

## 4. Seed the database (run once)

This creates the facility settings, the admin account, 4 courts, and the
2 membership plans:

1. Open the `courttime` web service in Render and click the **Shell** tab.
2. Run:

   ```
   python seed.py
   ```

3. **The admin password is printed in that shell — copy it somewhere safe
   immediately.** The admin email is `admin@example.com`.
4. Log into the live site as admin and change anything you like
   (facility name, address, court prices, plan pricing) from the Admin pages.

## 5. Point Stripe's webhook at the live site

1. Stripe dashboard (test mode) → **Developers → Webhooks → + Add endpoint**.
2. URL: `https://YOUR-APP.onrender.com/payments/webhook`
   (your exact URL is shown at the top of the Render service page).
3. Select the events listed in STRIPE_SETUP.md section 5.
4. Copy the endpoint's **Signing secret** (`whsec_...`) and paste it into the
   `STRIPE_WEBHOOK_SECRET` variable on Render (Environment tab). Save.

## 6. Try it out

1. Visit your Render URL — you should see the booking calendar.
2. Create a test member account (use a different browser or a private window
   so you stay logged in as admin in the other one).
3. Book a court and pay with the test card **4242 4242 4242 4242**
   (any future expiry, any CVC, any ZIP).
4. The booking should flip to "confirmed" within a few seconds — that's the
   Stripe webhook doing its job.
5. Join a membership plan the same way, then check
   **Admin → Dashboard** for revenue and **Admin → Members** for the subscription.

## 7. Later: going live with real money

When you're ready to accept real payments:

1. Complete Stripe's business activation (bank account, identity).
2. Switch the dashboard out of test mode and repeat: API keys (now `sk_live_`/
   `pk_live_`), products/prices, and the webhook endpoint — updating the three
   environment variables on Render.
3. Re-paste the LIVE price IDs into Admin → Plans.

## Troubleshooting

- **Site shows "Internal Server Error"** → Render service → **Logs** tab; the
  error is at the bottom.
- **Bookings stay "Awaiting payment" forever** → the webhook isn't reaching
  the app. Check the webhook URL and that `STRIPE_WEBHOOK_SECRET` matches the
  endpoint's signing secret. Stripe dashboard → Webhooks shows each delivery
  attempt and the response it got.
- **"This plan isn't available for online signup yet"** → that plan has no
  Stripe price ID. See STRIPE_SETUP.md sections 2–3.
