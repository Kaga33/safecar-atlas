import { Component, useEffect, useRef, useState, type ComponentProps } from 'react';
import { WORKBENCH_ENABLED } from '../workbench/workbenchSwitch';
import { VersionDialog, VersionUnavailable } from './VersionDialog';

type BrowserModule = Pick<typeof import('./VersionBrowser'), 'PublicVersionBrowser'>;
type Browser = BrowserModule['PublicVersionBrowser'];

export function versionRetryUrl(path: string | undefined, attempt: number) {
  if (!path || !/^\/assets\/VersionBrowser-[\w-]+\.js$/.test(path)) throw Error('版本查询资源路径无效');
  return path + '?retry=' + attempt;
}

async function requestBrowser(attempt: number): Promise<BrowserModule> {
  if (!attempt) return import('./VersionBrowser');
  // Native import() caches failures by URL, even after the network recovers.
  const url = import.meta.env.DEV ? '/src/components/VersionBrowser.tsx?retry=' + attempt :
    versionRetryUrl(document.querySelector<HTMLMetaElement>('meta[name="atlas-version-browser"]')?.content, attempt);
  const chunk = await import(/* @vite-ignore */ url);
  // The local editor also imports VersionBrowser statically. Rollup then
  // exposes its namespace under a generated export name in the shared chunk.
  if (WORKBENCH_ENABLED && !chunk.PublicVersionBrowser) {
    const matches = Object.values(chunk).filter((value): value is BrowserModule =>
      !!value && typeof value === 'object' && 'PublicVersionBrowser' in value &&
      typeof value.PublicVersionBrowser === 'function');
    if (matches.length === 1) return matches[0];
  }
  return chunk;
}

// Share in-flight requests across StrictMode, Back and reopening. Cache only
// the component, never a session's search, selected rows or snapshot.
export function createBrowserLoader(request = requestBrowser) {
  let pending: Promise<Browser> | undefined;
  let ready: Browser | undefined;
  let attempt = 0;
  async function load() {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(Error('版本查询加载超时')), 10000);
    });
    try {
      // import() cannot be cancelled. A late response must not replace a newer request.
      const module = await Promise.race([request(attempt++), timeout]);
      if (typeof module.PublicVersionBrowser !== 'function') throw Error('版本查询组件不可用');
      ready = module.PublicVersionBrowser;
      return ready;
    } finally {
      clearTimeout(timer);
    }
  }
  return {
    get ready() { return ready; },
    load: () => ready ? Promise.resolve(ready) : pending ??= load().finally(() => { pending = undefined; }),
  };
}

const browserLoader = createBrowserLoader();
type EntryProps = ComponentProps<Browser> & { loader?: typeof browserLoader };

// Reset with the navigation session. A rendering error in this optional view
// must not unmount the searchable catalog or discard the current comparison.
export class VersionBrowserEntry extends Component<EntryProps> {
  state = { unavailable: false };
  static getDerivedStateFromError() { return { unavailable: true }; }

  render() {
    const { navigation } = this.props;
    if (this.state.unavailable) return navigation.page !== 'closed' && <VersionUnavailable back={navigation.back} />;
    return <VersionQuery {...this.props} />;
  }
}

function VersionQuery({ loader = browserLoader, initialQuery, ...props }: EntryProps) {
  // Freeze the launch term before the lazy import, including retries and Forward.
  const [launchQuery] = useState(initialQuery);
  const [View, setView] = useState<Browser | 'loading' | 'failed'>(() => loader.ready ?? 'loading');
  const open = props.navigation.page !== 'closed';
  useEffect(() => {
    if (!open || View !== 'loading') return;
    let active = true;
    loader.load().then(
      browser => { if (active) setView(() => browser); },
      () => { if (active) setView('failed'); },
    );
    return () => { active = false; };
  }, [View, open, loader]);

  // Keep an already loaded list mounted for Forward, including its scroll position.
  if (typeof View === 'function') return <View {...props} initialQuery={launchQuery} />;
  if (!open) return null;
  return <LoadDialog failed={View === 'failed'} back={props.navigation.back} retry={() => setView('loading')} />;
}

function LoadDialog({ failed, back, retry }: { failed: boolean; back: () => void; retry: () => void }) {
  const returnButton = useRef<HTMLButtonElement>(null);
  return <VersionDialog label="查送测记录" visible back={back}
    className="m-auto w-[calc(100%-2rem)] max-w-sm rounded-[4px] bg-[var(--bg-surface)] p-4 text-sm text-[var(--text-primary)] backdrop:bg-black/40">
    <h2 className="text-base font-bold">查送测记录</h2>
    <p role="status" className="mt-2 text-[var(--text-secondary)]">
      {failed ? '加载失败，请检查网络后重试。仍打不开时可刷新页面，刷新会清空筛选条件。' : '正在加载送测记录与车系资料…'}
    </p>
    <div className="mt-4 flex flex-wrap justify-end gap-2">
      <button type="button" ref={returnButton} onClick={() => back()}
        className="min-h-11 cursor-pointer rounded-[2px] border border-[var(--border-default)] px-3 font-medium hover:bg-[var(--bg-subtle)]">
        返回车型列表
      </button>
      {failed && <button type="button" onClick={() => { returnButton.current?.focus({ preventScroll: true }); retry(); }}
        className="min-h-11 cursor-pointer rounded-[2px] bg-[var(--accent)] px-4 font-semibold text-white">
        重新加载
      </button>}
    </div>
  </VersionDialog>;
}
