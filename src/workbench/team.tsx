import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../index.css';
import { TeamDesk } from './components/TeamDesk';
import { teamBase, type Identity, type Member } from './teamContract';

export type RequestTeam = <T>(path: string, body?: unknown) => Promise<T>;
const button =
  'min-h-11 cursor-pointer rounded-sm border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50 disabled:opacity-50';
const primary =
  'min-h-11 cursor-pointer rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50';
const input = 'min-w-0 w-full rounded-sm border border-slate-400 px-3 text-base';
const panel = 'rounded-sm border border-slate-300 bg-white p-4 sm:p-6';

function Members({ api }: { api: RequestTeam }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [saved, setSaved] = useState('');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  async function load(body?: unknown) {
    setError('');
    setSaved('');
    setBusy(true);
    try {
      setMembers(await api<Member[]>('members', body));
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  const n = members.filter((m) => m.active).length;
  return (
    <section className={panel + ' space-y-4'}>
      <h2 className="text-lg font-bold">团队成员 · {n}/5</h2>
      <p className="text-sm text-slate-600">停用立即撤销工作台访问，保留原稿和署名。恢复后需要重新登录。</p>
      {members.map((m) =>
        editing?.id === m.id ? (
          <form
            key={m.id}
            className="grid gap-3 border-t border-slate-200 pt-3"
            onSubmit={async (e) => {
              e.preventDefault();
              const name = editing.name.trim();
              if (busy || !name || name === m.name) return;
              if (
                await load({
                  action: 'rename',
                  id: m.id,
                  generation: m.generation,
                  previousName: m.name,
                  name,
                })
              ) {
                setEditing(null);
                setSaved(m.id);
              }
            }}
          >
            <label className="break-all font-semibold">
              修改「{m.name}」的署名
              <input
                className={input + ' mt-2 min-h-11 font-normal'}
                aria-describedby="name-hint"
                autoFocus
                autoComplete="off"
                maxLength={24}
                required
                disabled={busy}
                value={editing.name}
                onChange={(e) => {
                  setError('');
                  setEditing({ id: m.id, name: e.target.value });
                }}
              />
            </label>
            <p id="name-hint" className="text-sm text-slate-600">
              最多 24
              字，团队内不能重名。保存后，成员刷新草稿、审核历史和采纳记录即可看到新署名。账号和权限不变。
            </p>
            {error && (
              <p role="alert" className="text-red-700">
                {error}
              </p>
            )}
            <div className="flex gap-2">
              <button
                className={primary}
                disabled={busy || !editing.name.trim() || editing.name.trim() === m.name}
              >
                保存署名
              </button>
              <button
                type="button"
                className={button}
                disabled={busy}
                onClick={() => {
                  setEditing(null);
                  setError('');
                }}
              >
                取消
              </button>
            </div>
          </form>
        ) : (
          <div
            key={m.id}
            className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3"
          >
            <div className="min-w-0 break-all">
              <strong>{m.name}</strong> · {m.role === 'admin' ? '管理员' : m.active ? '编辑' : '已停用'}
              {saved === m.id && (
                <span role="status" className="ml-2 text-sm text-green-900">
                  署名已更新
                </span>
              )}
            </div>
            {m.role !== 'admin' && (
              <fieldset className="flex gap-2" disabled={busy || !!editing}>
                <button
                  className={button}
                  aria-label={'修改署名 · ' + m.name}
                  onClick={() => {
                    setError('');
                    setSaved('');
                    setEditing({ id: m.id, name: m.name });
                  }}
                >
                  修改署名
                </button>
                <button
                  className={button}
                  disabled={!m.active && n >= 5}
                  onClick={() => {
                    if (!m.active || confirm('停用 ' + m.name + '？该成员将立即失去访问权限。'))
                      void load({
                        action: m.active ? 'disable' : 'enable',
                        id: m.id,
                        generation: m.generation,
                      });
                  }}
                >
                  {m.active ? '停用' : '恢复'}
                </button>
              </fieldset>
            )}
          </div>
        ),
      )}
      {!editing && error && (
        <p role="alert" className="text-red-700">
          {error}
        </p>
      )}
      <form
        className="grid gap-3 border-t border-slate-200 pt-4"
        onSubmit={async (e) => {
          e.preventDefault();
          const f = e.currentTarget;
          const data = new FormData(f);
          if (await load({ action: 'add', name: data.get('name'), subject: data.get('subject') })) f.reset();
        }}
      >
        <h3 className="font-bold">添加编辑</h3>
        <p className="text-sm text-slate-600">
          请先在 Auth0
          管理后台创建账号和密码。这里只填写用户编号和团队显示名，显示名将用于采纳记录。请勿填写密码。
        </p>
        <label>
          显示名
          <input className={input} name="name" required maxLength={24} autoComplete="off" />
        </label>
        <label>
          Auth0 用户编号
          <input className={input} name="subject" required placeholder="auth0|…" autoComplete="off" />
        </label>
        <button className={primary} disabled={busy || !!editing || n >= 5}>
          {n >= 5 ? '团队已满' : '添加编辑'}
        </button>
      </form>
    </section>
  );
}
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
      throw Error('连接中断，请恢复网络后重试，或刷新核对进度');
    }
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 401 || response.status === 419) locked(me ? '账号状态已变化，请重新登录' : '');
      throw Error(result.error || '请求未完成');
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
            if (v.csrf !== me.csrf) locked('已切换登录，请重新进入');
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
                  } catch {
                    setError('未能确认退出，请检查网络再试');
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
            {manage && admin ? <Members api={api} /> : <TeamDesk api={api} me={me} dirty={dirty} />}
          </>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById('root')!).render(<Team />);
