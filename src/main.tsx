import { StrictMode } from 'react';
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App.tsx';

const early = document.querySelector<HTMLInputElement>('#early-search');
function mount() {
  // Let the IME commit its final input event before replacing the native search box.
  if (early?.dataset.composing && document.activeElement === early) {
    const resume = () => {
      early.removeEventListener('compositionend', resume);
      early.removeEventListener('focusout', resume);
      requestAnimationFrame(mount);
    };
    early.addEventListener('compositionend', resume);
    early.addEventListener('focusout', resume);
    return;
  }
  const focused = early && document.activeElement === early;
  const query = early?.value ?? '';
  const start = early?.selectionStart ?? query.length;
  const end = early?.selectionEnd ?? start;
  const root = createRoot(document.getElementById('root')!);
  const app = <StrictMode><App initialQuery={query} /></StrictMode>;
  if (!early || early.parentElement?.hidden) return root.render(app);
  // Keep the final read and DOM replacement in one task so a late keystroke cannot fall between them.
  flushSync(() => root.render(app));
  if (!focused) return;
  const search = document.querySelector<HTMLInputElement>('#catalog-search');
  search?.focus({ preventScroll: true });
  search?.setSelectionRange(start, end);
}

const style = document.querySelector<HTMLLinkElement>('#catalog-style');
if (!style) {
  mount();
} else {
  // Some browsers finish the module before the stylesheet. Keep the searchable
  // panel and its manual retry link until the full theme actually applies, including on cache hits.
  const styled = () => !!getComputedStyle(document.documentElement).getPropertyValue('--bg-canvas').trim();
  if (styled()) mount();
  else style.addEventListener('load', () => { if (styled()) mount(); }, { once: true });
}
