"""Zia-equivalent AI (Increment 27).

Priyo's own intelligence layer, named Zia after Zoho's AI assistant
for parity with audit §16 (Setup > ZIA) and §17c — but built on
Priyo's own rules, not Zoho's. Everything here runs behind the
existing copilot provider interface in :mod:`ai_provider`:

* The default provider is ``deterministic`` (grounded matching over
  authorised sources, zero cost, no data leaves the bridge).
* ``fake`` is the test-only double.
* Any other provider name is refused with 409
  (:class:`ai_provider.UnconfiguredProviderError`): no live model
  provider has been chosen, no credentials exist, no data-handling
  policy has been supplied. A live model still needs the user's
  choice + credentials + policy — see ``ecosystem.py`` Zia status.

Capabilities (all labelled ``model_output``, all require human
acceptance, none writes anything on its own):

* **Intelligence** — auto-tag suggestions and sentiment, from
  deterministic keyword rules (heuristics, not a model).
* **Anomaly detection** — z-score scan over a supplied daily-count
  series. On-demand only; no scheduled scan exists yet.
* **Field predictions** — priority + classification suggestions from
  deterministic keyword rules.
* **Answer Bot** — a KB-grounded draft answer from authorised sources
  supplied by the caller, via the provider interface with mechanical
  grounding checks.
* **Generative AI** — a grounded draft via the same provider
  interface. With the deterministic provider the "generation" is
  excerpt assembly from authorised sources; a live model is a
  future provider behind the same interface.

Zia services are OFF by default (Zoho's "Enable Zia Services" gate).
The ecosystem module stores the on/off record; these functions do
not read it — the endpoints gate on it.
"""
import math
import re

from .ai_provider import MODEL_OUTPUT_LABEL, check_grounded, resolve_provider

# ---------------------------------------------------------------------------
# Intelligence: auto-tags (deterministic keyword rules)
# ---------------------------------------------------------------------------
TAG_KEYWORDS = {
    'billing': ['billing', 'invoice', 'payment', 'refund', 'charge', 'charged', 'subscription', 'plan'],
    'login': ['login', 'log in', 'password', 'otp', 'verification code', 'locked out', 'sign in'],
    'delivery': ['delivery', 'delivered', 'shipment', 'tracking', 'courier', 'arrived'],
    'refund': ['refund', 'return my money', 'money back', 'reimburse'],
    'outage': ['outage', 'down', 'not working', 'unavailable', 'error 500', 'crash'],
    'slow': ['slow', 'loading', 'timeout', 'timed out', 'lag'],
    'kyc': ['kyc', 'verification', 'verify my identity', 'document', 'id card', 'passport'],
    'payout': ['payout', 'withdraw', 'withdrawal', 'transfer', 'not received', 'missing money'],
    'feature': ['feature request', 'add support for', 'would be nice', 'please add'],
    'mobile': ['app', 'android', 'iphone', 'ios', 'mobile'],
}

_WORDS = re.compile(r'[a-z0-9][a-z0-9\- ]*')


def _text(title, body):
    return ('%s\n%s' % (title or '', body or '')).casefold()


def suggest_tags(title, body):
    """Deterministic auto-tag suggestions from ticket text.

    Returns ``{'tags': [{tag, matched}], ...}`` — suggestions only.
    Nothing is applied to a ticket here; an agent accepts them.
    """
    text = _text(title, body)
    found = []
    for tag, keywords in TAG_KEYWORDS.items():
        matched = [kw for kw in keywords if kw in text]
        if matched:
            found.append({'tag': tag, 'matched': matched})
    found.sort(key=lambda item: (-len(item['matched']), item['tag']))
    return {
        'tags': found,
        'label': MODEL_OUTPUT_LABEL,
        'provider': 'deterministic',
        'method': 'keyword rules (heuristic, not a model)',
        'requires_human_review': True,
    }


