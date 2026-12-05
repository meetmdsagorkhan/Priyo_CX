"""Native knowledge publication through the Zammad knowledge-base API.

Publication decision (Phase 4, recorded here, in ``docs/OPERATIONS.md``
and in ``increment-4/REPORT.md``):

Zammad's native knowledge API *can* publish — this is not a 501 that
cannot be implemented. The evidence for the contract:

* An answer's visibility is the ``published_at`` / ``internal_at`` /
  ``archived_at`` timestamps on ``KnowledgeBase::Answer`` (Zammad admin
  docs: visibility draft / staff-only / public, scheduled publishing,
  file attachments, multi-language support; the bridge already reads
  exactly those three timestamps in ``knowledge_visibility``).
* The community-documented REST shape is
  ``POST /api/v1/knowledge_bases/{kb_id}/answers`` to create an answer
  with ``translations_attributes`` (``kb_locale_id``, ``title``,
  ``content_attributes: {body}``). Zammad supports one
  knowledge base per system, so the knowledge-base id is the constant
  ``KNOWLEDGE_BASE_ID`` (1); the bridge never hard-codes a content
  id, and the init bundle confirms the KB exists.
* Visibility is set with
  ``POST /api/v1/knowledge_bases/{kb_id}/answers/{answer_id}/has_publishing_update``
  — Zammad 7.3.0's dedicated visibility endpoint
  (``app/controllers/concerns/has_publishing.rb`` plus the
  ``has_publishing`` concern in ``config/routes/knowledge_base.rb``,
  in place since knowledge-base support landed in 2019). It permits
  exactly ``id``, ``internal_at``, ``published_at`` and
  ``archived_at``; the literal string ``'--now--'`` means "now" on
  the server. The target timestamp is sent as ``'--now--'`` and the
  other two as ``null``, so setting one clears the others. Plain
  ``PATCH .../answers/{answer_id}`` is the content-edit path
  (translations, category) — it is NOT the visibility path: CI run 5
  (2026-12-05) proved a timestamp-only PATCH is refused by live
  Zammad 7.3.0, even though the same timestamps can be set with a
  direct model ``update!`` (that is what the native qualification
  fixture does in-process). The exact Rails-side cause of the PATCH
  refusal is unobserved — the CI log carried no status code and the
  bridge discarded the native body — so the refusal error now
  carries the HTTP status and a truncated native body.
* The bridge's own native qualification (``scripts/test_native.py``)
  creates answers with ``KnowledgeBase::Answer.create!`` and flips
  visibility in-process with ``answer.update!(published_at: ...)`` —
  model-level assignment, which is NOT the same as the REST contract
  (see the ``has_publishing_update`` bullet above).

What is NOT claimed: there is no official OpenAPI contract for the
knowledge-base endpoints, and the exact Rails-side reason a
timestamp-only PATCH is refused is unobserved (see above) — no
Docker, no native Zammad on this VM. The locale
contract was corrected after CI run 4 observed the failure against a
live Zammad 7.3.0: ``GET /api/v1/knowledge_bases/{id}`` returns no
``kb_locales`` key (Zammad renders ``kb_locale_ids`` and the locale
rows carry no code), so the old reader raised "returned no locales"
for every publish. Locale ids are now resolved from the init bundle
plus the ``/help`` redirect (primary) and the native search (other
locales) — see ``resolve_locale_ids``. The visibility contract was
corrected after CI run 5 observed the failure one stage later (see
above). The module is therefore
written fail-closed and every step is verified before the bridge
records anything as published:

* approval is a separate, earlier step (``knowledge_author`` refuses
  to publish a draft whose status is not ``approved``);
* the native create and the visibility ``has_publishing_update`` call
  must both return 2xx with the expected fields, and the published state is then
  re-read from ``/api/v1/knowledge_bases/init`` and must classify
  as ``public`` (or ``internal``) via ``effective_visibility``;
* any native failure leaves the draft ``approved`` (never
  ``published``) and surfaces 502 — the caller never marks a draft
  published on the strength of a local flag.

Live end-to-end verification is deferred to CI at the final push:
``scripts/test_native.py`` now contains a publish/revoke probe
(draft -> approve -> publish -> guest ``/help`` read -> revoke ->
guest 404 + agent-library absence). If that probe fails, publication
is not qualified, whatever the unit tests below say.

Full-flow audit against Zammad 7.3.0 source (2026-12-05, PR #6 CI
runs 4-5): answer creation (``translations_attributes``) and locale
resolution were verified by CI run 5; visibility is corrected here;
the re-read verification (init bundle + ``effective_visibility``),
the guest ``/help`` readback and the revocation are first exercised
by ``scripts/test_native.py`` in CI run 6 — they have not yet run
against live Zammad. Re-publish (content PATCH via
``update_native_answer``) is not covered by the native probe; if
plain PATCH were broken wholesale it would fail there too — that
stage is a named residual risk, not a verified assumption.
"""
import re

