import { useEffect, useMemo, useRef, useState } from 'react';
import { editorMode, type Mode } from './teamEditorMode';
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
  const api: RequestTeam = useMemo(() => createRequest(me, onExit),[me,onExit]);
  const [mode,setMode] = useState<Mode>('admin');
  const admin = me.user.role === 'admin';
  const view = useMemo(() => admin && mode!=='admin' ? editorMode(me,api,mode==='preview') : {me,api},
    [admin,me,api,mode]);
  function switchMode(next: Mode) {
    if (!leave()) return;
    if (next==='edit' && !confirm('进入正式编辑？体验中的内容会清空。之后保存和上传将写入团队库，你不能审核自己提交的稿件。')) return;
    dirty.current=false;
    setManage(false);
    setMode(next);
    window.scrollTo(0,0);
  }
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
  return (
    <div className="workbench min-h-dvh bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="border-b border-slate-300 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-3 gap-y-1 px-4 py-2">
          <h1 className="flex items-center gap-2 font-bold">
            <span className="border-l-4 border-[var(--accent)] pl-2">车安图鉴</span>
            <span className="text-sm font-normal text-slate-600">团队工作台</span>
          </h1>
          <span className="max-w-44 truncate text-sm text-slate-600 sm:mr-auto">
            {me.user.name} · {mode==='preview' ? '编辑体验' : admin && mode==='admin' ? '管理员' : '编辑'}
          </span>
          <div className="flex w-full flex-wrap items-center gap-2 text-sm sm:w-auto">
            {admin && !manage && <button className={button} onClick={() => switchMode(mode==='admin'?'preview':'admin')}>
              {mode==='admin' ? '切换到编辑视角' : '返回站长视角'}
            </button>}
            {admin && mode==='admin' && (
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
        {admin && mode!=='admin' && <aside className={'mb-3 space-y-2 border-l-4 p-3 text-sm '+
          (mode==='preview'?'border-blue-700 bg-blue-50':'border-amber-600 bg-amber-50')}>
          {mode==='preview' ? <>
            <p><strong>体验编辑 · 仅本页演练</strong>　可以选车、看图、填表、保存和模拟提交。不会改团队稿件。切换视角、刷新或退出会清空演练内容。</p>
            <button className={button} onClick={() => switchMode('edit')}>进入正式编辑</button>
          </> : <>
            <p><strong>正式编辑 · 写入团队库</strong>　你只能编辑自己的稿件，不能自行审核。自己的稿件须由其他有权限的成员审核，开审前可撤回。问卷终审请返回站长视角。</p>
            <button className={button} onClick={() => switchMode('preview')}>返回体验编辑</button>
          </>}
        </aside>}
        {manage && admin ? <Members api={api} dirty={dirty} /> :
          <TeamDesk key={mode} api={view.api} me={view.me} dirty={dirty} />}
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
