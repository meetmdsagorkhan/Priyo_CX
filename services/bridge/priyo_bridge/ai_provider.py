"""Pluggable AI provider interface for the grounded copilot (Phase 6).

BLOCKER — no live provider has been chosen. There is no live LLM
provider behind this interface yet: no provider credentials exist,
no vendor has been selected, and no data-handling policy (residency,
retention, logging) has been supplied by the user. Do NOT invent one.

Providers available here:
* ``deterministic`` (default) — the existing deterministic grounded
  matching over authorised sources. Cost is always zero: no model
  call is made, no tokens are counted, no ticket data leaves the
  bridge. This is the default until a provider is chosen.
* ``fake`` — a clearly-labelled test double used only by tests and
  the evaluation corpus. It never contacts a network, never uses
  credentials, and its output is labelled as test model output.
  It must never be selected in a production deployment.

A real provider (for example an OpenAI/Anthropic/Bedrock-style
client) is added later as a new ``AIProvider`` subclass behind this
same interface, once the user supplies: (1) the provider and model,
(2) how the API key is stored (never in chat, never in the repo —
via the Secure Vault / connector flow), and (3) the data-handling
policy (what ticket data may leave Priyo, residency, retention).
Until then ``resolve_provider`` refuses every other name with
``UnconfiguredProviderError`` (HTTP 409 from the copilot endpoint).

Every suggestion produced through this interface is labelled
``model_output`` — never a verified fact — carries its sources /
citations, and requires human acceptance before use. No AI write
happens without policy approval and a reversible audit record.
"""
import re
from dataclasses import dataclass, field

CARD_PATTERN = re.compile(r'\b(?:\d[ -]*?){13,19}\b')
CITATION_PATTERN = re.compile(r'\[source:(\d+)\]')

MODEL_OUTPUT_LABEL = 'model_output'
DEFAULT_PROVIDER = 'deterministic'
TEST_PROVIDER = 'fake'


class UnconfiguredProviderError(ValueError):
    """Raised when a provider name has no configured implementation."""

    def __init__(self, name: str):
        super().__init__(
            f"No AI provider '{name}' is configured. No live LLM provider "
            "has been chosen and no API credentials have been supplied; "
            "use 'deterministic' (default, grounded matching, zero cost) "
            "or 'fake' (tests only) until the user chooses a provider and "
            "supplies a data-handling policy."
        )
        self.name = name


@dataclass
class ProviderResult:
    """One provider generation: draft plus grounding and cost evidence."""

    draft: str
    sources: list[dict] = field(default_factory=list)
    provider: str = DEFAULT_PROVIDER
    model: str = 'deterministic-grounded-matching'
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0

    @property
    def cost(self) -> dict:
        return {
            'prompt_tokens': self.prompt_tokens,
            'completion_tokens': self.completion_tokens,
            'calls': self.calls,
        }


def redact(text: str) -> str:
    return CARD_PATTERN.sub('[REDACTED-NUMBER]', text)


def check_grounded(draft: str, sources: list[dict]) -> dict:
    """Grounding report for a draft: citations must resolve to authorised sources.

    Returns ``{'grounded': bool, 'problems': [...]}``. A draft is
    grounded when every ``[source:<id>]`` citation it carries names
    one of the authorised sources, and when no card-number-like
    sequence survives in it (redaction must already have happened).
    A draft with no citations is not grounded — it has no evidence.
    """
    problems: list[str] = []
    known = {str(s.get('id')) for s in sources}
    cited = CITATION_PATTERN.findall(draft or '')
    if not cited:
        problems.append('no citations: draft cites no authorised source')
    for cid in cited:
        if cid not in known:
            problems.append(f'citation [source:{cid}] is not an authorised source')
    if draft and draft != redact(draft):
        problems.append('draft contains an unredacted card-number-like sequence')
    return {'grounded': not problems, 'problems': problems, 'citations': cited}


class AIProvider:
    """Interface every copilot provider implements."""

    name = 'base'
    model = 'base'

    def generate(self, query: str, sources: list[dict]) -> ProviderResult:
        raise NotImplementedError


class DeterministicProvider(AIProvider):
    """Default provider: deterministic grounded matching, zero cost.

    Builds the draft strictly from excerpts of the authorised
    sources (approved knowledge articles / approved macros). No
    model is called, no tokens are counted, no data leaves the
    bridge. Each excerpt carries a ``[source:<id>]`` citation so
    grounding can be checked mechanically.
    """

    name = DEFAULT_PROVIDER
    model = 'deterministic-grounded-matching'

    def generate(self, query: str, sources: list[dict]) -> ProviderResult:
        parts = []
        for source in sources:
            excerpt = redact((source.get('excerpt') or '').strip())
            if not excerpt:
                continue
            parts.append(f"[source:{source.get('id')}] {source.get('title')}:\n{excerpt}")
        return ProviderResult(
            draft='\n\n'.join(parts),
            sources=[{k: v for k, v in s.items() if k != 'excerpt'} for s in sources],
            provider=self.name,
            model=self.model,
            prompt_tokens=0,
            completion_tokens=0,
            calls=0,
        )


class FakeProvider(AIProvider):
    """Test-only provider double. Never contacts a network.

    Produces a clearly-labelled canned model-style draft from the
    same authorised sources, with citations, and reports fixed
    token counts so the evaluation cost dashboard has something
    deterministic to aggregate. It is not a real model and must
    never be selected outside tests / the evaluation corpus.
    """

    name = TEST_PROVIDER
    model = 'fake-test-provider-v1'

    def generate(self, query: str, sources: list[dict]) -> ProviderResult:
        parts = []
        for source in sources:
            excerpt = redact((source.get('excerpt') or '').strip())
            if not excerpt:
                continue
            parts.append(f"[source:{source.get('id')}] {source.get('title')}:\n{excerpt}")
        body = '\n\n'.join(parts)
        draft = (
            '[FakeProvider — test model output, not a verified fact]\n'
            + (body or 'No authorised source matched this request.')
        )
        # Fixed, deterministic token accounting for tests / eval runs.
        prompt_tokens = max(1, len(query) // 4)
        completion_tokens = max(1, len(draft) // 4)
        return ProviderResult(
            draft=draft,
            sources=[{k: v for k, v in s.items() if k != 'excerpt'} for s in sources],
            provider=self.name,
            model=self.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            calls=1,
        )


def resolve_provider(name: str | None) -> AIProvider:
    """Resolve a provider name to an implementation.

    ``None`` / ``''`` selects the deterministic default. Any name
    other than ``deterministic`` / ``fake`` raises
    :class:`UnconfiguredProviderError`: there is no live provider
    until the user chooses one.
    """
    selected = (name or DEFAULT_PROVIDER).strip().lower()
    if selected == DEFAULT_PROVIDER:
        return DeterministicProvider()
    if selected == TEST_PROVIDER:
        return FakeProvider()
    raise UnconfiguredProviderError(selected)
