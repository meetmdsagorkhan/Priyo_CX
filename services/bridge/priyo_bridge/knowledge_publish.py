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
  ``content_attributes: {body}``) and
  ``PATCH /api/v1/knowledge_bases/{kb_id}/answers/{answer_id}`` to edit
  it, including its visibility timestamps. Zammad supports one
  knowledge base per system, so the knowledge-base id is discovered
  from the locales endpoint, never hard-coded as a content id.
* The bridge's own native qualification (``scripts/test_native.py``)
  creates answers with ``KnowledgeBase::Answer.create!`` and flips
  visibility with ``answer.update!(published_at: ...)`` — the same
  fields this module sets over HTTP.

What is NOT claimed: this module has never been observed against a
live Zammad 7.3.0. There is no official OpenAPI contract for the
knowledge-base endpoints, and the exact PATCH payload acceptance
(and the ``knowledge_base.editor`` permission enforcement on it) is
unverified on this VM — no Docker, no native Zammad here. The module
is therefore written fail-closed and every step is verified before
the bridge records anything as published:

* approval is a separate, earlier step (``knowledge_author`` refuses
  to publish a draft whose status is not ``approved``);
* the native create and the visibility PATCH must both return 2xx
  with the expected fields, and the published state is then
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
"""
import httpx

from .db import utcnow
from .knowledge_visibility import effective_visibility

KNOWLEDGE_BASE_ID = 1  # Zammad supports one knowledge base per system; see module docstring.


class NativeKnowledgeError(Exception):
    """The native knowledge API did not complete a publication step."""


def _stamp():
    return utcnow().isoformat().replace('+00:00', 'Z')


def resolve_locale_ids(client, kb_id=KNOWLEDGE_BASE_ID):
    """Map locale codes (``en-us``, ``bn``) to native kb-locale ids.

    Locale ids are discovered at runtime from
    ``GET /api/v1/knowledge_bases/{kb_id}`` (``kb_locales``), never
    hard-coded: the ids are installation data, not a contract.
    """
    try:
        response = client.get(f'/api/v1/knowledge_bases/{kb_id}')
    except httpx.HTTPError as error:
        raise NativeKnowledgeError('Could not read the native knowledge base.') from error
    if response.status_code != 200:
        raise NativeKnowledgeError('Could not read the native knowledge base.')
    try:
        locales = response.json().get('kb_locales')
    except ValueError as error:
        raise NativeKnowledgeError('The native knowledge base returned an invalid response.') from error
    if not isinstance(locales, list):
        raise NativeKnowledgeError('The native knowledge base returned no locales.')
    mapping = {}
    for row in locales:
        if isinstance(row, dict) and type(row.get('id')) is int and isinstance(row.get('locale'), str):
            mapping[row['locale']] = row['id']
    if not mapping:
        raise NativeKnowledgeError('The native knowledge base returned no locales.')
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
    """
    field = {'public': 'published_at', 'internal': 'internal_at', 'archived': 'archived_at'}[visibility]
    payload = {'published_at': None, 'internal_at': None, 'archived_at': None, field: _stamp()}
    try:
        response = client.patch(f'/api/v1/knowledge_bases/{kb_id}/answers/{answer_id}', json=payload)
    except httpx.HTTPError as error:
        raise NativeKnowledgeError('Could not change the native article visibility.') from error
    if response.status_code != 200:
        raise NativeKnowledgeError('The native knowledge service refused the visibility change.')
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
