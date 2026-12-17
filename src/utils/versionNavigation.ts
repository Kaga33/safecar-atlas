import { useEffect, useState } from 'react';

type Child = 'compare' | 'detail';
type Page = 'closed' | 'list' | Child;
type Snapshot = { session: number; page: Page };

let sequence = Date.now();

// Only a marker goes into session history. Filters, selections, candidates and
// scroll positions live in the mounted React tree, never in URLs or storage.
export function versionNavigation(history: Pick<History, 'state' | 'pushState' | 'replaceState' | 'back'>,
  render: (snapshot: Snapshot) => void, privatePreview = false) {
  let session = 0;
  let page: Page = 'closed';
  let pending: ReturnType<typeof setTimeout> | undefined;
  let listPushed = false;
  let childPushed = false;
  let baseUrl: string | undefined;

  function display(next: Page) {
    if (next === 'closed' && (privatePreview || !listPushed)) session = 0;
    page = next;
    render({ session, page });
  }

  function current(): Page {
    const mark = history.state?.atlasVersions;
    if (!session || mark?.session !== session) return 'closed';
    const next = mark.page;
    return next === 'list' || next === 'compare' || next === 'detail' ? next : 'closed';
  }

  function push(next: Exclude<Page, 'closed'>, url?: string) {
    try {
      // A workbench preview may sit inside a guarded version application.
      const parent = history.state?.versionDialog ? { versionDialog: true } : {};
      history.pushState({ ...parent, atlasVersions: { session, page: next } }, '', url);
      return current() === next;
    } catch {
      // A restricted WebView can still use the in-page controls.
      return false;
    }
  }

  function cancelPending() {
    clearTimeout(pending);
    pending = undefined;
  }

  function sync() {
    cancelPending();
    const next = current();
    if (next !== page) display(next);
  }

  function open() {
    if (page !== 'closed' || pending) return;
    session = ++sequence;
    baseUrl = globalThis.window?.location.href;
    listPushed = push('list');
    display('list');
  }

  function enter(child: Child, url?: string) {
    if (page !== 'list' || pending) return false;
    childPushed = listPushed && push(child, url);
    display(child);
    return true;
  }

  // Never pop a direct link or another dialog's entry. Some embedded browsers
  // silently ignore back(). Fall back locally without issuing a second back.
  function back(onLocalClose?: () => void) {
    if (pending || page === 'closed') return;
    const from = page;
    function locally() {
      if (pushed && current() === from) {
        // Traversal failed after a successful push. Retire our marker and
        // remove any stale ?car= before continuing with local transitions.
        listPushed = false;
        try {
          history.replaceState(history.state?.versionDialog ? { versionDialog: true } : null, '', baseUrl);
        } catch { /* The host may also forbid replacing the current URL. */ }
      }
      display(from === 'list' ? 'closed' : 'list');
      onLocalClose?.();
    }
    const pushed = page === 'list' ? listPushed : childPushed;
    if (pushed && current() === page) {
      pending = setTimeout(() => {
        pending = undefined;
        if (current() === from) locally();
        else {
          sync();
          onLocalClose?.();
        }
      }, 900);
      try {
        history.back();
        return;
      } catch {
        cancelPending();
      }
    }
    locally();
  }
  return { open, enter, back, sync, cancelPending };
}

export function useVersionNavigation({ privatePreview = false, onTraverse }: {
  privatePreview?: boolean; onTraverse?: () => void;
} = {}) {
  const [snapshot, setSnapshot] = useState<Snapshot>({ session: 0, page: 'closed' });
  const [navigation] = useState(() => versionNavigation(globalThis.window?.history, setSnapshot, privatePreview));
  useEffect(() => {
    if (!snapshot.session && !onTraverse) return;
    // Apply the URL drawer and the version dialog in the same React update.
    // Separate popstate listeners can mount both scroll locks on forward.
    function traverse() {
      navigation.sync();
      onTraverse?.();
    }
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) traverse();
    };
    window.addEventListener('popstate', traverse);
    window.addEventListener('pageshow', restore);
    return () => {
      navigation.cancelPending();
      window.removeEventListener('popstate', traverse);
      window.removeEventListener('pageshow', restore);
    };
  }, [navigation, snapshot.session, onTraverse]);
  return { ...snapshot, open: navigation.open, enter: navigation.enter, back: navigation.back };
}

export type VersionNavigation = Pick<ReturnType<typeof useVersionNavigation>, 'page' | 'enter' | 'back'>;
