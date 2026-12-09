#!/usr/bin/env python3
"""Print the Priyo CX channel/integration inventory (Increment 12 / 23 / 27).

Reads the registry only — no server, no database, no credentials.
Usage, from the repo root:

    python scripts/channel_inventory.py [--json]

``--json`` prints the registry (channels, integrations, marketplace
extensions, telephony providers, native platform, summary, user-supply
list) as JSON for operators.

Increment 23: the five channels that were ``missing`` (LINE, WeChat,
WeCom, X, Discord) now have test-transport adapters, and the report
adds the Social brand channels and the IM hub channels from the
registry. No channel is live-connected.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'services' / 'bridge'))

from priyo_bridge.channel_registry import (  # noqa: E402
    CHANNELS,
    IM_CHANNELS,
    INTEGRATIONS,
    SOCIAL_CHANNELS,
    ZAMMAD_NATIVE,
    integration_supply_list,
    inventory_summary,
    user_supply_list,
)
from priyo_bridge.extension_registry import (  # noqa: E402
    CATEGORIES,
    EXTENSIONS,
    TELEPHONY_PROVIDERS,
    category_counts,
)


def ecosystem_summary():
    counts = category_counts()
    families = {}
    for entry in INTEGRATIONS.values():
        families[entry['family']] = families.get(entry['family'], 0) + 1
    return {
        'extensions_total': len(EXTENSIONS),
        'categories_total': len(CATEGORIES),
        'category_registry_counts': {name: counts[name]['registry_count'] for name in CATEGORIES},
        'telephony_providers_total': len(TELEPHONY_PROVIDERS),
        'telephony_audit_named': sum(1 for p in TELEPHONY_PROVIDERS.values() if p['source'] == 'audit'),
        'integrations_by_family': families,
    }


def text_report():
    lines = ['Priyo CX — channel / integration inventory (Increment 12 / 23 / 27)', '']
    lines.append('Channels:')
    for channel, entry in CHANNELS.items():
        lines.append('  %-11s %-38s %-18s transport=%s' % (
            channel, entry['label'], entry['implementation'], entry['transport']))
    lines.append('')
    lines.append('Social brand channels:')
    for channel in sorted(SOCIAL_CHANNELS):
        entry = CHANNELS[channel]
        lines.append('  %-11s %-38s %-18s transport=%s' % (
            channel, entry['label'], entry['implementation'], entry['transport']))
    lines.append('')
    lines.append('IM hub channels:')
    for channel in sorted(IM_CHANNELS):
        entry = CHANNELS[channel]
        lines.append('  %-11s %-38s %-18s transport=%s' % (
            channel, entry['label'], entry['implementation'], entry['transport']))
    lines.append('')
    lines.append('Integrations (not chat channels):')
    for name, entry in INTEGRATIONS.items():
        lines.append('  %-14s %-16s %s' % (name, entry['implementation'], entry['label']))
    lines.append('')
    lines.append('Ecosystem (Increment 27 — marketplace registry, no live store):')
    summary = ecosystem_summary()
    lines.append('  Extensions: %d across %d categories' % (
        summary['extensions_total'], summary['categories_total']))
    lines.append('  Telephony providers: %d (%d named in the audit)' % (
        summary['telephony_providers_total'], summary['telephony_audit_named']))
    lines.append('  Integrations by family: %s' % (summary['integrations_by_family'],))
    lines.append('')
    lines.append('Platform: %s (%s)' % (ZAMMAD_NATIVE['label'], ZAMMAD_NATIVE['implementation']))
    lines.append('')
    lines.append('Summary: %s' % (inventory_summary(),))
    lines.append('')
    lines.append('What the user must still supply for each live connection:')
    for channel, items in user_supply_list().items():
        lines.append('  %s:' % channel)
        for item in items:
            lines.append('    - %s' % item)
    lines.append('')
    lines.append('What the user must still supply for each live integration:')
    for name, items in integration_supply_list().items():
        lines.append('  %s:' % name)
        for item in items:
            lines.append('    - %s' % item)
    lines.append('')
    lines.append('No channel or integration above is live-connected. Test-transport adapters never contact a provider.')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Print the Priyo CX channel inventory.')
    parser.add_argument('--json', action='store_true', help='Print the inventory as JSON.')
    args = parser.parse_args(argv)
    if args.json:
        print(json.dumps({
            'channels': CHANNELS,
            'integrations': INTEGRATIONS,
            'extensions': EXTENSIONS,
            'telephony_providers': TELEPHONY_PROVIDERS,
            'ecosystem': ecosystem_summary(),
            'platform': ZAMMAD_NATIVE,
            'summary': inventory_summary(),
            'user_supply': user_supply_list(),
            'social_channels': sorted(SOCIAL_CHANNELS),
            'im_channels': sorted(IM_CHANNELS),
            'integration_supply': integration_supply_list(),
        }, indent=2))
        return 0
    print(text_report())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