import httpx

from .knowledge_visibility import effective_visibility

KNOWLEDGE_BASE_ID = 1  # Zammad supports one knowledge base per system; see module docstring.

# A locale code as it appears in a help-center path (``/help/en-us``,
# ``/help/bn``). Same shape as the draft locale pattern in
# ``knowledge_author.LOCALE_PATTERN``.
_HELP_LOCALE_RE = re.compile(r'/help/([a-z]{2,3}(?:-[a-z0-9]{2,8})?)(?:[/?#]|$)')


class NativeKnowledgeError(Exception):
    """The native knowledge API did not complete a publication step."""


def _primary_locale_code(client):
    """The primary locale's code, from the public help-center redirect.

    Zammad 7.3.0 redirects ``GET /help`` to the primary locale's help
    root (``/help/{code}``) — ``KnowledgeBase::Public::CategoriesController#forward_root``
    always redirects to the locale flagged ``primary``, whatever the
    visitor. There is no API endpoint that returns a kb-locale's code,
    so this redirect is the only native read that names the primary
    locale's code. Returns the code, or None when native does not
    redirect to a locale root.
    """
    try:
        response = client.get('/help', headers={'Accept': 'text/html'})
    except httpx.HTTPError:
        return None
    match = _HELP_LOCALE_RE.search(response.headers.get('location') or '')
    return match.group(1) if match else None


def _derive_locale_id(client, *, kb_id, code, assets):
    """Resolve one non-primary locale code via the native search.

    Zammad resolves a locale code to its kb-locale server-side inside
    ``KnowledgeBase::SearchController#search`` (``kb_locales.joins(:system_locale)
    .find_by(locales: {locale: params[:locale]})``); the response details
    carry the translation id, and the init bundle maps that id to its
    kb-locale id. The KB-name translation (``KnowledgeBase::Translation``)
    exists for every configured locale, so the derivation tries each
    bundle KB-name title as the query until one returns a detail for
    ``code``. The detail's URL must name ``code`` (``/help/{code}``) —
    otherwise the backend did not scope to ``code`` and the result is
    discarded, never attributed to it. Returns the kb-locale id, or
    None when ``code`` cannot be proven. Raises ``NativeKnowledgeError``
    when the search itself fails (transport or malformed response):
    that is a service failure, not an unconfigured locale.
    """
    from .inbox import asset_rows

    translations = [row for row in asset_rows(assets, 'KnowledgeBaseTranslation')
                    if isinstance(row, dict) and type(row.get('id')) is int
                    and type(row.get('kb_locale_id')) is int
                    and isinstance(row.get('title'), str) and row['title']]
    by_translation_id = {row['id']: row for row in translations}
    for title in [row['title'] for row in translations]:
        try:
            response = client.post('/api/v1/knowledge_bases/search', json={
                'knowledge_base_id': kb_id, 'locale': code, 'flavor': 'agent',
                'index': 'KnowledgeBase::Translation', 'query': title, 'limit': 1})
        except httpx.HTTPError as error:
            raise NativeKnowledgeError('Could not resolve the native locale.') from error
        if response.status_code != 200:
            raise NativeKnowledgeError('Could not resolve the native locale.')
        try:
            payload = response.json()
        except ValueError as error:
            raise NativeKnowledgeError('The native knowledge service returned an invalid response.') from error
        if not isinstance(payload, dict) or not isinstance(payload.get('details'), list):
            raise NativeKnowledgeError('The native knowledge service returned an invalid response.')
        for detail in payload['details']:
            if not isinstance(detail, dict):
                continue
            if detail.get('type') != 'KnowledgeBase::Translation':
                continue
            if type(detail.get('id')) is not int:
                continue
            match = _HELP_LOCALE_RE.search(detail.get('url') or '')
            if not match:
                continue
            if match.group(1).casefold() != code.casefold():
                # The backend did not scope to the requested locale:
                # never attribute another locale's row to this code.
                return None
            row = by_translation_id.get(detail['id'])
            if row is None:
                return None
            return row['kb_locale_id']
    return None


