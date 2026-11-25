#!/usr/bin/env python3
"""Regenerate traceable requirement IDs from the supplied catalogue without dropping bullets."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def generate():
    catalogue = (ROOT / 'docs/FEATURE_CATALOGUE.md').read_text()
    modules = {row['id']: row for row in json.loads((ROOT / 'config/modules.json').read_text())}
    requirements, titles, counts = [], {}, {}
    current, area = None, ''
    for lineno, line in enumerate(catalogue.splitlines(), 1):
        match = re.match(r'^### (\d+)\. (.+)$', line)
        if match:
            current, title = int(match[1]), match[2]
            titles[current], counts[current], area = title, 0, ''
        elif line.startswith('#### '):
            area = line[5:]
        elif line.startswith('- ') and current is not None:
            counts[current] += 1
            requirements.append({'id': f'CX-{current:02d}-{counts[current]:03d}', 'module_id': current, 'module': titles[current], 'area': area, 'requirement': line[2:], 'catalogue_line': lineno, 'strategy_candidate': modules[current]['strategy'], 'work_package': modules[current]['package'], 'status': 'unverified', 'implementation': None, 'acceptance_test': None, 'evidence': []})
    if set(titles) != set(range(1, 35)) or set(modules) != set(titles):
        raise ValueError('Expected all 34 modules in both source catalogue and module plan.')
    result = {'schema_version': 1, 'source': 'docs/FEATURE_CATALOGUE.md', 'assessment_date': '2026-11-25', 'note': 'Strategy candidates are module-level plans, not proof of individual support. All items require explicit implementation and acceptance evidence.', 'modules': [{**modules[id], 'title': titles[id], 'requirements': counts[id]} for id in sorted(titles)], 'requirements': requirements}
    return result


def main():
    result = generate()
    (ROOT / 'docs/REQUIREMENTS.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    rows = ['# Feature gap matrix', '', 'Every catalogue bullet is retained in [REQUIREMENTS.json](REQUIREMENTS.json). All feature requirements are currently **unverified** against a running Priyo CX deployment. Strategy is a plan, not a shipped/accepted status.', '', f"Total: **34 modules, {len(result['requirements'])} requirements**. The original catalogue remains unchanged in [FEATURE_CATALOGUE.md](FEATURE_CATALOGUE.md).", '', '| Module | Requirements | Native starting point | Work still required | Package |', '| --- | ---: | --- | --- | --- |']
    for m in result['modules']:
        rows.append(f"| {m['id']}. {m['title']} | {m['requirements']} | {m['baseline']} | {m['gap']} | {m['package']} |")
    rows += ['', 'Sources and alternative evaluation: [RESEARCH.md](RESEARCH.md). Work packages and release criteria: [DELIVERY_PLAN.md](DELIVERY_PLAN.md). Individual support must be assessed per requirement; no module is counted complete because its title resembles a native feature.', '']
    (ROOT / 'docs/FEATURE_GAP_MATRIX.md').write_text('\n'.join(rows))
    print(f"Recorded {len(result['modules'])} modules and {len(result['requirements'])} requirements.")


if __name__ == '__main__':
    main()
