"""Interpret native email attempts without claiming recipient delivery."""
from datetime import datetime


def email_delivery(article):
    if article.get('type') != 'email' or article.get('sender') not in ('Agent', 'System') or article.get('internal') is not False:
        return None
    preferences = article.get('preferences')
    if not isinstance(preferences, dict):
        preferences = {}
    native = preferences.get('delivery_status')
    status = 'transport_accepted' if native == 'success' else 'attempt_failed' if native == 'fail' else 'unconfirmed'
    attempts = preferences.get('delivery_retry')
    if type(attempts) is not int or not 0 <= attempts <= 1000000:
        attempts = None
    updated = preferences.get('delivery_status_date')
    try:
        if not isinstance(updated, str) or datetime.fromisoformat(updated.replace('Z', '+00:00')).tzinfo is None:
            updated = None
    except ValueError:
        updated = None
    # Raw SMTP/provider error strings can include configuration details. Keep
    # them out of the agent payload; administrators inspect native diagnostics.
    return {'status': status, 'attempts': attempts, 'updated_at': updated}
