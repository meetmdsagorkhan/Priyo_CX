(() => {
  const script = document.currentScript;
  if (!script || !script.src || document.querySelector('[data-priyo-support-frame]')) return;

  const source = new URL('widget.html', script.src);
  source.searchParams.set('parent', location.origin);
  const frame = document.createElement('iframe');
  frame.src = source.href;
  frame.title = 'Priyo support';
  frame.dataset.priyoSupportFrame = '';
  frame.referrerPolicy = 'strict-origin';
  frame.allow = 'storage-access';
  frame.style.cssText = 'position:fixed;bottom:8px;right:8px;border:0;background:transparent;z-index:2147483000;display:none;max-width:calc(100vw - 16px);max-height:calc(100dvh - 16px)';
  function resize(event) {
    if (event.origin !== source.origin || event.source !== frame.contentWindow || event.data?.type !== 'priyo-support:resize') return;
    const {state, position} = event.data;
    if (!['closed', 'open', 'hidden'].includes(state)) return;
    frame.style.display = state === 'hidden' ? 'none' : 'block';
    frame.style.width = state === 'open' ? '420px' : '250px';
    frame.style.height = state === 'open' ? '640px' : '74px';
    frame.style.left = position === 'left' ? '8px' : 'auto';
    frame.style.right = position === 'left' ? 'auto' : '8px';
  }
  window.addEventListener('message', resize);
  (document.body || document.documentElement).append(frame);
})();
