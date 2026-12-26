import type { WorkbenchAccount, WorkbenchHealth, WorkbenchSessionState } from '../types';
import { formatActorLabel, formatRoleLabel } from '../zhLabels';

interface SessionBarProps {
  health: WorkbenchHealth | null;
  session: WorkbenchSessionState | null;
  busy: boolean;
  onLogin: (userId: string) => void;
  onLogout: () => void;
  onToggleKillSwitch: (enabled: boolean) => void;
  onBackToCatalog: () => void;
}

export function SessionBar({
  health,
  session,
  busy,
  onLogin,
  onLogout,
  onToggleKillSwitch,
  onBackToCatalog,
}: SessionBarProps) {
  const user = session?.authenticated ? session.user : null;
  const accounts: WorkbenchAccount[] = session?.accounts ?? [];
  const enabled = health?.enabled ?? false;

  return (
    <header className="bg-[var(--bg-surface)] border-b border-[var(--border-default)]">
      <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 max-sm:w-full">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="mr-auto text-base font-bold tracking-tight">车安图鉴 · 本地工作台</h1>
            <button type="button" disabled={busy} onClick={onBackToCatalog}
              className="min-h-11 cursor-pointer text-sm font-semibold text-[var(--accent)] disabled:opacity-50">返回主站目录</button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[12px] px-2 py-0.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]">
              本地模式
            </span>
            <span
              data-testid="wb-kill-switch-badge"
              className={`text-[12px] font-semibold px-2 py-0.5 rounded-[2px] ${
                enabled
                  ? 'bg-[#DCFCE7] text-[#14532D]'
                  : 'bg-[#FEE2E2] text-[#7F1D1D]'
              }`}
            >
              {!health ? '写操作开关：状态未知' : enabled ? '写操作开关：已开启' : '写操作开关：已闭锁（默认关闭）'}
            </span>
          </div>
          {health && (
            <p
              title={`技术基线：${health.baseCommit.slice(0, 12)} · v${health.catalogVersion}`}
              className="text-[12px] text-[var(--text-muted)] mt-0.5"
            >
              目录 {health.carCount} 台 · 已核验 {health.verifiedCount} 台 · 候选包需另行发布
            </p>
          )}
        </div>

        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {user ? (
            <>
              <div className="px-2.5 py-1.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-canvas)] text-xs flex items-center gap-2">
                <span className="font-semibold text-[var(--text-primary)]">
                  {user.displayName || formatActorLabel(user.userId)}
                </span>
                <span
                  data-testid="wb-user-role-badge"
                  className={`px-1.5 py-0.5 rounded-[2px] text-[12px] font-semibold ${
                    user.role === 'admin'
                      ? 'bg-[#DBEAFE] text-[#1E3A8A]'
                      : 'bg-[#E2E8F0] text-[#334155]'
                  }`}
                >
                  {formatRoleLabel(user.role)}
                </span>
              </div>

              {user.role === 'admin' && health && (
                <button
                  type="button"
                  disabled={busy}
                  data-testid="wb-toggle-kill-switch"
                  onClick={() => onToggleKillSwitch(!enabled)}
                  className="min-h-[38px] px-3 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] text-xs font-medium text-[var(--text-primary)] cursor-pointer disabled:opacity-50"
                >
                  {enabled ? '紧急闭锁写入' : '开启工作台写入'}
                </button>
              )}

              {accounts.length > 0 && (
                <select
                  aria-label="切换本地测试账号"
                  data-testid="wb-account-switcher"
                  value={user.userId}
                  onChange={(e) => onLogin(e.target.value)}
                  className="min-h-11 min-w-0 max-w-full flex-[1_1_190px] px-1.5 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs text-[var(--text-primary)]"
                >
                  {accounts.map((acc) => (
                    <option key={acc.userId} value={acc.userId}>
                      {acc.displayName}（{formatRoleLabel(acc.role)}）
                    </option>
                  ))}
                </select>
              )}

              <button
                type="button"
                data-testid="wb-logout-btn"
                onClick={onLogout}
                className="min-h-[38px] px-3 rounded-[2px] border border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)] text-xs font-medium text-[var(--text-secondary)] cursor-pointer"
              >
                退出登录
              </button>
            </>
          ) : (
            <div className="flex flex-wrap items-center gap-1.5">
              {accounts.map((acc) => (
                <button
                  key={acc.userId}
                  type="button"
                  disabled={busy}
                  onClick={() => onLogin(acc.userId)}
                  className="min-h-[38px] px-3 rounded-[2px] bg-[var(--accent)] hover:bg-[#1E40AF] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                >
                  登录 {acc.displayName}（{formatRoleLabel(acc.role)}）
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
