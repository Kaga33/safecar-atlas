import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../index.css';
import { TeamDesk } from './components/TeamDesk';
import { createRequest, Problem, teamBase, type Identity, type RequestTeam } from './teamSession';
import { Members } from './teamMembers';

export type { RequestTeam } from './teamSession';
const button =
  'min-h-11 cursor-pointer rounded-sm border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50 disabled:opacity-50';
function Team({ initial, onExit }: { initial: Identity; onExit: (message: string) => void }) {
  const [me, setMe] = useState(initial);
  const [manage, setManage] = useState(false);
  const [error, setError] = useState('');
  const dirty = useRef(false);
  const leave = () => !dirty.current || confirm('尚有未保存的内容，确定要离开吗？');
  const api: RequestTeam = createRequest(me, onExit);
  useEffect(() => {
    const verify = () => {
      if (!document.hidden)
        void api<Identity>('session')
          .then((v) => {
            if (
              v.csrf !== me.csrf ||
              v.user.id !== me.user.id ||
              v.user.generation !== me.user.generation ||
              v.user.role !== me.user.role
            )
              onExit('已切换登录，请重新进入');
            else if (v.base !== teamBase) onExit('目录已更新，请刷新页面');
            else if (v.user.name !== me.user.name) setMe((current) => (current === me ? v : current));
          })
          .catch(() => {});
    };
    const interval = setInterval(verify, 45000);
    const expiry = setTimeout(
      () => onExit('会话已到期，请重新登录'),
      Math.max(0, me.expires * 1000 - Date.now()),
    );
    function warn(e: BeforeUnloadEvent) {
      if (dirty.current) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    document.addEventListener('visibilitychange', verify);
    window.addEventListener('pageshow', verify);
    window.addEventListener('beforeunload', warn);
    return () => {
      clearInterval(interval);
      clearTimeout(expiry);
      document.removeEventListener('visibilitychange', verify);
      window.removeEventListener('pageshow', verify);
      window.removeEventListener('beforeunload', warn);
    };
  }, [me]);
  const admin = me.user.role === 'admin';
  return (
    <div className="workbench min-h-dvh bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="border-b border-slate-300 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <h1 className="flex items-center gap-2 font-bold">
            <span className="border-l-4 border-[var(--accent)] pl-2">车安图鉴</span>
            <span className="text-sm font-normal text-slate-600">团队工作台</span>
          </h1>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="max-w-40 truncate">
              {me.user.name} · {admin ? '管理员' : '编辑'}
            </span>
            {admin && (
              <button
                className={button}
                onClick={() => {
                  if (leave()) {
                    dirty.current = false;
                    setManage(!manage);
                  }
                }}
              >
                {manage ? '返回工作台' : '成员管理'}
              </button>
            )}
            <button
              className={button}
              onClick={async () => {
                if (!leave()) return;
                try {
                  await api('logout', {});
                  onExit('已退出工作台');
                } catch (e) {
                  if (!(e instanceof Problem && (e.status === 401 || e.status === 419))) {
                    setError('未能确认退出，请检查网络再试');
                  }
                }
              }}
            >
              退出
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-5xl p-3 sm:p-5">
        {error && <p role="alert">{error}</p>}
        {manage && admin ? <Members api={api} dirty={dirty} /> : <TeamDesk api={api} me={me} dirty={dirty} />}
      </main>
    </div>
  );
}
export function mountTeam(initial: Identity, onExit: (message: string) => void) {
  const root = createRoot(document.getElementById('root')!);
  let closed = false;
  function close(message: string) {
    if (closed) return;
    closed = true;
    // Remove the private view and its listeners before showing the native login form.
    root.unmount();
    onExit(message);
  }
  root.render(<Team initial={initial} onExit={close} />);
}