def resolve_locale_ids(client, kb_id=KNOWLEDGE_BASE_ID, assets=None, locales=None):
    """Map locale codes (``en-us``, ``bn``) to native kb-locale ids.

    Locale ids are installation data, never hard-coded. Zammad 7.3.0
    has no endpoint that returns a kb-locale's code, so the mapping is
    built from native reads that do exist:

    * the ``/api/v1/knowledge_bases/init`` bundle, which carries the
      ``KnowledgeBase::Locale`` rows (``id``, ``system_locale_id``,
      ``primary``) — the ids;
    * ``GET /help``, which redirects to the primary locale's help root
      (``/help/{code}``) — the primary locale's code
      (``KnowledgeBase::Public::CategoriesController#forward_root``);
    * for any other requested code, the native search
      (``POST /api/v1/knowledge_bases/search``), which resolves the code
      to its kb-locale server-side and returns the KB-name translation
      detail whose id the init bundle maps to the kb-locale id
      (see ``_derive_locale_id``).

    Only codes the bridge can prove are returned. A code with no
    provable kb-locale id raises ``NativeKnowledgeError`` instead of
    being guessed — publishing into the wrong locale would mis-file
    the article. ``locales`` is the list of codes the caller needs;
    when it is None only the primary locale is resolved. ``assets``
    is a pre-fetched init bundle; when omitted the bundle is fetched
    here.
    """
    from .inbox import asset_rows

    if assets is None:
        try:
            response = client.post('/api/v1/knowledge_bases/init',
                                   json={'answer_translation_content_ids': []})
        except httpx.HTTPError as error:
            raise NativeKnowledgeError('Could not read the native knowledge base.') from error
        if response.status_code != 200:
            raise NativeKnowledgeError('Could not read the native knowledge base.')
        try:
            assets = response.json()
        except ValueError as error:
            raise NativeKnowledgeError('The native knowledge base returned an invalid response.') from error
        if not isinstance(assets, dict):
            raise NativeKnowledgeError('The native knowledge base returned an invalid response.')
    locale_rows = [row for row in asset_rows(assets, 'KnowledgeBaseLocale')
                   if isinstance(row, dict) and type(row.get('id')) is int]
    if not locale_rows:
        raise NativeKnowledgeError('The native knowledge base returned no locales.')
    primary_rows = [row for row in locale_rows if row.get('primary') is True]
    if len(primary_rows) == 1:
        primary = primary_rows[0]
    elif len(locale_rows) == 1:
        primary = locale_rows[0]
    else:
        raise NativeKnowledgeError('The native knowledge base has no primary locale.')
    mapping = {}
    primary_code = _primary_locale_code(client)
    if primary_code:
        mapping[primary_code] = primary['id']
    for code in (locales or []):
        if not isinstance(code, str) or not code:
            raise NativeKnowledgeError('A locale code is missing.')
        if code in mapping:
            continue
        locale_id = _derive_locale_id(client, kb_id=kb_id, code=code, assets=assets)
        if locale_id is None or locale_id not in {row['id'] for row in locale_rows}:
            raise NativeKnowledgeError(f"No native locale is configured for '{code}'.")
        mapping[code] = locale_id
    if not mapping:
        raise NativeKnowledgeError("Could not determine the native knowledge base's primary locale.")
    return mapping


def create_native_answer(client, *, kb_id, category_id, translations, locale_ids):
    """Create a native answer (draft visibility) with one translation per locale.

    ``translations`` is a list of ``{'locale', 'title', 'body'}``.
    Returns the native answer id. The answer is created without any
    visibility timestamp, i.e. a native draft; publication is the
    separate ``set_answer_visibility`` step below.
    """
    payload_translations = []
    for item in translations:
        locale_id = locale_ids.get(item['locale'])
        if locale_id is None:
            raise NativeKnowledgeError(f"No native locale is configured for '{item['locale']}'.")
        payload_translations.append({
            'kb_locale_id': locale_id,
            'title': item['title'],
            'content_attributes': {'body': item['body']},
        })
    try:
        response = client.post(
            f'/api/v1/knowledge_bases/{kb_id}/answers',
            json={'category_id': category_id, 'translations_attributes': payload_translations},
        )
    except httpx.HTTPError as error:
        raise NativeKnowledgeError('Could not create the native knowledge article.') from error
    if response.status_code not in (200, 201):
        raise NativeKnowledgeError('The native knowledge service refused to create the article.')
    try:
        data = response.json()
    except ValueError as error:
        raise NativeKnowledgeError('The native knowledge service returned an invalid response.') from error
    if not isinstance(data, dict) or type(data.get('id')) is not int:
        raise NativeKnowledgeError('The native knowledge service returned no article id.')
    return data['id']


