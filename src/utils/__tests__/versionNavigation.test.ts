import { afterEach, describe, expect, it, vi } from 'vitest';
import { versionNavigation } from '../versionNavigation';

const outerMarkers = ['workbenchDialog', 'versionDialog'] as const;

function fixture(preview = false, marker: typeof outerMarkers[number] = 'workbenchDialog') {
  const entries: { state: unknown; url?: string | URL | null }[] = [
    { state: preview ? { [marker]: true, sensitive: 'private' } : null },
  ];
  let index = 0;
  let page = 'closed';
  const history = {
    get state() { return entries[index].state; },
    pushState: vi.fn((state: unknown, _unused: string, url?: string | URL | null) => {
      entries.splice(++index, Infinity, { state, url });
    }),
    replaceState: vi.fn((state: unknown, _unused: string, url?: string | URL | null) => {
      entries[index] = { state, url };
    }),
    back: vi.fn(),
  };
  const nav = versionNavigation(history, state => { page = state.page; }, preview);
  function traverse(delta: number) {
    index += delta;
    nav.sync();
    return page;
  }
  return { nav, history, entries, traverse, current: () => page };
}

afterEach(() => vi.useRealTimers());

describe('版本查询的分层返回', () => {
  it('列表、对比各一层，连续点击仅返回一次，前进恢复同一会话', () => {
    const { nav, history, entries, traverse, current } = fixture();
    nav.open();
    nav.open();
    nav.enter('compare');
    expect(nav.enter('compare')).toBe(false);
    expect(entries).toHaveLength(3);
    expect(entries.map(x => x.url)).toEqual([undefined, undefined, undefined]);
    for (const { state } of entries.slice(1)) expect(Object.keys(state as object)).toEqual(['atlasVersions']);
    nav.back();
    nav.back();
    expect(history.back).toHaveBeenCalledTimes(1);
    expect(current()).toBe('compare');
    expect(traverse(-1)).toBe('list');
    expect(traverse(1)).toBe('compare');
    expect(traverse(-2)).toBe('closed');
    nav.back();
    expect(history.back).toHaveBeenCalledTimes(1);
  });

  it('保留原车直达地址，返回到列表后不产生额外记录', () => {
    const { nav, entries, traverse, history } = fixture();
    nav.open();
    nav.enter('detail', '/?car=original');
    expect(entries[2].url).toBe('/?car=original');
    expect(traverse(-1)).toBe('list');
    nav.back();
    expect(history.back).toHaveBeenCalledOnce();
    expect(traverse(-1)).toBe('closed');
    expect(entries).toHaveLength(3);
  });

  it.each(outerMarkers)('候选只继承外层申请标记 %s，关闭后前进不能重开已释放的候选', marker => {
    const { nav, entries, traverse, current, history } = fixture(true, marker);
    nav.open();
    nav.enter('compare');
    for (const { state } of entries.slice(1)) {
      expect(state).toMatchObject({ [marker]: true });
      expect(JSON.stringify(state)).not.toContain('private');
    }
    expect(traverse(-1)).toBe('list');
    expect(history.state).toMatchObject({ [marker]: true });
    expect(traverse(-1)).toBe('closed');
    expect(traverse(1)).toBe('closed');
    nav.open();
    expect(current()).toBe('list');
  });

  it('拒绝或忽略写入时仅在页内切换，不后退到进入本站前的页面', () => {
    const { nav, history, current } = fixture();
    history.pushState.mockImplementationOnce(() => { throw new Error('restricted'); })
      .mockImplementationOnce(() => {});
    for (let i = 0; i < 2; i++) {
      nav.open();
      nav.enter('compare');
      nav.back();
      expect(current()).toBe('list');
      nav.back();
      expect(current()).toBe('closed');
    }
    expect(history.back).not.toHaveBeenCalled();
  });

  it('子页写入失败时保留列表的返回记录，详情在页内关闭', () => {
    const { nav, history, current, traverse } = fixture();
    const close = vi.fn();
    nav.open();
    history.pushState.mockImplementationOnce(() => { throw new Error('restricted'); });
    nav.enter('detail');
    nav.back(close);
    expect(current()).toBe('list');
    expect(close).toHaveBeenCalledOnce();
    expect(history.back).not.toHaveBeenCalled();
    nav.back();
    expect(history.back).toHaveBeenCalledOnce();
    expect(traverse(-1)).toBe('closed');
  });

  it('无响应时退回页内，真实返回或卸载后取消兜底', () => {
    vi.useFakeTimers();
    for (const result of ['ignored', 'popstate', 'unmount']) {
      const { nav, history, current, traverse } = fixture();
      const close = vi.fn();
      nav.open();
      nav.enter('detail');
      nav.back(close);
      if (result === 'popstate') traverse(-1);
      if (result === 'unmount') nav.cancelPending();
      vi.advanceTimersByTime(1100);
      expect(history.back).toHaveBeenCalledOnce();
      expect(close).toHaveBeenCalledTimes(result === 'ignored' ? 1 : 0);
      expect(current()).toBe(result === 'unmount' ? 'detail' : 'list');
    }
  });

  it('不接管陌生会话或其他弹窗的历史项', () => {
    const { nav, history, current } = fixture();
    nav.open();
    history.pushState({ atlasVersions: { session: -1, page: 'list' } }, '');
    nav.back();
    expect(history.back).not.toHaveBeenCalled();
    expect(current()).toBe('closed');
    nav.sync();
    expect(current()).toBe('closed');
  });

  it.each(outerMarkers)('宿主拒绝返回后只保留外层标记 %s，后续操作只在页内进行', marker => {
    const { nav, history, current } = fixture(true, marker);
    history.back.mockImplementation(() => { throw new Error('restricted'); });
    nav.open();
    nav.enter('detail', '/?car=original');
    nav.back();
    expect(history.state).toEqual({ [marker]: true });
    expect(current()).toBe('list');
    nav.enter('compare');
    nav.back();
    nav.back();
    expect(current()).toBe('closed');
    expect(history.back).toHaveBeenCalledOnce();
    expect(history.replaceState).toHaveBeenCalledOnce();
  });
});
