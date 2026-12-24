(() => {
  // Priyo support widget loader. Diagnostics rule (audit D66/D67): this
  // loader NEVER fails silently. Every failure mode logs a console error
  // with the reason and stamps data-priyo-support-state on the script and
  // frame so installer tooling can see it, while visitors are not shown
  // a broken panel. A visible fallback link is opt-in only:
  // window.priyoSupport = {fallback: 'link'} before this script.
  const script = document.currentScript ||
    document.querySelector('script[src*="widget.js"][data-priyo-support]') ||
    document.querySelector('script[src*="/widget.js"]');
  function fail(reason, detail) {
    console.error('[Priyo widget] ' + reason + (detail ? ' ' + detail : ''));
    if (script) {
      script.dataset.priyoSupportState = 'failed';
      script.dataset.priyoSupportReason = reason;
    }
    document.documentElement.dataset.priyoSupportState = 'failed';
  }
  if (!script || !script.src) {
    fail('loader script not found.',
      'Install the snippet as a plain script tag (not bundled or injected without a src) so the widget can find its own address.');
    return;
  }
  if (document.querySelector('[data-priyo-support-frame]')) {
    console.warn('[Priyo widget] already installed on this page; the duplicate snippet was ignored.');
    script.dataset.priyoSupportState = 'duplicate';
    return;
  }
  script.dataset.priyoSupportState = 'loading';

  const source = new URL('widget.html', script.src);
  source.searchParams.set('parent', location.origin);
  const settings = window.priyoSupport && typeof window.priyoSupport === 'object' ? window.priyoSupport : {};
  let user = settings.user === undefined ? undefined : settings.user;

  // Last-seen detection ping (image beacon: no CORS, fires even when the
  // iframe is blocked, so a wrong-origin install is visible in the
  // widget admin instead of silent). Origin + state only, no visitor data.
  try {
    const ping = new Image();
    ping.src = new URL('/priyo/cx/widget/ping.gif', script.src).href +
      '?origin=' + encodeURIComponent(location.origin) + '&state=loaded';
  } catch (e) { /* detection is best-effort; the watchdog below still reports */ }

  const frame = document.createElement('iframe');
  frame.src = source.href;
  frame.title = 'Priyo support';
  frame.dataset.priyoSupportFrame = '';
  frame.dataset.priyoSupportState = 'loading';
  frame.referrerPolicy = 'strict-origin';
  frame.allow = 'storage-access';
  frame.style.cssText = 'position:fixed;bottom:8px;right:8px;border:0;background:transparent;z-index:2147483000;display:none;max-width:calc(100vw - 16px);max-height:calc(100dvh - 16px)';

  let settled = false;
  function fallback() {
    if (settings.fallback !== 'link' || document.querySelector('[data-priyo-support-fallback]')) return;
    const link = document.createElement('a');
    link.dataset.priyoSupportFallback = '';
    link.href = new URL('/priyo/workspace/widget.html', script.src).href;
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = 'Support';
    link.style.cssText = 'position:fixed;bottom:16px;right:16px;z-index:2147483000;padding:10px 16px;border-radius:999px;background:#196e4b;color:#fff;font:600 14px system-ui,sans-serif;text-decoration:none;box-shadow:0 4px 14px rgba(0,0,0,.25)';
    (document.body || document.documentElement).append(link);
  }
  // Watchdog: covers widget.html blocked by frame-ancestors (wrong or
  // unlisted origin), a host CSP frame-src rule, a challenged/blocked
  // widget host, a blocked JS asset, and a parent-origin mismatch —
  // all of which previously left a hidden frame and silence forever.
  const watchdog = setTimeout(() => {
    if (settled) return;
    frame.dataset.priyoSupportState = 'failed';
    fail('widget did not start within 8 seconds.',
      'Check: (1) this exact origin (' + location.origin + ') is on the allowed-origins list in the widget settings — scheme and host must match, www and non-www are different; ' +
      '(2) the widget is published; (3) this page\'s Content-Security-Policy allows frame-src ' + source.origin + '; ' +
      '(4) ' + source.origin + ' is reachable and not blocked by a bot challenge for script/iframe requests.');
    fallback();
  }, 8000);
  frame.addEventListener('error', () => {
    if (settled) return;
    frame.dataset.priyoSupportState = 'failed';
    fail('widget frame failed to load from ' + source.origin + '.',
      'Check the allowed origins in the widget settings and that the widget host is reachable.');
    fallback();
  });

  // Signed visitors: set window.priyoSupport = {user: {identifier, hash, name, email}} before this script, or call
  // window.priyoSupport.identify(user) later (null forgets it). `hash` is HMAC-SHA256 of the identifier with the
  // secret from Setup, computed on the website's server; never put the secret in the page.
  function tell() {
    if (user !== undefined && frame.contentWindow) frame.contentWindow.postMessage({type: 'priyo-support:identify', user}, source.origin);
  }
  settings.identify = (next) => { user = next === undefined ? null : next; tell(); };
  window.priyoSupport = settings;
  function resize(event) {
    if (event.origin !== source.origin || event.source !== frame.contentWindow) return;
    if (event.data?.type === 'priyo-support:ready') {
      frame.dataset.priyoSupportState = 'ready';
      script.dataset.priyoSupportState = 'ready';
      tell();
      return;
    }
    if (event.data?.type === 'priyo-support:diagnostic') {
      // The widget itself reports why it is hidden (unpublished, no
      // visitor actions, config unreachable) — surface it, never swallow.
      const reason = String(event.data.reason || 'unknown');
      console.warn('[Priyo widget] hidden: ' + reason + (event.data.detail ? ' ' + String(event.data.detail) : ''));
      frame.dataset.priyoSupportState = 'hidden';
      frame.dataset.priyoSupportReason = reason;
      script.dataset.priyoSupportState = 'hidden';
      script.dataset.priyoSupportReason = reason;
      settled = true;
      clearTimeout(watchdog);
      return;
    }
    if (event.data?.type !== 'priyo-support:resize') return;
    const {state, position} = event.data;
    if (!['closed', 'open', 'hidden'].includes(state)) return;
    settled = true;
    clearTimeout(watchdog);
    frame.dataset.priyoSupportState = state;
    script.dataset.priyoSupportState = state;
    frame.style.display = state === 'hidden' ? 'none' : 'block';
    // Mobile: the open panel is full-screen; desktop keeps the card size.
    frame.style.width = state === 'open' ? 'min(420px, calc(100vw - 16px))' : 'min(320px, calc(100vw - 16px))';
    frame.style.height = state === 'open' ? 'min(640px, calc(100dvh - 16px))' : '120px';
    frame.style.left = position === 'left' ? '8px' : 'auto';
    frame.style.right = position === 'left' ? 'auto' : '8px';
  }
  window.addEventListener('message', resize);
  (document.body || document.documentElement).append(frame);
})();
