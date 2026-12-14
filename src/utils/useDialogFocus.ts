import { useEffect, useRef } from 'react';

// 只在打开时记录触发控件，弹层内部状态变化不应抢走当前焦点。
export function useDialogFocus(open: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!open || !dialog) return;
    const previous = document.activeElement;
    const selector = 'button:enabled, a[href], summary, [tabindex="0"]';
    const controls = () => [...dialog.querySelectorAll<HTMLElement>(selector)]
      .filter(el => el.getClientRects().length > 0);
    controls()[0]?.focus({ preventScroll: true });
    const cycle = (event: KeyboardEvent) => {
      if (event.key !== 'Tab' || (event.target as Element).closest('[role="dialog"]') !== dialog) return;
      const items = controls();
      const first = items[0], last = items.at(-1);
      if (event.shiftKey ? document.activeElement === first : document.activeElement === last) {
        event.preventDefault();
        (event.shiftKey ? last : first)?.focus();
      }
    };
    dialog.addEventListener('keydown', cycle);
    return () => {
      dialog.removeEventListener('keydown', cycle);
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    };
  }, [open]);
  return ref;
}
