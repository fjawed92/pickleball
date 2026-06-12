"""The Stripe webhook endpoint.

Stripe POSTs events here. We verify the signature (proving the request
really came from Stripe), then hand the event to services.handle_event,
which is idempotent — the same event delivered twice is safely skipped.
"""
import stripe
from flask import current_app, jsonify, request

from app.payments import payments_bp
from app.payments import services


@payments_bp.route("/webhook", methods=["POST"])
def webhook():
    payload = request.get_data()
    signature = request.headers.get("Stripe-Signature", "")
    secret = current_app.config["STRIPE_WEBHOOK_SECRET"]

    try:
        event = stripe.Webhook.construct_event(payload, signature, secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        return jsonify({"error": "invalid signature"}), 400

    result = services.handle_event(event)
    current_app.logger.info("Stripe webhook %s (%s): %s", event["type"], event["id"], result)
    # Always answer 200 for verified events so Stripe stops retrying.
    return jsonify({"result": result}), 200