# ---------------------------------------------------------------------------
# Intelligence: sentiment (deterministic lexicon — a heuristic, not a model)
# ---------------------------------------------------------------------------
POSITIVE_WORDS = {
    'thank', 'thanks', 'great', 'excellent', 'helpful', 'happy', 'pleased',
    'amazing', 'wonderful', 'love', 'perfect', 'solved', 'quick', 'fast',
}
NEGATIVE_WORDS = {
    'angry', 'furious', 'terrible', 'awful', 'worst', 'useless', 'broken',
    'frustrated', 'disappointed', 'unacceptable', 'ridiculous', 'scam',
    'fraud', 'stolen', 'missing', 'lost', 'never', 'still waiting',
    'ignore', 'ignored', 'horrible', 'bad', 'poor',
}


def sentiment(text):
    """Lexicon sentiment over customer text.

    Returns ``{'sentiment': positive|neutral|negative, 'score', ...}``.
    A word list, not a model — it misses sarcasm, negation and Bangla.
    """
    lowered = (text or '').casefold()
    words = set(re.findall(r"[a-z']+", lowered))
    positive = sorted(words & POSITIVE_WORDS)
    negative = sorted(words & NEGATIVE_WORDS)
    score = len(positive) - len(negative)
    label = 'positive' if score > 0 else 'negative' if score < 0 else 'neutral'
    return {
        'sentiment': label,
        'score': score,
        'positive_words': positive,
        'negative_words': negative,
        'label': MODEL_OUTPUT_LABEL,
        'provider': 'deterministic',
        'method': 'word-list lexicon (heuristic, not a model)',
        'requires_human_review': True,
    }


# ---------------------------------------------------------------------------
# Anomaly detection: z-score scan over a supplied series
# ---------------------------------------------------------------------------
ANOMALY_Z = 2.5
MIN_SERIES_POINTS = 5


def detect_anomalies(series):
    """Find anomalous points in a daily-count series.

    ``series`` is a list of ``{'label': str, 'count': int}``. Returns
    ``{'anomalies': [...], 'mean', 'stdev', 'points', 'method'}``. A
    point is anomalous when |z| > 2.5. Fewer than 5 points is
    ``insufficient_data`` — no anomaly is claimed from a short series.
    On-demand only: no scheduled scan exists yet (see
    automation_catalogue trigger ``zia.anomaly_found``, pending).
    """
    points = []
    for row in series or []:
        if not isinstance(row, dict):
            continue
        try:
            count = int(row['count'])
        except (KeyError, TypeError, ValueError):
            continue
        points.append({'label': str(row.get('label', '')), 'count': count})
    if len(points) < MIN_SERIES_POINTS:
        return {
            'anomalies': [], 'mean': None, 'stdev': None,
            'points': len(points), 'status': 'insufficient_data',
            'method': 'z-score, threshold %.1f, needs >= %d points' % (ANOMALY_Z, MIN_SERIES_POINTS),
            'label': MODEL_OUTPUT_LABEL, 'provider': 'deterministic',
        }
    counts = [p['count'] for p in points]
    mean = sum(counts) / len(counts)
    variance = sum((c - mean) ** 2 for c in counts) / len(counts)
    stdev = math.sqrt(variance)
    anomalies = []
    for point in points:
        z = 0.0 if stdev == 0 else (point['count'] - mean) / stdev
        if abs(z) > ANOMALY_Z:
            anomalies.append({
                'label': point['label'], 'count': point['count'],
                'z': round(z, 2),
                'direction': 'spike' if z > 0 else 'drop',
            })
    return {
        'anomalies': anomalies,
        'mean': round(mean, 2), 'stdev': round(stdev, 2),
        'points': len(points), 'status': 'ok',
        'method': 'z-score, threshold %.1f' % ANOMALY_Z,
        'label': MODEL_OUTPUT_LABEL, 'provider': 'deterministic',
    }


# ---------------------------------------------------------------------------
# Field predictions: priority + classification (deterministic rules)
# ---------------------------------------------------------------------------
_PRIORITY_RULES = [
    ('high', ['urgent', 'emergency', 'outage', 'down', 'cannot access',
              'money missing', 'not received', 'fraud', 'stolen', 'blocked']),
    ('medium', ['error', 'not working', 'failed', 'wrong', 'delay', 'slow']),
]
_CLASSIFICATION_RULES = [
    ('Question', ['how do i', 'how to', 'question', 'what is', 'can i', 'where is']),
    ('Feature', ['feature request', 'please add', 'would be nice', 'add support']),
    ('Problem', ['not working', 'error', 'failed', 'broken', 'bug', 'crash', 'down']),
]


