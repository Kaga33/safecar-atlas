import { useRef, useState, type ReactNode } from 'react';
import { CloseIcon } from './Icons';

// Keep secondary information on the card without stretching the other columns.
// Native dialogs also work inside the version browser. Keep details accessible without showModal.
export function CardNote({ label, title, children, className = 'card-link', defer = false }: {
  label: ReactNode;
  title: string;
  children: ReactNode;
  className?: string;
  defer?: boolean;
}) {
  // Long shared explanations are only needed in the card that was opened.
  const [loaded, setLoaded] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  function open() {
    const node = dialog.current!;
    if (node.open) return;
    if (defer) setLoaded(true);
    node.scrollTop = 0;
    try {
      node.showModal();
    } catch {
      node.setAttribute('open', '');
      node.querySelector('button')?.focus();
    }
  }
  function close() {
    const node = dialog.current!;
    if (typeof node.close === 'function') node.close();
    else node.removeAttribute('open');
    trigger.current?.focus({ preventScroll: true });
  }
  return <>
    <button ref={trigger} type="button" className={className} aria-haspopup="dialog" title={title} onClick={open}>
      {label}
    </button>
    <dialog ref={dialog} className="card-note" aria-label={title}
      onCancel={event => {
        // React also sends cancel to the parent version dialog unless stopped here.
        event.preventDefault();
        event.stopPropagation();
        close();
      }}
      onClick={event => { if (event.target === event.currentTarget) close(); }}>
      <div>
        <header>
          <h3>{title}</h3>
          <button type="button" onClick={close} aria-label="关闭说明"><CloseIcon /></button>
        </header>
        <div className="card-note-text">{(!defer || loaded) && children}</div>
        <footer><button type="button" onClick={close}>知道了</button></footer>
      </div>
    </dialog>
  </>;
}