def update_native_answer(client, *, kb_id, answer_id, category_id, translations, locale_ids,
                         translation_ids=None):
    """Update an existing native answer (re-publish after an edit).

    Increment 21: an edit-draft created from a published article
    re-publishes into the *same* native answer instead of creating a
    duplicate. Translations that already exist are updated by id
    (``translation_ids`` maps locale code -> native translation id);
    a locale with no known translation id is sent as a new
    translation for that locale. Same unverified-against-live caveat
    as ``create_native_answer``: the caller must verify by re-read
    before recording anything as published.
    """
    translation_ids = translation_ids or {}
    payload_translations = []
    for item in translations:
        locale_id = locale_ids.get(item['locale'])
        if locale_id is None:
            raise NativeKnowledgeError(f"No native locale is configured for '{item['locale']}'.")
        translation = {'title': item['title'], 'content_attributes': {'body': item['body']}}
        known = translation_ids.get(item['locale'])
        if type(known) is int:
            translation['id'] = known
        else:
            translation['kb_locale_id'] = locale_id
        payload_translations.append(translation)
    try:
        response = client.patch(
            f'/api/v1/knowledge_bases/{kb_id}/answers/{answer_id}',
            json={'category_id': category_id, 'translations_attributes': payload_translations},
        )
    except httpx.HTTPError as error:
        raise NativeKnowledgeError('Could not update the native knowledge article.') from error
    if response.status_code != 200:
        raise NativeKnowledgeError('The native knowledge service refused to update the article.')
    try:
        data = response.json()
    except ValueError as error:
        raise NativeKnowledgeError('The native knowledge service returned an invalid response.') from error
    if not isinstance(data, dict) or type(data.get('id')) is not int or data['id'] != answer_id:
        raise NativeKnowledgeError('The native knowledge service returned an unexpected article.')
    return data


def set_answer_visibility(client, *, kb_id, answer_id, visibility):
    """Set a native answer's visibility by timestamp.

    ``visibility`` is ``'public'`` (``published_at``), ``'internal'``
    (``internal_at``) or ``'archived'`` (``archived_at``). Setting one
    timestamp clears the others, so an archived answer can never
    still read as published and a published answer never still reads
    as archived. Returns the native answer record.

    Visibility goes through Zammad 7.3.0's dedicated endpoint
    ``POST .../answers/{id}/has_publishing_update``
    (``HasPublishing#has_publishing_update``), not the generic answer
    ``update`` action: a plain ``PATCH`` carrying only the visibility
    timestamps is refused by live Zammad (observed in CI run 5,
    2026-12-05; the Rails-side cause was not observable from the
    log). The endpoint permits exactly the four timestamp fields;
    ``'--now--'`` is converted to the server's current time.
    """
    field = {'public': 'published_at', 'internal': 'internal_at', 'archived': 'archived_at'}[visibility]
    payload = {'id': answer_id, 'published_at': None, 'internal_at': None, 'archived_at': None}
    payload[field] = '--now--'
    try:
        response = client.post(
            f'/api/v1/knowledge_bases/{kb_id}/answers/{answer_id}/has_publishing_update',
            json=payload,
        )
    except httpx.HTTPError as error:
        raise NativeKnowledgeError('Could not change the native article visibility.') from error
    if response.status_code != 200:
        body = (response.text or '')[:200]
        raise NativeKnowledgeError(
            'The native knowledge service refused the visibility change '
            f'(HTTP {response.status_code}: {body}).'
        )
    try:
        data = response.json()
    except ValueError as error:
        raise NativeKnowledgeError('The native knowledge service returned an invalid response.') from error
    if not isinstance(data, dict) or type(data.get('id')) is not int or data['id'] != answer_id:
        raise NativeKnowledgeError('The native knowledge service returned an unexpected article.')
    return data


def verify_visibility(assets, answer_id, expected):
    """Re-read check: the init bundle must classify the answer as expected.

    ``assets`` is a ``/api/v1/knowledge_bases/init`` bundle. This is
    the step that stops a local flag from ever standing in for native
    publication: the bridge only records ``published``/``revoked``
    after this returns True.
    """
    from .inbox import asset_rows

    answers = {row['id']: row for row in asset_rows(assets, 'KnowledgeBaseAnswer')}
    answer = answers.get(answer_id)
    if answer is None:
        return False
    return effective_visibility(answer) == expected


def translation_ids_for_answer(assets, answer_id):
    """Native translation ids for an answer, keyed by locale id."""
    from .inbox import asset_rows

    return {
        row.get('kb_locale_id'): row['id']
        for row in asset_rows(assets, 'KnowledgeBaseAnswerTranslation')
        if row.get('answer_id') == answer_id and type(row.get('id')) is int
    }