def predict_fields(title, body):
    """Suggest priority + classification from ticket text.

    Returns suggestions with the matched reasons. Nothing is applied;
    an agent accepts or corrects them.
    """
    text = _text(title, body)
    priority = 'low'
    priority_reasons = []
    for level, keywords in _PRIORITY_RULES:
        matched = [kw for kw in keywords if kw in text]
        if matched:
            priority = level
            priority_reasons = matched
            break
    classification = 'Others'
    classification_reasons = []
    for name, keywords in _CLASSIFICATION_RULES:
        matched = [kw for kw in keywords if kw in text]
        if matched:
            classification = name
            classification_reasons = matched
            break
    return {
        'priority': priority,
        'priority_reasons': priority_reasons,
        'classification': classification,
        'classification_reasons': classification_reasons,
        'label': MODEL_OUTPUT_LABEL,
        'provider': 'deterministic',
        'method': 'keyword rules (heuristic, not a model)',
        'requires_human_review': True,
    }


# ---------------------------------------------------------------------------
# Answer Bot + Generative AI: grounded drafts via the provider interface
# ---------------------------------------------------------------------------
def grounded_draft(query, sources, provider=None):
    """Draft an answer from authorised sources, via the AI provider.

    ``sources`` is a list of ``{'id', 'title', 'excerpt'}`` supplied by
    the caller (approved knowledge articles — the UI gathers them from
    the knowledge list; this function never invents sources). The
    provider generates, then grounding is checked mechanically:
    every citation must resolve to a supplied source. The draft is
    labelled ``model_output`` and requires human acceptance; it is
    never sent by this function.
    """
    provider_impl = resolve_provider(provider)
    result = provider_impl.generate(query or '', sources or [])
    report = check_grounded(result.draft, result.sources)
    return {
        'draft': result.draft,
        'sources': result.sources,
        'grounded': report['grounded'],
        'problems': report['problems'],
        'citations': report['citations'],
        'provider': result.provider,
        'model': result.model,
        'cost': result.cost,
        'label': MODEL_OUTPUT_LABEL,
        'requires_human_review': True,
        'auto_send': False,
    }


ZIA_CAPABILITIES = [
    {'id': 'intelligence', 'label': 'Intelligence',
     'detail': 'Auto-tag suggestions and sentiment from deterministic rules.',
     'status': 'available', 'provider': 'deterministic'},
    {'id': 'anomaly', 'label': 'Anomaly detection',
     'detail': 'Z-score scan over daily ticket counts, on demand.',
     'status': 'available', 'provider': 'deterministic'},
    {'id': 'field_predictions', 'label': 'Field predictions',
     'detail': 'Priority and classification suggestions from keyword rules.',
     'status': 'available', 'provider': 'deterministic'},
    {'id': 'answer_bot', 'label': 'Answer Bot',
     'detail': 'KB-grounded draft answers from authorised sources.',
     'status': 'available', 'provider': 'deterministic'},
    {'id': 'generative', 'label': 'Generative AI',
     'detail': 'Grounded reply drafts via the copilot provider interface.',
     'status': 'available', 'provider': 'deterministic'},
    {'id': 'zia_agents', 'label': 'Zia Agents (autonomous)',
     'detail': 'Autonomous AI agents that act on tickets without a human.',
     'status': 'deferred', 'provider': None,
     'note': 'Deferred (ai_eval_programme.py D5): no autonomous agent acts on tickets until a live provider, policy and approval exist.'},
]

LIVE_QUALIFICATION_NEEDS = [
    'Choose a live AI provider and model (the go-live AI decision).',
    'API credentials via the Secure Vault / connector flow — never in chat, never in the repo.',
    'A data-handling policy: what ticket data may leave Priyo, residency, retention, logging.',
    'Human-acceptance policy: which Zia outputs may ever act without a human, and the reversible audit for each.',
]
