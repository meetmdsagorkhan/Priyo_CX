#!/usr/bin/env python3
"""Regenerate traceable requirement IDs from the supplied catalogue without dropping bullets."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Assessment fields are the only state the register carries that the
# catalogue itself does not contain. They live in docs/REQUIREMENTS.json
# (written by this script) and are carried forward on every regeneration,
# keyed by requirement id, so re-running the generator never wipes the
# recorded assessment of a requirement. Everything else about a row --
# id, module, area, requirement text, catalogue_line, strategy and work
# package -- is always rebuilt from the catalogue and modules.json, so a
# hand edit to a traceable field is still caught by
# tests/test_foundation.py::test_every_original_catalogue_bullet_is_traceable,
# which asserts the file equals generate().
ASSESSMENT_FIELDS = ('status', 'implementation', 'acceptance_test', 'evidence')
ALLOWED_STATUSES = ('unverified', 'partial', 'verified', 'accepted')


def _load_assessment_overlay():
    """Read the assessment state recorded in the current register, if any.

    Returns (reconciliation, module_gaps, requirement_assessments) where
    reconciliation is the top-level phase0_reconciliation object (or None),
    module_gaps maps module id -> recorded 'gap' narrative, and
    requirement_assessments maps requirement id -> its assessment fields.
    A missing register means no assessment has been recorded yet.
    """
    path = ROOT / 'docs/REQUIREMENTS.json'
    if not path.exists():
        return None, {}, {}
    current = json.loads(path.read_text())
    reconciliation = current.get('phase0_reconciliation')
    if reconciliation is not None and not isinstance(reconciliation, dict):
        raise ValueError('phase0_reconciliation in docs/REQUIREMENTS.json must be an object.')
    module_gaps = {}
    for row in current.get('modules', []):
        if row['id'] in module_gaps:
            raise ValueError(f"Duplicate module id {row['id']} in docs/REQUIREMENTS.json.")
        if row.get('gap') is not None:
            module_gaps[row['id']] = row['gap']
    assessments = {}
    for row in current.get('requirements', []):
        if row['id'] in assessments:
            raise ValueError(f"Duplicate requirement id {row['id']} in docs/REQUIREMENTS.json.")
        status = row.get('status', 'unverified')
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"Requirement {row['id']} has unknown status {status!r}.")
        if status != 'unverified' and (not row.get('implementation') or not row.get('evidence')):
            raise ValueError(
                f"Requirement {row['id']} is {status!r} but has no implementation note or evidence."
            )
        assessments[row['id']] = {field: row.get(field) for field in ASSESSMENT_FIELDS}
    return reconciliation, module_gaps, assessments


def generate():
    catalogue = (ROOT / 'docs/FEATURE_CATALOGUE.md').read_text()
    modules = {row['id']: row for row in json.loads((ROOT / 'config/modules.json').read_text())}
    reconciliation, module_gaps, assessments = _load_assessment_overlay()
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
            row = {'id': f'CX-{current:02d}-{counts[current]:03d}', 'module_id': current, 'module': titles[current], 'area': area, 'requirement': line[2:], 'catalogue_line': lineno, 'strategy_candidate': modules[current]['strategy'], 'work_package': modules[current]['package'], 'status': 'unverified', 'implementation': None, 'acceptance_test': None, 'evidence': []}
            if row['id'] in assessments:
                row.update(assessments[row['id']])
            requirements.append(row)
    if set(titles) != set(range(1, 35)) or set(modules) != set(titles):
        raise ValueError('Expected all 34 modules in both source catalogue and module plan.')
    unknown = set(assessments) - {row['id'] for row in requirements}
    if unknown:
        raise ValueError(
            'Assessment recorded in docs/REQUIREMENTS.json for requirement(s) no longer in '
            f'the catalogue: {sorted(unknown)}. Remove the stale assessment instead of '
            'silently dropping it.'
        )
    result = {'schema_version': 1, 'source': 'docs/FEATURE_CATALOGUE.md', 'assessment_date': '2026-11-25', 'note': 'Strategy candidates are module-level plans, not proof of individual support. All items require explicit implementation and acceptance evidence.'}
    if reconciliation is not None:
        # Inserted here (after 'note') to keep the regenerated file
        # byte-identical to the register Phase 0 recorded.
        result['phase0_reconciliation'] = reconciliation
    result['modules'] = [{**modules[id], 'title': titles[id], 'requirements': counts[id], 'gap': module_gaps.get(id, modules[id]['gap'])} for id in sorted(titles)]
    result['requirements'] = requirements
    return result


def main():
    result = generate()
    (ROOT / 'docs/REQUIREMENTS.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    counts = {}
    for row in result['requirements']:
        counts[row['status']] = counts.get(row['status'], 0) + 1
    status_line = ', '.join(f"{counts.get(status, 0)} {status}" for status in ('partial', 'verified', 'accepted', 'unverified'))
    rows = ['# Feature gap matrix', '', f"Every catalogue bullet is retained in [REQUIREMENTS.json](REQUIREMENTS.json). Current assessment: **{status_line}**. Partial means implemented behaviour exists with cited evidence; it is not acceptance. Strategy is a plan, not a shipped/accepted status.", '', f"Total: **34 modules, {len(result['requirements'])} requirements**. The original catalogue remains unchanged in [FEATURE_CATALOGUE.md](FEATURE_CATALOGUE.md).", '', '| Module | Requirements | Native starting point | Work still required | Package |', '| --- | ---: | --- | --- | --- |']
    for m in result['modules']:
        rows.append(f"| {m['id']}. {m['title']} | {m['requirements']} | {m['baseline']} | {m['gap']} | {m['package']} |")
    rows += ['', 'Sources and alternative evaluation: [RESEARCH.md](RESEARCH.md). Work packages and release criteria: [DELIVERY_PLAN.md](DELIVERY_PLAN.md). Individual support must be assessed per requirement; no module is counted complete because its title resembles a native feature.', '']
    (ROOT / 'docs/FEATURE_GAP_MATRIX.md').write_text('\n'.join(rows))
    print(f"Recorded {len(result['modules'])} modules and {len(result['requirements'])} requirements.")


if __name__ == '__main__':
    main()
