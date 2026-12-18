import { act, createElement } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TeamDesk } from '../components/TeamDesk';
import { catalog, Problem, teamBase, type Entry, type Identity, type Payload } from '../teamContract';
import type { RequestTeam } from '../team';
import { clickElement, installFakeDom, setInputValue, type FakeElement } from './domTestHarness';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64));
});
beforeEach(() => {
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const car = catalog.find((row) => row.id === 'leapmotor-c16-2024')!;
const title = '合成申请';
const payload: Payload = { title, note: '隔离演练', fields: { 'price.note': '合成变更' } };

// Mount the real editor, including both sets of save/submit buttons.
async function openDesk(
  admin = false,
  fault?:
    'offline' | 'lost' | 'late' | 'conflict' | 'replay' | 'bad-body' | 'bad-list' | 'bad-field' | 'bad-time',
  kind: 'edit_car' | 'version' = 'edit_car',
) {
  const dom = installFakeDom();
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(dom.container as unknown as HTMLElement);
  window.scrollTo = vi.fn();
  const dirty = { current: false };
  const me: Identity = {
    user: {
      id: admin ? 'owner' : 'editor',
      name: '本人',
      role: admin ? 'admin' : 'contributor',
      active: 1,
      generation: 1,
    },
    base: teamBase,
    csrf: 'local',
    expires: 0,
  };
  let item: Entry = {
    id: 'item',
    rev: 1,
    kind,
    title,
    target: car.id,
    author: 'editor',
    name: '编辑',
    updated: 1,
    base: teamBase,
    authorActive: 1,
    reason: '',
    payload:
      kind === 'version'
        ? {
            ...payload,
            fields: { modelYear: 2025, generation: 1, power: 'unknown', trim: null, sourceUrl: '' },
          }
        : payload,
    status: admin ? 'reviewing' : 'draft',
  };
  const writes: { action: string; rev: number; payload?: Payload; operation: string }[] = [];
  let listReads = 0;
  const api: RequestTeam = async <T>(path: string, body?: unknown) => {
    if (path.startsWith('drafts?offset=')) {
      if (listReads++ && fault === 'bad-list') return {} as T;
      return { items: [item], more: false } as T;
    }
    if (!body && listReads === 1 && dirty.current && fault === 'bad-field') {
      return {
        item: { ...item, payload: { ...payload, fields: { 'price.msrpMin': false } } },
        history: [{ rev: 1, action: 'save', name: '编辑', reason: '', updated: 1 }],
      } as T;
    }
    if (!body && dirty.current && fault === 'bad-time') {
      return {
        item: { ...item, updated: 1e17 },
        history: [{ rev: 1, action: 'save', name: '编辑', reason: '', updated: 1 }],
      } as T;
    }
    if (body) {
      const row = body as (typeof writes)[number];
      writes.push(row);
      if (writes.length === 1 && (fault === 'offline' || fault === 'late'))
        throw new Problem('未收到回执', 0);
      if (writes.length === 2 && fault === 'late') {
        item = { ...item, rev: item.rev + 1, payload: writes[0].payload! };
        throw new Problem('修订冲突', 409);
      }
      if (writes.length === 1 && fault === 'bad-body') return {} as T;
      item = { ...item, rev: item.rev + 1, payload: row.payload ?? item.payload };
      if (writes.length === 1 && fault === 'lost') throw new Problem('未收到回执', 0);
      if (fault === 'conflict' || fault === 'replay') {
        item = { ...item, rev: fault === 'replay' ? 3 : 2, payload: { ...payload, note: '另一窗口的修订' } };
        if (fault === 'conflict') throw new Problem('修订冲突', 409);
      }
    }
    return { item, history: [{ rev: item.rev, action: 'save', name: '编辑', reason: '', updated: 1 }] } as T;
  };
  const all = (selector: string) => dom.container.querySelectorAll(selector);
  const get = (selector: string) => {
    const element = dom.container.querySelector(selector);
    if (!element) throw Error('未找到 ' + selector);
    return element;
  };
  const button = (label: string) => {
    const found = all('button').find((el) => el.textContent.trim() === label);
    if (!found) throw Error('未找到按钮 ' + label);
    return found;
  };
  const click = (el: FakeElement) => act(async () => clickElement(el));
  const fill = (el: FakeElement, value: string) => act(async () => setInputValue(el, value));
  const close = async () => {
    await act(async () => root.unmount());
    dom.cleanup();
  };
  try {
    await act(async () => root.render(createElement(TeamDesk, { me, api, dirty })));
    await click(all('button').find((el) => el.textContent.includes(title))!);
    return { button, click, fill, get, all, dirty, writes, close, container: dom.container };
  } catch (e) {
    await close();
    throw e;
  }
}

describe('团队车型修订 · 保留原始输入', () => {
  it('协作列表的筛选按钮预留至少 44 像素的宽度和高度', async () => {
    const { button, click, close } = await openDesk();
    try {
      await click(button('← 协作列表'));
      for (const label of ['全部', '我的', '待审核', '已采纳']) {
        expect(button(label).className).toContain('min-w-11');
        expect(button(label).className).toContain('min-h-11');
      }
    } finally {
      await close();
    }
  });

  it('指导价清空不会改为零，拒绝精度丢失，保留目录现有的小数精度', async () => {
    const { get, button, click, fill, dirty, writes, close } = await openDesk();
    try {
      const lower = get('[data-testid="wb-msrpMin"]');
      const upper = get('[data-testid="wb-msrpMax"]');
      for (const raw of ['', ' ', '1e1', '12.', '-1', '1.2.3', '1.234567890123456789', '100001']) {
        await fill(lower, raw);
        expect(lower.value).toBe(raw);
        expect(lower.getAttribute('aria-invalid')).toBe('true');
        expect(dirty.current).toBe(true);
        for (const text of ['保存修改', '保存草稿更新', '提交审核', '提交人工审核']) {
          expect(button(text).disabled).toBe(true);
        }
      }
      await fill(upper, '');
      await fill(lower, '10.0040');
      expect(button('保存修改').disabled).toBe(true);
      await fill(upper, '11.1234');
      expect(writes).toEqual([]);
      await click(button('保存修改'));
      expect(writes[0].payload?.fields).toMatchObject({ 'price.msrpMin': 10.004, 'price.msrpMax': 11.1234 });
      expect(dirty.current).toBe(false);
    } finally {
      await close();
    }
  });

  it('当前目录中每种指导价都能重新输入，无精度告警或额外写入', async () => {
    const { get, fill, writes, close } = await openDesk();
    try {
      const field = get('[data-testid="wb-msrpMin"]');
      const values = new Set(catalog.flatMap(({ price }) => [price.msrpMin, price.msrpMax]));
      for (const value of values) {
        await fill(field, String(value));
        expect(field.value).toBe(String(value));
        expect(field.getAttribute('aria-invalid')).toBe('false');
      }
      expect(writes).toEqual([]);
    } finally {
      await close();
    }
  });

  it('代际和年款保留粘贴原文，不删符号、不截取前四位，也不替用户猜测', async () => {
    const { get, button, click, fill, writes, close, container } = await openDesk(
      false,
      undefined,
      'version',
    );
    try {
      const year = get('[placeholder="不确定请留空"]');
      const generation = get('[placeholder="第几代"]');
      for (const raw of ['1.5', '-2', '1e2', '0', '第3代', '9007199254740993']) {
        await fill(generation, raw);
        expect(generation.value).toBe(raw);
        expect(generation.getAttribute('aria-invalid')).toBe('true');
        expect(button('保存修改').disabled).toBe(true);
        expect(container.textContent).not.toContain('NaN');
      }
      await fill(generation, '2');
      for (const raw of ['2025/26', '20A5', '0001', '20250', '202', ' 2025']) {
        await fill(year, raw);
        expect(year.value).toBe(raw);
        expect(year.getAttribute('aria-invalid')).toBe('true');
        expect(button('保存修改').disabled).toBe(true);
        expect(button('提交审核').disabled).toBe(true);
      }
      await fill(year, '');
      await click(button('保存修改'));
      expect(writes[0].payload?.fields).toMatchObject({ modelYear: 'unknown', generation: 2 });
    } finally {
      await close();
    }
  });

  for (const fault of ['bad-list', 'bad-field', 'bad-time'] as const) {
    it('列表或修订回复残缺不卸载当前表单 · ' + fault, async () => {
      const { get, button, click, fill, dirty, writes, close, container } = await openDesk(false, fault);
      vi.stubGlobal('confirm', () => true);
      try {
        await fill(get('[data-testid="wb-keywords-input"]'), '先保留原输入');
        await click(button(fault === 'bad-list' ? '← 协作列表' : '刷新进度'));
        expect(get('[data-testid="wb-keywords-input"]').value).toBe('先保留原输入');
        expect(container.textContent).toContain('未收到完整');
        expect(writes).toEqual([]);
        expect(dirty.current).toBe(true);
      } finally {
        await close();
      }
    });
  }

  it('气囊数不截断或改成零，错误值不能经任何按钮发送', async () => {
    const { get, button, click, fill, dirty, writes, close } = await openDesk();
    try {
      const base = get('[data-testid="wb-airbags-base-count"]');
      const tested = get('[data-testid="wb-airbags-tested-count"]');
      for (const raw of ['1.5', '-1', '51', '1e1', 'NaN', '  ', '9007199254740993']) {
        await fill(base, raw);
        expect(base.value).toBe(raw);
        expect(base.getAttribute('aria-invalid')).toBe('true');
        expect(dirty.current).toBe(true);
        for (const text of ['保存修改', '保存草稿更新', '提交审核', '提交人工审核']) {
          expect(button(text).disabled).toBe(true);
          await click(button(text));
        }
      }
      await fill(tested, '2.7');
      await fill(base, '0');
      expect(button('保存修改').disabled).toBe(true);
      await fill(tested, '');
      expect(button('保存修改').disabled).toBe(false);
      expect(writes).toEqual([]);
      await click(button('保存修改'));
      expect(writes[0].payload?.fields).toEqual({
        'price.note': '合成变更',
        'hardware.airbags.baseCount': 0,
        'hardware.airbags.testedCount': null,
      });
      expect(dirty.current).toBe(false);
      expect(get('[data-testid="wb-airbags-tested-count"]').value).toBe('');
    } finally {
      await close();
    }
  });

  it('没有追加的来源保护两个操作区，取消离开后仍能追加并保存', async () => {
    const { get, button, click, fill, dirty, writes, close, container } = await openDesk();
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    try {
      const name = get('[aria-label="链接标题"]');
      const url = get('[aria-label="外链地址"]');
      await fill(name, '合成来源');
      expect(dirty.current).toBe(true);
      expect(button('提交人工审核').disabled).toBe(true);
      expect(button('提交审核').disabled).toBe(true);
      await click(button('← 协作列表'));
      expect(confirm).toHaveBeenCalledOnce();
      expect(name.value).toBe('合成来源');
      await fill(url, 'https://example.org/synthetic');
      await click(button('追加外链'));
      expect(container.textContent).toContain('来源域名暂未收录');
      expect(url.value).toBe('https://example.org/synthetic');
      await fill(get('[data-testid="wb-keywords-input"]'), '演练修改');
      expect(button('保存草稿更新').disabled).toBe(true);
      expect(button('保存修改').disabled).toBe(true);
      await fill(url, 'https://www.miit.gov.cn/synthetic');
      await click(button('追加外链'));
      expect(name.value).toBe('');
      expect(url.value).toBe('');
      expect(writes).toHaveLength(0);
      await click(button('保存修改'));
      expect(writes[0].payload?.fields.referenceLinks).toEqual([
        ...car.referenceLinks,
        { type: 'official-spec', label: '合成来源', url: 'https://www.miit.gov.cn/synthetic' },
      ]);
      expect(container.textContent).toContain('草稿已保存');
      await fill(get('[data-testid="wb-keywords-input"]'), '继续填写');
      expect(container.textContent).not.toContain('草稿已保存');
    } finally {
      await close();
    }
  });

  it('放弃未追加的来源不抹去其他输入，也不会解除气囊数校验', async () => {
    const { get, button, click, fill, dirty, writes, close } = await openDesk();
    try {
      const name = get('[aria-label="链接标题"]');
      await fill(name, '尚未追加');
      await click(button('清空待追加内容'));
      expect(dirty.current).toBe(false);
      expect(button('提交审核').disabled).toBe(false);
      const count = get('[data-testid="wb-airbags-tested-count"]');
      await fill(count, '1.8');
      await fill(name, '再次输入');
      await click(button('清空待追加内容'));
      expect(count.value).toBe('1.8');
      expect(dirty.current).toBe(true);
      expect(button('提交审核').disabled).toBe(true);
      expect(writes).toHaveLength(0);
    } finally {
      await close();
    }
  });

  for (const fault of ['offline', 'bad-body'] as const) {
    it('未确认写入先只读核对，再手动重试同一操作 · ' + fault, async () => {
      const { get, button, click, fill, dirty, writes, close, container } = await openDesk(false, fault);
      try {
        await fill(get('[data-testid="wb-keywords-input"]'), '断网演练');
        await click(button('保存修改'));
        expect(dirty.current).toBe(true);
        expect(button('保存草稿更新').disabled).toBe(true);
        await click(button('核对操作结果'));
        expect(writes).toHaveLength(1);
        expect(container.textContent).toContain('尚未查到本次更新');
        expect(get('[data-testid="wb-keywords-input"]').value).toBe('断网演练');
        await click(button('保存修改'));
        expect(writes).toHaveLength(2);
        expect(writes[1]).toEqual(writes[0]);
        expect(dirty.current).toBe(false);
      } finally {
        await close();
      }
    });
  }

  it('上次保存已落库，核对时保留后续输入和未追加的链接', async () => {
    const { get, button, click, fill, dirty, writes, close, container } = await openDesk(false, 'lost');
    try {
      const field = get('[data-testid="wb-keywords-input"]');
      await fill(field, '首次修改');
      await click(button('保存修改'));
      await fill(field, '继续修改');
      await fill(get('[aria-label="链接标题"]'), '待补链接');
      await click(button('核对操作结果'));
      expect(writes).toHaveLength(1);
      expect(container.textContent).toContain('第 2 次修订');
      expect(get('[data-testid="wb-keywords-input"]').value).toBe('继续修改');
      expect(get('[aria-label="链接标题"]').value).toBe('待补链接');
      expect(dirty.current).toBe(true);
      expect(button('保存修改').disabled).toBe(true);
      await click(button('清空待追加内容'));
      await click(button('保存修改'));
      expect(writes[1]).toMatchObject({ rev: 2, payload: { fields: { keywords: ['继续修改'] } } });
      expect(writes[1].operation).not.toBe(writes[0].operation);
    } finally {
      await close();
    }
  });

  it('首次核对后才收到上次保存，继续保留第二次输入', async () => {
    const { get, button, click, fill, dirty, writes, close } = await openDesk(false, 'late');
    try {
      const field = get('[data-testid="wb-keywords-input"]');
      await fill(field, '晚到的请求');
      await click(button('保存修改'));
      await click(button('核对操作结果'));
      await fill(field, '第二次填写');
      await click(button('保存修改'));
      await click(button('核对操作结果'));
      expect(get('[data-testid="wb-keywords-input"]').value).toBe('第二次填写');
      expect(dirty.current).toBe(true);
      await click(button('保存修改'));
      expect(writes.map((row) => row.rev)).toEqual([1, 1, 2]);
      expect(writes[2].payload?.fields.keywords).toEqual(['第二次填写']);
      expect(dirty.current).toBe(false);
    } finally {
      await close();
    }
  });

  for (const fault of ['conflict', 'replay'] as const) {
    it('另一窗口的进度只展示，保留输入并禁止覆盖 · ' + fault, async () => {
      const { get, button, click, fill, dirty, writes, close, container } = await openDesk(false, fault);
      const confirm = vi.fn(() => false);
      vi.stubGlobal('confirm', confirm);
      try {
        await fill(get('[data-testid="wb-keywords-input"]'), '本页的修订');
        await click(button('保存修改'));
        if (fault === 'conflict') await click(button('核对操作结果'));
        expect(container.textContent).not.toContain('草稿已保存');
        expect(container.textContent).toContain('另一窗口的修订');
        await click(button('载入最新修订'));
        expect(confirm).toHaveBeenCalledOnce();
        expect(get('[data-testid="wb-keywords-input"]').value).toBe('本页的修订');
        expect(button('保存草稿更新').disabled).toBe(true);
        expect(writes).toHaveLength(1);
        expect(dirty.current).toBe(true);
      } finally {
        await close();
      }
    });
  }

  it('只勾选核对项时刷新也须确认，取消刷新保留勾选和意见', async () => {
    const { get, button, click, fill, dirty, writes, close } = await openDesk(true);
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    try {
      const check = get('input[type="checkbox"]');
      check.checked = true;
      await click(check);
      expect(dirty.current).toBe(true);
      await click(button('刷新进度'));
      expect(confirm).toHaveBeenCalledOnce();
      expect(get('input[type="checkbox"]').checked).toBe(true);
      await fill(get('textarea'), '核对合成示例');
      await click(button('← 协作列表'));
      expect(confirm).toHaveBeenCalledTimes(2);
      expect(get('textarea').value).toBe('核对合成示例');
      expect(button('确认采纳').disabled).toBe(false);
      expect(writes).toHaveLength(0);
    } finally {
      await close();
    }
  });
});
