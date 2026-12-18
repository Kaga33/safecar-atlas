import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../index.css';
import { TeamDesk } from './components/TeamDesk';
import { Problem, record, teamBase, validIdentity, type Identity } from './teamContract';
import { Members } from './teamMembers';

export type RequestTeam = <T>(path: string, body?: unknown) => Promise<T>;
const button =
  'min-h-11 cursor-pointer rounded-sm border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50 disabled:opacity-50';
const primary =
  'min-h-11 cursor-pointer rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50';
const panel = 'rounded-sm border border-slate-300 bg-white p-4 sm:p-6';

function Team() {
  const [me, setMe] = useState<Identity | null>(null);
  const [checking, setChecking] = useState(true);
  const [manage, setManage] = useState(false);
  const [error, setError] = useState('');
  const dirty = useRef(false);
  const login = new URLSearchParams(location.search).get('login');
  const leave = () => !dirty.current || confirm('尚有未保存的内容，确定要离开吗？');
  function locked(message: string) {
    dirty.current = false;
    setMe(null);
    setManage(false);
    setError(message);
  }
  const api: RequestTeam = async <T,>(path: string, body?: unknown) => {
    const headers = new Headers();
    if (me) headers.set('X-CSRF-Token', me.csrf);
    if (body !== undefined) headers.set('Content-Type', 'application/json');
    let response: Response;
    try {
      response = await fetch('/api/' + path, {
        method: body === undefined ? 'GET' : 'POST',
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.timeout(15000),
      });
    } catch {
      throw new Problem('连接中断，请恢复网络后核对进度', 0);
    }
    // Lock even if an intermediary replaced the authentication response with HTML.
    if (response.status === 401 || response.status === 419) {
      const message = me ? '账号状态已变化，请重新登录' : '请先登录';
      locked(me ? message : '');
      throw new Problem(message, response.status);
    }
    const result: unknown = await response.json().catch(() => null);
    if (!response.ok && record(result) && typeof result.error === 'string') {
      throw new Problem(result.error, response.status);
    }
    if (
      !response.ok ||
      !(path === 'members' ? Array.isArray(result) : record(result)) ||
      (path === 'session' && !validIdentity(result)) ||
      (path === 'logout' && (!record(result) || result.ok !== true))
    ) {
      throw new Problem('未收到完整回复，请稍后核对进度', 0);
    }
    return result as T;
  };
  useEffect(() => {
    api<Identity>('session')
      .then((v) => {
        if (v.base !== teamBase) {
          locked('目录已更新，请刷新页面');
          return;
        }
        history.replaceState(null, '', '/');
        setMe(v);
      })
      .catch((e) => {
        if (e.message !== '请先登录') setError(e.message);
      })
      .finally(() => setChecking(false));
  }, []);
  useEffect(() => {
    if (!me) return;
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
              locked('已切换登录，请重新进入');
            else if (v.base !== teamBase) locked('目录已更新，请刷新页面');
            else if (v.user.name !== me.user.name) setMe((current) => (current === me ? v : current));
          })
          .catch(() => {});
    };
    const interval = setInterval(verify, 45000);
    const expiry = setTimeout(
      () => locked('会话已到期，请重新登录'),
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
  const admin = me?.user.role === 'admin';
  return (
    <div className="workbench min-h-dvh bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="border-b border-slate-300 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <h1 className="flex items-center gap-2 font-bold">
            <span className="border-l-4 border-[var(--accent)] pl-2">车安图鉴</span>
            <span className="text-sm font-normal text-slate-600">团队工作台</span>
          </h1>
          {me && (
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
                    locked('已退出工作台');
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
          )}
        </div>
      </header>
      <main className="mx-auto max-w-5xl p-3 sm:p-5">
        {checking ? (
          <p role="status">正在核对登录状态…</p>
        ) : !me ? (
          <section className={panel + ' mx-auto mt-[10vh] max-w-md space-y-5'}>
            <p className="text-xs font-semibold tracking-widest text-[var(--accent)]">SAFECAR ATLAS</p>
            <h2 className="text-2xl font-bold">登录团队工作台</h2>
            <p className="text-sm leading-6 text-slate-600">
              仅限站长开通的账号。登录后可提交车型资料、查看团队草稿与跟进审核。采纳的建议不会自动发布。
            </p>
            {(error || login) && (
              <p role="status" className="text-sm text-amber-900">
                {error || (login === 'denied' ? '账号未开通或已停用，请联系站长' : '登录未完成，请重试')}
              </p>
            )}
            <form action="/auth/login" method="post">
              <button className={primary + ' w-full'}>使用团队账号登录</button>
            </form>
            <a className="inline-block text-sm text-[var(--accent)]" href="https://www.safecar.dpdns.org/">
              返回车安图鉴主站
            </a>
          </section>
        ) : (
          <>
            {error && <p role="alert">{error}</p>}
            {manage && admin ? (
              <Members api={api} dirty={dirty} />
            ) : (
              <TeamDesk api={api} me={me} dirty={dirty} />
            )}
          </>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById('root')!).render(<Team />);
