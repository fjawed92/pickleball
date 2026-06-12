# Stripe Setup Guide

This walks you through connecting CourtTime to Stripe in **test mode** —
no real money moves until you deliberately switch to live keys later.

## 1. Create a Stripe account and find your keys

1. Go to [stripe.com](https://stripe.com) and create an account (or log in).
2. Make sure the **"Test mode"** toggle in the top-right of the dashboard is ON.
3. Go to **Developers → API keys**. You'll see two keys:
   - **Publishable key** (starts with `pk_test_`) → this is `STRIPE_PUBLISHABLE_KEY`
   - **Secret key** (starts with `sk_test_`) → click "Reveal", this is `STRIPE_SECRET_KEY`
4. Put both into your `.env` file locally (and later into Render's
   environment variables — see DEPLOY.md).

> Court bookings need only these two keys — booking prices come straight
> from your court settings, so there's nothing to create in Stripe for them.

## 2. Create the membership products and prices

Memberships are recurring subscriptions, so Stripe needs to know about them:

1. In the Stripe dashboard (test mode), go to **Product catalog → + Add product**.
2. Create the first product:
   - Name: `Basic Membership`
   - Price: `$49.00`, billing period **Monthly**, "Recurring"
   - Save it.
3. Click the product, then click its price. Copy the **Price ID** — it starts
   with `price_` (NOT the product ID that starts with `prod_`).
4. Repeat for `Premium Membership` at `$99.00`/month.

## 3. Paste the price IDs into the admin panel

1. Log into CourtTime as the admin.
2. Go to **Admin → Plans → Edit** on the Basic plan.
3. Paste the Basic `price_...` ID into the "Stripe price ID" field and save.
4. Repeat for Premium.

That's it — the "Join" buttons on the plans page now work. (If a plan has no
price ID, members see a friendly "not available for online signup yet" message.)

> **Important:** if you change a plan's price later, change it in Stripe
> (create a new price on the product), then paste the NEW price ID into the
> admin panel. Editing the dollar amount in the admin panel only changes what
> the website *displays* — Stripe charges whatever the price ID says.

## 4. Forward webhooks to your local machine (for development)

Stripe confirms payments by calling our `/payments/webhook` URL. On your
laptop, Stripe can't reach you directly, so the Stripe CLI forwards events:

1. Install the Stripe CLI: [stripe.com/docs/stripe-cli](https://stripe.com/docs/stripe-cli)
   (on a Mac: `brew install stripe/stripe-cli/stripe`).
2. Log it into your account: `stripe login`
3. While your Flask app is running, open a second terminal and run:

   ```
   stripe listen --forward-to localhost:5000/payments/webhook
   ```

4. The CLI prints a **webhook signing secret** starting with `whsec_`.
   Put that into `.env` as `STRIPE_WEBHOOK_SECRET` and restart Flask.
5. Leave `stripe listen` running while you test payments.

To test a payment, book a court and pay with Stripe's test card:
**4242 4242 4242 4242**, any future expiry date, any CVC, any ZIP.

## 5. Webhooks in production (after deploying)

1. In the Stripe dashboard go to **Developers → Webhooks → + Add endpoint**.
2. Endpoint URL: `https://YOUR-APP.onrender.com/payments/webhook`
3. Select these events:
   - `checkout.session.completed`
   - `invoice.paid`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
   - `charge.refunded`
4. After saving, click the endpoint and reveal its **Signing secret**
   (`whsec_...`). Set that as `STRIPE_WEBHOOK_SECRET` on Render.

## 6. Where each key lives (cheat sheet)

| Variable | Where to find it |
| --- | --- |
| `STRIPE_SECRET_KEY` | Dashboard → Developers → API keys → Secret key |
| `STRIPE_PUBLISHABLE_KEY` | Dashboard → Developers → API keys → Publishable key |
| `STRIPE_WEBHOOK_SECRET` | Locally: printed by `stripe listen`. Production: Dashboard → Developers → Webhooks → your endpoint → Signing secret |

## 7. Customer billing portal (one-time switch)

Members manage their card and cancel their membership through Stripe's
hosted billing portal. Test mode requires you to activate it once:
**Settings → Billing → Customer portal → Activate** (defaults are fine —
make sure "Cancel subscriptions" is allowed).
