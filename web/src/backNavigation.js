// One history entry per transient screen. History contains random IDs only,
// never ticket details, filenames, employee names or authentication data.
export function createBackNavigation(win, report = () => {}) {
  const layers = new Map();
  let active = [], popping = false, locked = false, forced = false, restoring = false, lastUrl = win.location.href, knownLength = win.history.length || 0;
  const ids = state => Array.isArray(state?.lcLayers) ? state.lcLayers : [];
  const write = () => win.history.replaceState({...win.history.state, lcLayers: [...active]}, '', win.location.href);
  const pop = event => {
    locked = false;
    restoring = false;
    // Browsers also emit popstate when a new fragment URL is opened. That is
    // a new route, not a Back operation; let the application's hash router
    // close the previous screen. A rejected Back must never try to go forward
    // from the newest history entry.
    const sourceUrl = layers.get(active.at(-1))?.href || lastUrl;
    if (active.length && win.location.href !== sourceUrl && win.history.length > knownLength) {
      knownLength = win.history.length;
      return;
    }
    knownLength = win.history.length || knownLength;
    const target = ids(event.state);
    const removed = active.filter(id => !target.includes(id));
    if (!forced && removed.some(id => layers.get(id)?.canLeave?.() === false)) {
      event.stopImmediatePropagation();
      locked = true;
      restoring = true;
      win.history.go(Math.max(1, removed.length));
      report('back', 'canceled');
      return;
    }
    forced = false;
    if (removed.length && win.location.href === lastUrl) event.stopImmediatePropagation();
    lastUrl = win.location.href;
    active = active.filter(id => target.includes(id));
    popping = true;
    try {
      for (const id of removed.reverse()) {
        const layer = layers.get(id);
        layers.delete(id);
        if (layer && !layer.disposing) layer.onBack();
      }
    } finally { popping = false; }
    // A forward entry for an unmounted screen must not create a phantom layer.
    if (target.some(id => !active.includes(id))) write();
    if (removed.length) report('back', 'ok');
  };
  win.addEventListener('popstate', pop, true);
  return {
    register(id, onBack, canLeave, {reuseCurrent = false} = {}) {
      if (layers.has(id)) {
        Object.assign(layers.get(id), {onBack, canLeave, disposing: false});
      } else {
        layers.set(id, {onBack, canLeave, disposing: false, href: win.location.href});
        active.push(id);
        win.history[reuseCurrent ? 'replaceState' : 'pushState']({...win.history.state, lcLayers: [...active]}, '', win.location.href);
        lastUrl = win.location.href; knownLength = win.history.length || knownLength;
        report('open', 'ok');
      }
      return () => {
        const layer = layers.get(id);
        if (!layer) return;
        layer.disposing = true;
        // React StrictMode immediately re-registers the same ID.
        queueMicrotask(() => {
          if (!layers.get(id)?.disposing) return;
          let count = 0;
          while (active.length && layers.get(active.at(-1))?.disposing) {
            const closingId=active.pop();
            if(layers.get(closingId)?.href===win.location.href)count++;
            layers.delete(closingId);
          }
          if (count && !popping) { locked = true; win.history.go(-count); }
          else { if (layers.get(id)?.disposing) { layers.delete(id); active = active.filter(key => key !== id); } write(); }
        });
      };
    },
    back({force = false} = {}) {
      if (locked || !active.length) return false;
      forced = force;
      locked = true;
      win.history.back();
      return true;
    },
    hasLayers: () => active.length > 0,
    isRestoring: () => restoring,
    currentUrl: () => layers.get(active.at(-1))?.href || lastUrl,
    isTop: id => active.at(-1) === id,
    isPopping: () => popping,
    clear() { layers.clear(); active = []; locked = false; forced = false; restoring = false; lastUrl = win.location.href; knownLength = win.history.length || knownLength; write(); },
    destroy() { win.removeEventListener('popstate', pop, true); },
  };
}
