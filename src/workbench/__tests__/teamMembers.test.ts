import { act, createElement } from 'react';
import { describe, expect, it } from 'vitest';
import { Problem, type Member } from '../teamContract';
import { Members } from '../teamMembers';
import type { RequestTeam } from '../team';
import { clickElement, FakeEvent, installFakeDom, setInputValue, type FakeElement } from './domTestHarness';

async function setup(fault?: 'lost' | 'stale' | 'empty' | 'offline') {
  const dom = installFakeDom();
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(dom.container as unknown as HTMLElement);
  const dirty = { current: false };
  const owner: Member = { id: 'owner', name: '站长', role: 'admin', active: 1, generation: 1 };
  let member: Member = { ...owner, id: 'editor', name: '编辑甲', role: 'contributor' };
  const calls: string[] = [];
  const api: RequestTeam = async <T>(path: string, body?: unknown) => {
    expect(path).toBe('members');
    const row = body as { action: string; name: string } | undefined;
    calls.push(row?.action ?? 'read');
    if (row && calls.length === 2) {
      if (fault === 'offline') throw new Problem('连接中断', 0);
      if (fault === 'empty') return [] as T;
      if (fault === 'stale') {
        member = { ...member, name: '另一窗口', generation: 2, active: 0 };
        throw new Problem('成员资料有变化', 409);
      }
    }
    if (row?.action === 'rename') member = { ...member, name: row.name };
    if (row && fault === 'lost') throw new Problem('连接中断', 0);
    return [owner, member] as T;
  };
  const all = (selector: string) => dom.container.querySelectorAll(selector);
  const button = (text: string) => {
    const element = all('button').find((b) => b.textContent.trim() === text);
    if (!element) throw Error('未找到按钮 ' + text);
    return element;
  };
  const click = (text: string) => act(async () => clickElement(button(text)));
  const fill = (el: FakeElement, v: string) => act(async () => setInputValue(el, v));
  const submit = (index = 0) =>
    act(async () => {
      all('form')[index].dispatchEvent(new FakeEvent('submit', { bubbles: true, cancelable: true }));
    });
  const close = async () => {
    await act(async () => root.unmount());
    dom.cleanup();
  };
  try {
    await act(async () => root.render(createElement(Members, { api, dirty })));
    return { dirty, calls, button, click, submit, fill, all, close, container: dom.container };
  } catch (e) {
    await close();
    throw e;
  }
}

describe('团队成员 · 本页输入与只读核对', () => {
  it('姓名和用户编号仅在当前表单保留，取消改名不清空新增信息', async () => {
    const { dirty, calls, click, fill, all, close } = await setup();
    try {
      expect(dirty.current).toBe(false);
      await fill(all('input')[0], '编辑乙');
      await fill(all('input')[1], 'local-example');
      expect(dirty.current).toBe(true);
      await click('修改署名');
      await fill(all('input')[0], '另一署名');
      await click('取消');
      expect(dirty.current).toBe(true);
      expect(all('input').map((i) => i.value)).toEqual(['编辑乙', 'local-example']);
      await click('清空新增信息');
      expect(dirty.current).toBe(false);
      expect(calls).toEqual(['read']);
    } finally {
      await close();
    }
  });

  it('改名已生效但回执丢失，核对列表后使用实际署名，不重复提交', async () => {
    const { dirty, calls, button, click, fill, submit, all, close, container } = await setup('lost');
    try {
      await click('修改署名');
      await fill(all('input')[0], '书面署名');
      expect(dirty.current).toBe(true);
      await submit();
      expect(button('保存署名').disabled).toBe(true);
      await submit();
      await click('核对成员列表');
      expect(calls).toEqual(['read', 'rename', 'read']);
      expect(container.textContent).toContain('书面署名');
      expect(container.textContent).not.toContain('保存署名');
      expect(dirty.current).toBe(false);
    } finally {
      await close();
    }
  });

  it('其他窗口改名或停用后，旧表单保留原输入且不可续写', async () => {
    const { dirty, calls, button, click, fill, submit, all, close, container } = await setup('stale');
    try {
      await click('修改署名');
      await fill(all('input')[0], '本页署名');
      await submit();
      await click('核对成员列表');
      expect(container.textContent).toContain('另一窗口');
      expect(container.textContent).toContain('已停用');
      expect(button('保存署名').disabled).toBe(true);
      expect(all('input')[0].value).toBe('本页署名');
      await submit();
      expect(calls).toEqual(['read', 'rename', 'read']);
      await click('取消');
      expect(dirty.current).toBe(false);
    } finally {
      await close();
    }
  });

  for (const fault of ['empty', 'offline'] as const) {
    it('新增请求结果不明，核对不清空原输入，也不自动重发 · ' + fault, async () => {
      const { dirty, calls, button, click, fill, submit, all, close } = await setup(fault);
      try {
        await fill(all('input')[0], '编辑乙');
        await fill(all('input')[1], 'local-example');
        await submit();
        expect(button('添加编辑').disabled).toBe(true);
        await click('核对成员列表');
        expect(all('input').map((i) => i.value)).toEqual(['编辑乙', 'local-example']);
        expect(dirty.current).toBe(true);
        expect(calls).toEqual(['read', 'add', 'read']);
      } finally {
        await close();
      }
    });
  }
});
