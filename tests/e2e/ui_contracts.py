"""Read-only Workspace UI, Route, Shell, Safety, and Design-Token Contract Verifier."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
from typing import Iterable

import yaml


class PendingUIContractError(AssertionError):
    """Raised when a planned UI route/surface/API wiring is not yet implemented."""


class RouteNotWiredError(PendingUIContractError):
    """Raised when an expected SPA hash route or component mapping is missing."""


class EndpointNotWiredError(PendingUIContractError):
    """Raised when an expected Bridge /cx/... API path is not yet wired into UI."""


@dataclass
class ContractResult:
    name: str
    passed: bool
    details: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def raise_for_failure(self) -> None:
        if not self.passed:
            raise AssertionError(f'[{self.name}] ' + '; '.join(self.details))


class UIContractChecker:
    """Verifies design tokens, shell invariants, routes, component states, and safety contracts."""

    FORBIDDEN_HEXES = frozenset({
        '#2465d1',
        '#253650',
        '#2e6ed5',
        '#3978e2',
        '#2c6bd3',
        '#22334f',
    })

    # Narrow documented allowlist for existing brand mark SVG and luminance contrast math.
    # widgetTypes.ts also carries the four dark widget token values
    # (DARK-SPEC.md §5 S14): the widget's --widget-* variables are
    # inline styles, so they cannot come from the CSS token sheet.
    HEX_FILE_ALLOWLIST: dict[str, set[str]] = {
        'Operations.tsx': {'#fff', '#b4dbbc'},
        'widgetTypes.ts': {'#000000', '#ffffff', '#5cc394', '#132a1e', '#c8dccd', '#062015'},
    }

    DEFAULT_STATEFUL_COMPONENTS: tuple[str, ...] = (
        'App.tsx',
        'TicketDesk.tsx',
        'LiveChatPanel.tsx',
        'Operations.tsx',
        'Customers.tsx',
        'Knowledge.tsx',
        'Reports.tsx',
        'CustomerPortal.tsx',
        'NewPortalRequest.tsx',
        'PortalCommunity.tsx',
        'WidgetAdmin.tsx',
        'SupportWidget.tsx',
        'VisitorChat.tsx',
    )

    def __init__(self, repo_root: Path | None = None) -> None:
        if repo_root is None:
            repo_root = Path(__file__).resolve().parents[2]
        self.repo_root = Path(repo_root)
        self.workspace_dir = self.repo_root / 'apps' / 'workspace'
        self.src_dir = self.workspace_dir / 'src'
        self.public_dir = self.workspace_dir / 'public'

    def _read_src(self, filename: str) -> str:
        path = self.src_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f'Missing workspace source file: {path}')
        return path.read_text(encoding='utf-8')

    def _all_tsx_files(self) -> list[Path]:
        return sorted(self.src_dir.glob('*.tsx'))

    def _all_ts_and_tsx_files(self) -> list[Path]:
        return sorted(list(self.src_dir.glob('*.tsx')) + list(self.src_dir.glob('*.ts')))

    # 1. Design tokens & immutability
    def parse_design_md_colors(self) -> dict[str, str]:
        design_md = self.repo_root / 'DESIGN.md'
        text = design_md.read_text(encoding='utf-8')
        match = re.match(r'^---\n([\s\S]*?)\n---', text)
        if not match:
            raise AssertionError('DESIGN.md does not contain YAML frontmatter.')
        data = yaml.safe_load(match.group(1))
        colors = data.get('colors') if isinstance(data, dict) else None
        if not isinstance(colors, dict) or not colors:
            raise AssertionError('DESIGN.md frontmatter missing colors mapping.')
        return {str(k): str(v).lower() for k, v in colors.items()}

    def parse_design_tokens_css(self) -> dict[str, str]:
        tokens_css = self._read_src('design-tokens.css')
        # Light block only: the dark block below re-declares the same
        # --cx-color-* names under html[data-theme="dark"], and a whole-
        # file parse would let the dark values overwrite the light ones.
        light_css = tokens_css.split('html[data-theme="dark"]', 1)[0]
        parsed: dict[str, str] = {}
        for key, value in re.findall(r'--cx-color-([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))\s*;', light_css):
            parsed[key] = value.lower()
        return parsed

    def parse_design_md_colors_dark(self) -> dict[str, str]:
        design_md = self.repo_root / 'DESIGN.md'
        text = design_md.read_text(encoding='utf-8')
        match = re.match(r'^---\n([\s\S]*?)\n---', text)
        if not match:
            raise AssertionError('DESIGN.md does not contain YAML frontmatter.')
        data = yaml.safe_load(match.group(1))
        colors = data.get('colors_dark') if isinstance(data, dict) else None
        if not isinstance(colors, dict) or not colors:
            raise AssertionError('DESIGN.md frontmatter missing colors_dark mapping.')
        return {str(k): str(v).lower() for k, v in colors.items()}

    def parse_design_tokens_css_dark(self) -> dict[str, str]:
        tokens_css = self._read_src('design-tokens.css')
        parts = tokens_css.split('html[data-theme="dark"]', 1)
        if len(parts) < 2:
            return {}
        parsed: dict[str, str] = {}
        for key, value in re.findall(r'--cx-color-([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))\s*;', parts[1]):
            parsed[key] = value.lower()
        return parsed

    def check_design_tokens_sync(self, run_node_check: bool = True) -> ContractResult:
        details: list[str] = []
        try:
            expected = self.parse_design_md_colors()
            actual = self.parse_design_tokens_css()
        except Exception as exc:
            return ContractResult('design_tokens_sync', False, [str(exc)])

        # 37 tokens since the redesign added colors.scrim (Batch 1) to the
        # 36 the checker was written against.
        if len(expected) != 37:
            details.append(f'Expected 37 tokens in DESIGN.md, found {len(expected)}.')
        if expected != actual:
            missing = sorted(set(expected) - set(actual))
            extra = sorted(set(actual) - set(expected))
            mismatched = sorted(k for k in set(expected) & set(actual) if expected[k] != actual[k])
            if missing:
                details.append(f'Missing in design-tokens.css: {missing}')
            if extra:
                details.append(f'Extra in design-tokens.css: {extra}')
            if mismatched:
                details.append(f'Mismatched values: {mismatched}')

        # Dark block: same keys, DESIGN.md colors_dark: values.
        expected_dark = self.parse_design_md_colors_dark()
        actual_dark = self.parse_design_tokens_css_dark()
        if len(expected_dark) != 37:
            details.append(f'Expected 37 dark tokens in DESIGN.md, found {len(expected_dark)}.')
        if set(expected_dark) != set(expected):
            details.append('colors_dark: keys do not match colors: keys.')
        if expected_dark != actual_dark:
            missing = sorted(set(expected_dark) - set(actual_dark))
            extra = sorted(set(actual_dark) - set(expected_dark))
            mismatched = sorted(k for k in set(expected_dark) & set(actual_dark) if expected_dark[k] != actual_dark[k])
            if missing:
                details.append(f'Missing in dark block of design-tokens.css: {missing}')
            if extra:
                details.append(f'Extra in dark block of design-tokens.css: {extra}')
            if mismatched:
                details.append(f'Mismatched dark values: {mismatched}')

        if run_node_check:
            script = self.repo_root / 'scripts' / 'design-tokens.mjs'
            proc = subprocess.run(
                ['node', str(script), '--check'],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                details.append(f'design-tokens.mjs --check exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()}')

        return ContractResult('design_tokens_sync', not details, details)

    def assert_design_tokens_synced(self, run_node_check: bool = True) -> None:
        self.check_design_tokens_sync(run_node_check=run_node_check).raise_for_failure()

    def check_design_files_clean(self) -> ContractResult:
        git_dir = self.repo_root / '.git'
        if not git_dir.exists():
            return ContractResult('design_files_clean', True, warnings=['Not a git checkout; skipping git diff check.'])
        proc = subprocess.run(
            [
                'git',
                'diff',
                '--',
                'DESIGN.md',
                'apps/workspace/src/design-system.css',
                'apps/workspace/src/design-tokens.css',
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return ContractResult('design_files_clean', False, [f'git diff failed: {proc.stderr.strip()}'])
        if proc.stdout.strip():
            return ContractResult(
                'design_files_clean',
                False,
                ['Immutable design files have uncommitted modifications in git diff.'],
            )
        return ContractResult('design_files_clean', True)

    # 2. Routes, evergreen shell & InboxNavigation
    def check_routes(self) -> ContractResult:
        details: list[str] = []
        app_tsx = self._read_src('App.tsx')
        required_app = (
            '#portal',
            '#widget-admin',
            '#knowledge',
            '#reports',
            '#operations',
            '#customers',
            'legacyChatRedirect',
            '#tickets/new',
            '#tickets',
            '<CustomerPortal',
            '<TicketDesk',
            '<NewTicket',
            '<Customers',
            '<Knowledge',
            '<Reports',
            '<Operations',
            '<WidgetAdmin',
        )
        for token in required_app:
            if token not in app_tsx:
                details.append(f'App.tsx missing route/component token: {token}')

        portal_tsx = self._read_src('CustomerPortal.tsx')
        for token in ('#portal?new=1', '#portal?tab=community', 'NewPortalRequest', 'PortalCommunity'):
            if token not in portal_tsx:
                details.append(f'CustomerPortal.tsx missing route/component token: {token}')

        widget_tsx = self._read_src('SupportWidget.tsx')
        for token in ('VisitorChat', 'WidgetTicket', 'WidgetKnowledge', "'chat'", "'ticket'", "'knowledge'"):
            if token not in widget_tsx:
                details.append(f'SupportWidget.tsx missing widget mode token: {token}')

        if not (self.workspace_dir / 'widget.html').is_file():
            details.append('apps/workspace/widget.html is missing.')
        if not (self.workspace_dir / 'index.html').is_file():
            details.append('apps/workspace/index.html is missing.')

        return ContractResult('routes', not details, details)

    def check_evergreen_shell(self) -> ContractResult:
        details: list[str] = []
        app_tsx = self._read_src('App.tsx')
        portal_tsx = self._read_src('CustomerPortal.tsx')
        design_system_css = self._read_src('design-system.css')
        widget_entry = self._read_src('widget-entry.tsx')
        topbar_tsx = self._read_src('TopBar.tsx')
        topnav_css = self._read_src('ui-topnav.css')

        if "@import './design-tokens.css';" not in design_system_css and '@import "./design-tokens.css";' not in design_system_css:
            details.append('design-system.css must import ./design-tokens.css')

        # Phase 8 (decision U2): the legacy desk.css theme was deleted.
        # The contract is now that nothing imports it and the evergreen
        # shell renders from design-system.css alone.
        if "'./desk.css'" in app_tsx or "'./desk.css'" in widget_entry:
            details.append('desk.css was removed in Phase 8; App.tsx and widget-entry.tsx must not import it')
        if "'./design-system.css'" not in app_tsx:
            details.append('App.tsx must import ./design-system.css')

        if "'./design-system.css'" not in widget_entry:
            details.append('widget-entry.tsx must import ./design-system.css')

        # Layout redesign round 2 (Dec 2026): the agent shell lost its
        # left vertical product rail. TopBar is now the product
        # navigation, so the agent App renders desk-shell / desk-stage /
        # skip-workspace with no desk-rail; the customer portal keeps
        # its own rail and is checked separately below.
        for cls in ('desk-shell', 'desk-stage', 'skip-workspace'):
            if cls not in app_tsx:
                details.append(f'App.tsx missing evergreen shell class: {cls}')
        if 'desk-rail' in app_tsx:
            details.append('App.tsx still renders the removed product rail (desk-rail)')
        if 'topnav-nav' not in topbar_tsx:
            details.append('TopBar.tsx missing the top navigation row (topnav-nav)')
        if '.desk-shell:not(.customer-portal){grid-template:minmax(0,1fr)/minmax(0,1fr)' not in topnav_css:
            details.append('ui-topnav.css missing the single-column shell override')

        for cls in ('desk-shell', 'desk-rail', 'desk-stage', 'skip-workspace'):
            if cls not in portal_tsx:
                details.append(f'CustomerPortal.tsx missing shell class: {cls}')

        if not re.search(r'\.desk-shell\s*\{[^}]*60px\s+minmax\(0,\s*1fr\)', design_system_css):
            details.append('design-system.css missing 60px rail grid definition on .desk-shell')

        return ContractResult('evergreen_shell', not details, details)

    def assert_shell_invariants(self) -> None:
        self.check_evergreen_shell().raise_for_failure()
        self.check_inbox_navigation().raise_for_failure()
        self.check_no_forbidden_patterns().raise_for_failure()

    def check_inbox_navigation(self) -> ContractResult:
        details: list[str] = []
        nav_tsx = self._read_src('InboxNavigation.tsx')
        desk_tsx = self._read_src('TicketDesk.tsx')
        panel_tsx = self._read_src('LiveChatPanel.tsx')
        sources_ts = self._read_src('ticketSources.ts')
        ds_css = self._read_src('design-system.css')

        for token in (
            'inbox-channel-group',
            '#tickets?view=all&source=',
            'aria-current',
            'ticketSources',
            'Ticket views',
            'Channels',
            'Departments',
        ):
            if token not in nav_tsx:
                details.append(f'InboxNavigation.tsx missing expected token: {token}')

        # Increment 10: live chat is a channel filter of the unified inbox,
        # not a separate screen, so no separate #tickets/chat link may remain.
        if '#tickets/chat' in nav_tsx:
            details.append('InboxNavigation.tsx must not link the separate #tickets/chat route; Live chat is a ticketSources channel filter')

        if '<InboxNavigation' not in desk_tsx:
            details.append('TicketDesk.tsx must render <InboxNavigation .../>')
        if '<LiveChatPanel' not in desk_tsx:
            details.append('TicketDesk.tsx must render <LiveChatPanel .../> when the Live chat channel filter is on')
        if "source==='chat'" not in desk_tsx:
            details.append('TicketDesk.tsx must switch to the live-chat panel when source is chat')
        for token in ('live-chat-queue', 'Accept next conversation', 'Waiting conversations', 'live-chat-uncertain', 'Visitor details'):
            if token not in panel_tsx:
                details.append(f'LiveChatPanel.tsx missing expected token: {token}')
        for token in ("'chat'", "'Live chat'", '#tickets?view=all&source=chat'):
            if token not in sources_ts:
                details.append(f'ticketSources.ts missing expected token: {token}')
        if '.inbox-channel-group .inbox-folder-link.active' not in ds_css:
            details.append('design-system.css missing .inbox-channel-group .inbox-folder-link.active styling for the selected channel')

        return ContractResult('inbox_navigation', not details, details)

    # 3. Forbidden patterns & icons/notices
    def check_no_forbidden_patterns(self) -> ContractResult:
        details: list[str] = []

        # Check all TSX/TS/HTML files for restored .desk-global top toolbar
        files_to_scan = self._all_ts_and_tsx_files() + [
            self.workspace_dir / 'index.html',
            self.workspace_dir / 'widget.html',
        ]
        for path in files_to_scan:
            if not path.is_file():
                continue
            text = path.read_text(encoding='utf-8')
            if 'desk-global' in text or 'desk-ticket-toolbar' in text:
                details.append(f'{path.name} contains forbidden rejected toolbar selector (desk-global / desk-ticket-toolbar).')

            lowered = text.lower()
            for bad_hex in self.FORBIDDEN_HEXES:
                if bad_hex in lowered:
                    details.append(f'{path.name} contains forbidden rejected palette color {bad_hex}.')

        # Check raw hex / rgb / hsl literals and inline style color overrides in TSX/TS
        hex_re = re.compile(r'#[0-9a-fA-F]{3,8}\b')
        func_color_re = re.compile(r'\b(?:rgb|rgba|hsl|hsla)\s*\(', re.IGNORECASE)
        inline_color_style_re = re.compile(
            r'style=\{\{[^}]*\b(?:color|background|backgroundColor|borderColor|fill|stroke)\s*:',
            re.IGNORECASE,
        )

        for path in self._all_ts_and_tsx_files():
            text = path.read_text(encoding='utf-8')
            allowed_hexes = {h.lower() for h in self.HEX_FILE_ALLOWLIST.get(path.name, set())}
            for match in hex_re.finditer(text):
                found = match.group(0).lower()
                if found not in allowed_hexes:
                    details.append(f'{path.name} contains raw hex color literal {found} outside allowlist.')
            if func_color_re.search(text):
                details.append(f'{path.name} contains raw rgb()/hsl() color literal.')
            if inline_color_style_re.search(text):
                details.append(f'{path.name} contains inline style={{...}} color override.')

        # Check new/non-legacy CSS files (exclude legacy desk.css and styles.css)
        for css_name in ('portal.css', 'design-tokens.css', 'design-system.css', 'widget.css'):
            css_path = self.src_dir / css_name
            if not css_path.is_file():
                continue
            css_text = css_path.read_text(encoding='utf-8')
            for bad_hex in self.FORBIDDEN_HEXES:
                if bad_hex in css_text.lower():
                    details.append(f'{css_name} contains forbidden rejected palette color {bad_hex}.')
            if css_name == 'portal.css':
                raw_hexes = hex_re.findall(css_text)
                if raw_hexes:
                    details.append(f'portal.css contains raw hex colors instead of --cx-* tokens: {raw_hexes[:5]}')

        return ContractResult('no_forbidden_patterns', not details, details)

    def check_icons_and_notices(self) -> ContractResult:
        details: list[str] = []
        app_tsx = self._read_src('App.tsx')
        portal_tsx = self._read_src('CustomerPortal.tsx')
        ops_tsx = self._read_src('Operations.tsx')
        channel_icon = self._read_src('ChannelIcon.tsx')
        brand_paths = self._read_src('brandPaths.ts')

        if 'lucide-react' not in app_tsx:
            details.append('App.tsx should use lucide-react utility icons.')
        if 'aria-hidden="true"' not in channel_icon and "aria-hidden='true'" not in channel_icon:
            details.append('ChannelIcon.tsx brand icons must set aria-hidden="true".')
        if 'whatsapp' not in (channel_icon + brand_paths) or 'facebook' not in brand_paths or 'telegram' not in brand_paths:
            details.append('ChannelIcon.tsx / brandPaths.ts missing expected channel icon vector paths.')

        for asset in ('brand-icons-provenance.json', 'third-party-notices.txt'):
            if not (self.public_dir / asset).is_file():
                details.append(f'Missing public notice/provenance asset: apps/workspace/public/{asset}')

        # UI redesign (DESIGN-SPEC §7): the agent desk no longer navigates to
        # the raw .txt file — App.tsx and Operations.tsx link to the in-app
        # #notices route, which fetches the file and offers it as a Download
        # inside the page. The file itself must stay reachable from that view.
        # The customer portal has no #notices route, so it keeps the raw link
        # (new tab) as the zero-risk interim.
        notices_tsx = self._read_src('NoticesView.tsx')
        for name, content in (('App.tsx', app_tsx), ('Operations.tsx', ops_tsx)):
            if '#notices' not in content:
                details.append(f'{name} must link to the in-app #notices view')
        if 'third-party-notices.txt' not in portal_tsx:
            details.append('CustomerPortal.tsx must link to third-party-notices.txt')
        if 'third-party-notices.txt' not in notices_tsx or 'Download (.txt)' not in notices_tsx:
            details.append('NoticesView.tsx must fetch third-party-notices.txt and offer it as a Download')

        return ContractResult('icons_and_notices', not details, details)

    # 4. Component states, uncertain-write safety, draft isolation & responsive/motion CSS
    def _has_state(self, text: str, state: str) -> bool:
        if state == 'loading':
            return any(tok in text for tok in ('role="status"', "role='status'", 'aria-busy', 'loading', 'Loading', 'booting', 'Checking'))
        if state == 'empty':
            return any(tok in text for tok in (
                'desk-empty', 'empty-state', 'portal-empty', 'live-chat-empty',
                'No ', 'unavailable', 'offline', '!settings', 'results?.length===0',
            ))
        if state == 'error':
            return 'role="alert"' in text or "role='alert'" in text
        if state == 'disabled':
            return 'disabled' in text or 'aria-disabled' in text
        if state == 'uncertain':
            return any(tok in text for tok in ('uncertain', 'request_id', 'requestId', 'self_written', 'pending'))
        raise ValueError(f'Unknown UI state check: {state}')

    def check_component_states(
        self,
        components: Iterable[str] | None = None,
        required_states: tuple[str, ...] = ('loading', 'empty', 'error', 'disabled'),
    ) -> ContractResult:
        details: list[str] = []
        targets = list(components) if components is not None else list(self.DEFAULT_STATEFUL_COMPONENTS)

        for filename in targets:
            path = self.src_dir / filename
            if not path.is_file():
                details.append(f'Missing component file: {filename}')
                continue
            text = path.read_text(encoding='utf-8')
            # App.tsx is the top-level shell/auth wrapper; child views own empty/disabled controls.
            states_for_file = (
                tuple(s for s in required_states if s not in ('empty', 'disabled'))
                if filename == 'App.tsx'
                else required_states
            )
            for state in states_for_file:
                if not self._has_state(text, state):
                    details.append(f'{filename} missing mandatory UI state handling for "{state}".')

        return ContractResult('component_states', not details, details)

    def check_uncertain_write_recovery(self) -> ContractResult:
        details: list[str] = []
        types_ts = self._read_src('types.ts')
        for token in ('AbortController', 'X-Priyo-Request', 'may have been saved'):
            if token not in types_ts:
                details.append(f'types.ts missing single-attempt uncertain-write safety token: {token}')
        if re.search(r'\bfor\s*\([^)]*retry|\bwhile\s*\([^)]*retry', types_ts, re.IGNORECASE):
            details.append('types.ts must never auto-retry ambiguous writes.')

        mutators: dict[str, tuple[str, ...]] = {
            'TicketDesk.tsx': ('request_id', 'uncertain', 'checkSend'),
            'NewTicket.tsx': ('request_id', 'uncertain', '/desk/ticket-requests/'),
            'NewCustomer.tsx': ('request_id', 'uncertain', '/desk/customer-requests/'),
            'CustomerPortal.tsx': ('request_id', 'uncertain', '/messages/'),
            'NewPortalRequest.tsx': ('request_id', 'receipt', '/portal/ticket-requests/', 'Check saved result'),
            'LiveChatPanel.tsx': ('pending', 'live-chat-uncertain'),
            'VisitorChat.tsx': ('unconfirmed', 'Check history'),
        }
        for filename, tokens in mutators.items():
            text = self._read_src(filename)
            for tok in tokens:
                if tok not in text:
                    details.append(f'{filename} missing uncertain-write recovery token: {tok}')

        return ContractResult('uncertain_write_recovery', not details, details)

    def check_public_private_isolation(self, run_node_tests: bool = False) -> ContractResult:
        details: list[str] = []
        draft_ts = self._read_src('draftText.ts')
        desk_tsx = self._read_src('TicketDesk.tsx')
        saved_tsx = self._read_src('SavedReplies.tsx')
        new_ticket_tsx = self._read_src('NewTicket.tsx')

        for token in ('restoreDraftMode', 'canChangeDraftMode'):
            if token not in draft_ts:
                details.append(f'draftText.ts missing {token}')
        if 'canChangeDraftMode' not in desk_tsx or 'internalDraft' not in desk_tsx:
            details.append('TicketDesk.tsx must enforce canChangeDraftMode and internalDraft isolation.')
        if 'restricted' not in saved_tsx or "mode==='note'" not in saved_tsx:
            details.append('SavedReplies.tsx must enforce internal/restricted knowledge isolation.')
        if 'privateDraft' not in new_ticket_tsx:
            details.append('NewTicket.tsx must enforce privateDraft isolation.')

        if run_node_tests:
            proc = subprocess.run(
                ['npm', '--prefix', 'apps/workspace', 'test'],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode != 0:
                details.append(f'npm --prefix apps/workspace test failed ({proc.returncode}): {(proc.stderr or proc.stdout).strip()}')

        return ContractResult('public_private_isolation', not details, details)

    def assert_private_public_isolation(self, run_node_tests: bool = False) -> None:
        self.check_public_private_isolation(run_node_tests=run_node_tests).raise_for_failure()

    def check_responsive_and_motion_css(self) -> ContractResult:
        details: list[str] = []
        ds_css = self._read_src('design-system.css')
        portal_css = self._read_src('portal.css')
        widget_css = self._read_src('widget.css')

        if 'prefers-reduced-motion' not in ds_css:
            details.append('design-system.css missing prefers-reduced-motion media query.')
        for css_name, css_text in (('design-system.css', ds_css), ('portal.css', portal_css), ('widget.css', widget_css)):
            if '44px' not in css_text:
                details.append(f'{css_name} missing 44px touch-target rule.')

        return ContractResult('responsive_and_motion_css', not details, details)

    # 5. Aggregate & per-module helpers
    def check_all(self, run_node_checks: bool = True) -> list[ContractResult]:
        return [
            self.check_design_tokens_sync(run_node_check=run_node_checks),
            self.check_design_files_clean(),
            self.check_routes(),
            self.check_evergreen_shell(),
            self.check_inbox_navigation(),
            self.check_no_forbidden_patterns(),
            self.check_icons_and_notices(),
            self.check_component_states(),
            self.check_uncertain_write_recovery(),
            self.check_public_private_isolation(run_node_tests=run_node_checks),
            self.check_responsive_and_motion_css(),
        ]

    def assert_all(self, run_node_checks: bool = True) -> None:
        results = self.check_all(run_node_checks=run_node_checks)
        failures = [r for r in results if not r.passed]
        if failures:
            msg = ' | '.join(f'{r.name}: {"; ".join(r.details)}' for r in failures)
            raise AssertionError(f'UI contract check(s) failed: {msg}')

    def assert_route_contract(
        self,
        route_hash: str,
        expected_component: str,
        required_states: tuple[str, ...] = ('loading', 'empty', 'error', 'disabled'),
    ) -> ContractResult:
        router_sources = '\n'.join(
            self._read_src(name)
            for name in ('App.tsx', 'Operations.tsx', 'CustomerPortal.tsx', 'SupportWidget.tsx')
            if (self.src_dir / name).is_file()
        )
        comp_filename = expected_component if expected_component.endswith('.tsx') else f'{expected_component}.tsx'
        comp_name = comp_filename[:-4]
        if route_hash not in router_sources or comp_name not in router_sources:
            raise RouteNotWiredError(f'Route "{route_hash}" -> <{comp_name}/> is not yet wired in workspace routers.')
        comp_path = self.src_dir / comp_filename
        if not comp_path.is_file():
            raise RouteNotWiredError(f'Expected component file {comp_filename} for route "{route_hash}" does not exist.')
        state_res = self.check_component_states([comp_filename], required_states=required_states)
        state_res.raise_for_failure()
        return ContractResult(f'route:{route_hash}', True)

    def assert_api_wired(self, path_fragment: str) -> ContractResult:
        # Frontend calls api('/desk/...') which prefixes '/priyo/cx', so accept with or without '/cx'
        normalized = path_fragment[3:] if path_fragment.startswith('/cx/') else path_fragment
        for path in self._all_ts_and_tsx_files():
            text = path.read_text(encoding='utf-8')
            if path_fragment in text or normalized in text:
                return ContractResult(f'api_wired:{path_fragment}', True)
        raise EndpointNotWiredError(f'Bridge endpoint "{path_fragment}" is not yet wired into apps/workspace/src/.')

    def check_module_ui_surface(
        self,
        module_id: str,
        required_patterns: Iterable[str],
        *,
        raise_pending: bool = False,
    ) -> ContractResult:
        corpus = '\n'.join(p.read_text(encoding='utf-8') for p in self._all_ts_and_tsx_files())
        missing = [pat for pat in required_patterns if pat not in corpus]
        if missing:
            if raise_pending:
                raise PendingUIContractError(f'{module_id} UI surface missing planned patterns: {missing}')
            return ContractResult(f'module_ui:{module_id}', False, [f'Missing patterns: {missing}'])
        return ContractResult(f'module_ui:{module_id}', True)

    def assert_module_ui_surface(self, module_id: str, required_patterns: Iterable[str]) -> ContractResult:
        return self.check_module_ui_surface(module_id, required_patterns, raise_pending=True)
