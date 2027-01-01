import { useEffect, useRef, useState, type ReactNode } from 'react';

interface Props {
  label: string;
  visible: boolean;
  back: () => void;
  className: string;
  children: ReactNode;
}

// The load prompt and the directory must hand off the same scroll lock and focus.
export function VersionDialog({ label, visible, back, className, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    if (!visible || unavailable) return;
    const node = dialog.current!;
    const trigger = document.activeElement;
    try {
      node.showModal();
    } catch {
      // Some embedded browsers have no modal API. Leave the catalog usable.
      setUnavailable(true);
      return;
    }
    // The catalog clips horizontal overflow on html, so a body lock alone
    // doesn't reach the viewport. Leave any enclosing editor's locks intact.
    const acquired = [document.documentElement, document.body]
      .filter(element => !element.classList.contains('overflow-hidden'));
    for (const element of acquired) element.classList.add('overflow-hidden');
    return () => {
      // Back hides the mounted list for Forward. An open nested dialog would
      // otherwise keep the document inert even after its parent is hidden.
      for (const child of Array.from(node.querySelectorAll('dialog')).reverse()) {
        if (child.open) child.close();
      }
      node.close();
      for (const element of acquired) element.classList.remove('overflow-hidden');
      // The loading dialog may already be detached when its cleanup runs.
      if (!node.isConnected && trigger instanceof HTMLElement && trigger.isConnected)
        trigger.focus({ preventScroll: true });
    };
  }, [visible, unavailable]);

  if (unavailable) return visible && <VersionUnavailable back={back} />;
  return <dialog ref={dialog} aria-label={label} onCancel={e => { e.preventDefault(); back(); }}
    className={className}>{children}</dialog>;
}

export function VersionUnavailable({ back }: { back: () => void }) {
  return <div className="mx-auto flex w-full max-w-[1360px] flex-wrap items-center gap-2 px-4 py-2 text-sm sm:px-6">
    <p role="alert">暂时无法打开查询，请尝试用其他浏览器访问。</p>
    <button type="button" autoFocus onClick={() => back()} onKeyDown={e => { if (e.key === 'Escape') back(); }}
      className="min-h-11 cursor-pointer px-3 font-semibold text-[var(--accent)]">返回</button>
  </div>;
}
