#!/usr/bin/env python3
"""Print the Priyo CX channel/integration inventory (Increment 12).

Reads the registry only — no server, no database, no credentials.
Usage, from the repo root:

    python scripts/channel_inventory.py [--json]

``--json`` prints the registry (channels, integrations, native
platform, summary, user-supply list) as JSON for operators.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'services' / 'bridge'))

from priyo_bridge.channel_registry import (  # noqa: E402
    CHANNELS,
    INTEGRATIONS,
    ZAMMAD_NATIVE,
    inventory_summary,
    user_supply_list,
)


def text_report():
    lines = ['Priyo CX — channel / integration inventory (Increment 12)', '']
    lines.append('Channels:')
    for channel, entry in CHANNELS.items():
        lines.append('  %-11s %-38s %-18s transport=%s' % (
            channel, entry['label'], entry['implementation'], entry['transport']))
    lines.append('')
    lines.append('Integrations (not chat channels):')
    for name, entry in INTEGRATIONS.items():
        lines.append('  %-14s %-16s %s' % (name, entry['implementation'], entry['label']))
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
    lines.append('No channel above is live-connected. Test-transport adapters never contact a provider.')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Print the Priyo CX channel inventory.')
    parser.add_argument('--json', action='store_true', help='Print the inventory as JSON.')
    args = parser.parse_args(argv)
    if args.json:
        print(json.dumps({
            'channels': CHANNELS,
            'integrations': INTEGRATIONS,
            'platform': ZAMMAD_NATIVE,
            'summary': inventory_summary(),
            'user_supply': user_supply_list(),
        }, indent=2))
        return 0
    print(text_report())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
