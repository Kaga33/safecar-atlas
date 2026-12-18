import { useEffect, useLayoutEffect, useState, type MutableRefObject } from 'react';
import { Problem, validMember, type Member } from './teamContract';
import type { RequestTeam } from './team';

const button =
  'min-h-11 cursor-pointer rounded-sm border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50 disabled:opacity-50';
const primary =
  'min-h-11 cursor-pointer rounded-sm bg-[var(--accent)] px-4 font-semibold text-white disabled:opacity-50';
const input =
  'mt-1 min-h-11 min-w-0 w-full rounded-sm border border-slate-400 px-3 text-base disabled:bg-slate-50';
const panel = 'rounded-sm border border-slate-300 bg-white p-4 sm:p-6';

type Mutation =
  | { action: 'rename'; id: string; generation: number; previousName: string; name: string }
  | { action: 'add'; name: string; subject: string }
  | { action: 'disable' | 'enable'; id: string; generation: number };

function validMembers(rows: Member[]) {
  return (
    Array.isArray(rows) &&
    rows.every(validMember) &&
    rows.some((m) => m.role === 'admin' && m.active) &&
    new Set(rows.map((m) => m.id)).size === rows.length
  );
}

export function Members({ api, dirty }: { api: RequestTeam; dirty: MutableRefObject<boolean> }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [editing, setEditing] = useState<{ original: Member; name: string } | null>(null);
  const [displayName, setDisplayName] = useState('');
  const [subject, setSubject] = useState('');
  const [saved, setSaved] = useState('');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [pending, setPending] = useState<Mutation['action']>();
  const [notice, setNotice] = useState('');
  const hasInput = !!(displayName || subject);
  const locked = busy || !!pending || !members.length;
  const modified = !!editing && editing.name !== editing.original.name;
  const current = members.find((m) => m.id === editing?.original.id);
  const stale =
    editing &&
    (current?.name !== editing.original.name ||
      current.generation !== editing.original.generation ||
      current.active !== editing.original.active);
  useLayoutEffect(() => {
    dirty.current = hasInput || modified || !!pending;
  }, [dirty, hasInput, modified, pending]);

  function clearAdd() {
    setDisplayName('');
    setSubject('');
  }
  async function load(body?: Mutation) {
    if (body && locked) return;
    setError('');
    setSaved('');
    setNotice('');
    setBusy(true);
    if (body) setPending(body.action);
    try {
      const rows = await api<Member[]>('members', body);
      if (!validMembers(rows) || members.some((old) => !rows.some((m) => old.id === m.id))) {
        throw new Problem('未收到完整成员列表，请重新核对', 0);
      }
      setMembers(rows);
      setPending(undefined);
      if (body?.action === 'add') {
        clearAdd();
        setNotice('已添加编辑，请核对成员列表。');
      } else if (editing && (body?.action === 'rename' || pending === 'rename')) {
        const row = rows.find((m) => m.id === editing.original.id);
        if (row && row.name === editing.name.trim() && row.generation === editing.original.generation) {
          setEditing(null);
          if (body) setSaved(row.id);
          else setNotice('已核对，当前署名为「' + row.name + '」。');
        } else {
          setNotice('已读取当前署名，请核对后再操作。');
        }
      } else if (pending === 'add') {
        // The list intentionally has no account identifiers. A matching name cannot confirm ownership.
        setNotice('已读取成员列表。若已有相同署名，请先核对账号，不要重复添加。');
      } else if (!body && members.length) {
        setNotice('已读取最新成员列表，请核对当前状态。');
      }
    } catch (e) {
      if (body && e instanceof Problem && e.status >= 400 && e.status < 500 && e.status !== 408) {
        setPending(undefined);
      }
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  const n = members.filter((m) => m.active).length;
  const checkButton = (
    <button type="button" className={button} disabled={busy} onClick={() => void load()}>
      核对成员列表
    </button>
  );
  const failure = error && (
    <div className="space-y-2">
      <p role="alert" className="text-red-700">
        {error}
        {pending && '。请先核对成员列表，不要重复操作。'}
      </p>
      {pending && checkButton}
    </div>
  );
  return (
    <section className={panel + ' space-y-4'} aria-busy={busy}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold">团队成员 · {n}/5</h2>
        {!(pending && error) && checkButton}
      </div>
      {notice && (
        <p role="status" className="break-all bg-blue-50 p-3 text-sm text-blue-900">
          {notice}
        </p>
      )}
      <p className="text-sm text-slate-600">停用立即撤销工作台访问，保留原稿和署名。恢复后需要重新登录。</p>
      {members.map((m) =>
        editing?.original.id === m.id ? (
          <form
            key={m.id}
            className="grid gap-3 border-t border-slate-200 pt-3"
            onSubmit={(e) => {
              e.preventDefault();
              const name = editing.name.trim();
              if (locked || stale || !name || name === m.name) return;
              void load({ action: 'rename', id: m.id, generation: m.generation, previousName: m.name, name });
            }}
          >
            <label className="break-all font-semibold">
              修改「{editing.original.name}」的署名
              <input
                className={input + ' font-normal'}
                aria-describedby="name-hint"
                autoFocus
                autoComplete="off"
                maxLength={24}
                required
                disabled={locked || !!stale}
                value={editing.name}
                onChange={(e) => {
                  setError('');
                  setNotice('');
                  setEditing({ ...editing, name: e.target.value });
                }}
              />
            </label>
            <p id="name-hint" className="text-sm text-slate-600">
              最多 24
              字，团队内不能重名。保存后，成员刷新草稿、审核历史和采纳记录即可看到新署名。账号和权限不变。
            </p>
            {stale && (
              <p role="alert" className="break-all text-red-700">
                成员信息已变化。当前为「{m.name}」· {m.active ? '编辑' : '已停用'}。请取消后重新选择成员。
              </p>
            )}
            {failure}
            <div className="flex gap-2">
              <button
                className={primary}
                disabled={locked || !!stale || !editing.name.trim() || editing.name.trim() === m.name}
              >
                保存署名
              </button>
              <button
                type="button"
                className={button}
                disabled={locked}
                onClick={() => {
                  setEditing(null);
                  setError('');
                  setNotice('');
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
              <fieldset className="flex gap-2" disabled={locked || !!editing}>
                <button
                  className={button}
                  aria-label={'修改署名 · ' + m.name}
                  onClick={() => {
                    setError('');
                    setSaved('');
                    setNotice('');
                    setEditing({ original: m, name: m.name });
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
      {!editing && failure}
      <form
        className="grid gap-3 border-t border-slate-200 pt-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (locked || editing || n >= 5 || !displayName.trim() || !subject.trim()) return;
          void load({ action: 'add', name: displayName, subject });
        }}
      >
        <h3 className="font-bold">添加编辑</h3>
        <p className="text-sm text-slate-600">
          请先在 Auth0
          为编辑开通账号，由本人设置密码。这里只填写用户编号和团队显示名，显示名将用于采纳记录。请勿填写密码。
        </p>
        <label>
          显示名
          <input
            className={input}
            name="name"
            required
            maxLength={24}
            autoComplete="off"
            disabled={locked || !!editing || n >= 5}
            value={displayName}
            onChange={(e) => {
              setDisplayName(e.target.value);
              setError('');
              setNotice('');
            }}
          />
        </label>
        <label>
          Auth0 用户编号
          <input
            className={input}
            name="subject"
            required
            placeholder="auth0|…"
            autoComplete="off"
            disabled={locked || !!editing || n >= 5}
            value={subject}
            onChange={(e) => {
              setSubject(e.target.value);
              setError('');
              setNotice('');
            }}
          />
        </label>
        <button
          className={primary}
          disabled={locked || !!editing || n >= 5 || !displayName.trim() || !subject.trim()}
        >
          {n >= 5 ? '团队已满' : '添加编辑'}
        </button>
        {hasInput && (
          <button type="button" className={button} disabled={busy || !!editing} onClick={clearAdd}>
            清空新增信息
          </button>
        )}
      </form>
    </section>
  );
}
