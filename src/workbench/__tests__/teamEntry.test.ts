import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { teamHtml } from '../teamLogin';
import { createRequest } from '../teamSession';

const { loadEditor, mountTeam } = vi.hoisted(() => ({ loadEditor: vi.fn(), mountTeam: vi.fn() }));
vi.mock('../team', () => {
  loadEditor();
  return { mountTeam };
});

const base = 'a'.repeat(64);
const valid = () => ({
  user: { id: 'example', role: 'contributor' as const, name: '演练编辑', active: 1, generation: 1 },
  csrf: 'example',
  expires: Math.floor(Date.now() / 1000) + 600,
  base,
});

describe('工作台首屏', () => {
  const request = vi.fn<typeof fetch>();
  const form = { hidden: false };
  const title = { textContent: '登录团队工作台' };
  const entry = { hidden: false, querySelector: (selector: string) => (selector === 'form' ? form : title) };
  const message = { textContent: '' };
  const retry = { hidden: false };
  const location = { search: '' };
  beforeEach(() => {
    vi.resetModules();
    vi.clearAllMocks();
    form.hidden = entry.hidden = retry.hidden = false;
    title.textContent = '登录团队工作台';
    location.search = message.textContent = '';
    const elements = new Map<string, unknown>([
      ['entry', entry],
      ['entry-status', message],
      ['retry', retry],
    ]);
    vi.stubGlobal('__TEAM_BASE__', base);
    vi.stubGlobal('document', { getElementById: (id: string) => elements.get(id) });
    vi.stubGlobal('location', location);
    vi.stubGlobal('history', { replaceState: vi.fn() });
    vi.stubGlobal('fetch', request);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('初始 HTML 有同源登录表单，无需外部样式和编辑器', () => {
    expect(teamHtml).toContain(
      '<form action="/auth/login" method="post"><button type="submit">使用团队账号登录',
    );
    expect(teamHtml).not.toMatch(/<link\b|<script[^>]*src="(?!\/src\/workbench\/teamEntry\.ts")/i);
    expect(teamHtml.match(/<script\b/g)).toHaveLength(1);
  });
  it('慢会话时可登录，未登录时不下载编辑器', async () => {
    vi.useFakeTimers();
    let finish!: (response: Response) => void;
    request.mockReturnValueOnce(
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
    );
    await import('../teamEntry');
    await vi.advanceTimersByTimeAsync(1500);
    expect(form.hidden).toBe(false);
    expect(message.textContent).toContain('正在核对');
    expect(loadEditor).not.toHaveBeenCalled();
    finish(new Response('denied', { status: 401 }));
    await vi.advanceTimersByTimeAsync(0);
    expect(message.textContent).toBe('');
    expect(retry.hidden).toBe(true);
    expect(loadEditor).not.toHaveBeenCalled();
    expect(request).toHaveBeenCalledExactlyOnceWith(
      '/api/session',
      expect.objectContaining({
        method: 'GET',
        cache: 'no-store',
        redirect: 'error',
      }),
    );
  });
  it.each([
    [() => ({}), '暂时无法核对登录状态'],
    [() => ({ ...valid(), base: 'old' }), '目录已更新'],
    [() => ({ ...valid(), expires: 1 }), '会话已到期'],
    [() => ({ ...valid(), user: { ...valid().user, active: 0 } }), '暂时无法核对登录状态'],
  ] as const)('拒绝异常身份 %s', async (make, hint) => {
    request.mockResolvedValueOnce(Response.json(make()));
    await import('../teamEntry');
    await vi.waitFor(() => expect(message.textContent).toContain(hint));
    expect(form.hidden).toBe(false);
    expect(loadEditor).not.toHaveBeenCalled();
    expect(mountTeam).not.toHaveBeenCalled();
  });
  it('手机入口无法区分登录信息时给出固定恢复提示，不显示错误正文', async () => {
    request.mockResolvedValueOnce(new Response('私有详情', {
      status: 419, headers: { 'X-Atlas-Session': 'invalid-cookie' },
    }));
    await import('../teamEntry');
    await vi.waitFor(() => expect(message.textContent).toContain('清除此站点的 Cookie'));
    expect(message.textContent).not.toContain('私有详情');
    expect(loadEditor).not.toHaveBeenCalled();
    expect(request).toHaveBeenCalledTimes(1);
  });
  it('身份通过后才挂载，退出时恢复登录表单', async () => {
    const me = valid();
    request.mockResolvedValueOnce(Response.json(me));
    await import('../teamEntry');
    await vi.waitFor(() => expect(mountTeam).toHaveBeenCalledExactlyOnceWith(me, expect.any(Function)));
    expect(loadEditor).toHaveBeenCalledTimes(1);
    expect(form.hidden && entry.hidden).toBe(true);
    mountTeam.mock.calls[0][1]('已退出工作台');
    expect(form.hidden || entry.hidden).toBe(false);
    expect(title.textContent).toBe('登录团队工作台');
    expect(message.textContent).toBe('已退出工作台');
    expect(request).toHaveBeenCalledTimes(1);
  });
  it.each([401, 419])('即使 %d 回复为 HTML 也立刻锁定，写入不重发', async (status) => {
    const lock = vi.fn();
    const me = valid();
    request.mockResolvedValueOnce(new Response('<html>expired</html>', { status }));
    await expect(createRequest(me, lock)('drafts', {})).rejects.toMatchObject({ status });
    expect(lock).toHaveBeenCalledExactlyOnceWith('账号状态已变化，请重新登录');
    expect(request).toHaveBeenCalledTimes(1);
    const options = request.mock.calls[0][1];
    expect(options?.method).toBe('POST');
    expect(new Headers(options?.headers).get('X-CSRF-Token')).toBe(me.csrf);
  });
});
