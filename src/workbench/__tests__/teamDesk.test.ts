import { act, createElement } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TeamDesk } from '../components/TeamDesk';
import {
  catalog,
  Problem,
  teamBase,
  type Entry,
  type Identity,
  type Payload,
  type Revision,
} from '../teamContract';
import type { RequestTeam } from '../team';
import { euroProtocol } from '../../utils/crashReportDisplay';
import { clickElement, installFakeDom, setInputValue, setSelectValue, type FakeElement } from './domTestHarness';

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
type AlterReply = (detail: { item: Entry; history: Revision[] }) => void;

// Mount the real editor, including both sets of save/submit buttons.
async function openDesk(
  admin = false,
  fault?:
    | 'offline'
    | 'lost'
    | 'late'
    | 'conflict'
    | 'replay'
    | 'bad-body'
    | 'bad-list'
    | 'bad-field'
    | 'bad-time'
    | AlterReply,
  kind: Entry['kind'] = 'edit_car',
  fields?: Payload['fields'],
  target = car.id,
  ownerPost?: 'draft' | 'reviewing' | 'accepted' | 'unconfirmed',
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
    rev: admin ? 3 : 1,
    kind,
    title,
    target,
    author: 'editor',
    name: '编辑',
    updated: 1,
    base: teamBase,
    authorActive: 1,
    reason: '',
    payload: fields
      ? { ...payload, fields }
      : kind === 'version'
        ? {
            ...payload,
            fields: { modelYear: 2025, generation: 1, power: 'unknown', trim: null, sourceUrl: '' },
          }
        : payload,
    status: admin ? 'reviewing' : 'draft',
  };
  if (ownerPost === 'draft') {
    me.user.id = item.author = 'owner';
    item.name = '站长';
  } else if (ownerPost) {
    item.author = 'owner';
    item.name = '站长';
    item.status = ownerPost === 'reviewing' ? 'reviewing' : 'accepted';
    item.rev = item.status === 'accepted' ? 4 : 3;
    if (ownerPost === 'accepted') item.independentlyAccepted = true;
  }
  const writes: { action: string; rev: number; payload?: Payload; operation: string }[] = [];
  let listReads = 0;
  const api: RequestTeam = async <T>(path: string, body?: unknown) => {
    if (path.startsWith('drafts?confirm=inbox') && !body) return {items:[],more:false,waiting:0,returned:0,deferred:0} as T;
    if (path === 'drafts?gallery=access' && !body) return {allowed:true} as T;
    if (path.startsWith('drafts?offset=')) {
      if (listReads++ && fault === 'bad-list') return {} as T;
      const { payload: _payload, reason: _reason, authorActive: _active, independentlyAccepted: _accepted, ...card } = item;
      return { items: [card], more: false } as T;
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
      if (row.action === 'submit') item.status = 'submitted';
      if (writes.length === 1 && fault === 'lost') throw new Problem('未收到回执', 0);
      if (fault === 'conflict' || fault === 'replay') {
        item = { ...item, rev: fault === 'replay' ? 3 : 2, payload: { ...payload, note: '另一窗口的修订' } };
        if (fault === 'conflict') throw new Problem('修订冲突', 409);
      }
    }
    const history = Array.from({ length: item.rev }, (_, i): Revision => {
      const rev = item.rev - i;
      if (ownerPost && ownerPost !== 'draft') {
        const action = (['save', 'submit', 'start', 'accept'] as const)[rev - 1];
        return { rev, action, name: rev < 3 ? '站长' : '审核编辑', reason: '', updated: 1 };
      }
      const action =
        admin && rev === 3
          ? 'start'
          : (admin || item.status === 'submitted') && rev === 2
            ? 'submit'
            : 'save';
      return { rev, action, name: action === 'start' ? '站长' : '编辑', reason: '', updated: 1 };
    });
    const reply = structuredClone({ item, history });
    if (typeof fault === 'function') fault(reply);
    return reply as T;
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

describe('站长投稿的发布核对', () => {
  it('站长本人修改选购文字时提示无法代审，恢复后清除，保存和送审仍由本人决定', async () => {
    const desk = await openDesk(false, undefined, 'edit_car', payload.fields, car.id, 'draft');
    const notice = () => desk.container.textContent;
    try {
      expect(notice()).not.toContain('超出编辑代审范围');
      await desk.fill(desk.get('[data-testid="wb-pitfall-0"]'), '合成提醒');
      expect(notice()).toContain('买前留意 · 第 1 条');
      expect(notice()).toContain('超出编辑代审范围');
      expect(notice()).toContain('不能自审');
      expect(notice()).toContain('同车不能另开修订');
      expect(desk.writes).toEqual([]);
      await desk.click(desk.button('恢复第 1 条原文'));
      expect(notice()).not.toContain('超出编辑代审范围');
      await desk.fill(desk.get('[data-testid="wb-advice-recommended-trim-input"]'), '合成推荐配置');
      await desk.click(desk.button('保存修改'));
      expect(desk.writes).toHaveLength(1);
      expect(desk.writes[0].payload?.fields).toEqual({ ...payload.fields, 'groupAdvice.recommendedTrim': '合成推荐配置' });
      expect(notice()).toContain('超出编辑代审范围');
      expect(desk.button('提交审核').disabled).toBe(false);
      expect(desk.dirty.current).toBe(false);
    } finally { await desk.close(); }
  });

  it('站长硬件稿提示另需硬件权限，已核验车型和版本申请不能代审，普通编辑不误报', async () => {
    const hardware = await openDesk(false, undefined, 'edit_car', { 'hardware.airbags.baseCount': 8 }, car.id, 'draft');
    try {
      expect(hardware.container.textContent).toContain('有硬件审核权限的编辑');
      expect(hardware.container.textContent).not.toContain('超出编辑代审范围');
    } finally { await hardware.close(); }
    for (const [kind, target] of [['edit_car', 'haval-h6-classic-2024'], ['version', car.id]] as const) {
      const desk = await openDesk(false, undefined, kind, undefined, target, 'draft');
      try {
        expect(desk.container.textContent).toContain('超出编辑代审范围');
        expect(desk.writes).toEqual([]);
      } finally { await desk.close(); }
    }
    const editor = await openDesk(false, undefined, 'edit_car', { 'groupAdvice.oneLiner': '编辑建议' });
    try {
      expect(editor.container.textContent).not.toContain('超出编辑代审范围');
      expect(editor.button('提交审核').disabled).toBe(false);
    } finally { await editor.close(); }
  });

  it('站长附上仅供核对的图片后仍超出代审范围，不建议删图或代替作者提交', async () => {
    const desk = await openDesk(false, ({ item }) => {
      item.payload.images = [{
        usage: 'proof', photo: '98765432-aaaa-428a-8c8d-456789abcdef',
        category: 'other', source: '合成原件', caption: '合成图注',
      }];
    }, 'edit_car', payload.fields, car.id, 'draft');
    try {
      expect(desk.container.textContent).toContain('带图稿件超出编辑代审范围');
      expect(desk.writes).toHaveLength(0);
    } finally { await desk.close(); }
  });

  it('同车提醒可供作者和审核人核对，不代表已发布，也不会代替核对或触发写入', async () => {
    for (const admin of [false, true]) {
      const desk = await openDesk(admin, ({ item }) => { item.relatedChange = true; });
      try {
        expect(desk.container.textContent).toContain('同车另有稿件');
        expect(desk.container.textContent).not.toContain('已在官网核对');
        expect(desk.button(admin ? '确认采纳' : '提交审核').disabled).toBe(admin);
        expect(desk.dirty.current).toBe(false);
        expect(desk.writes).toEqual([]);
      } finally { await desk.close(); }
    }
  });

  it('他人采纳的已核验车更正仍须单独复核，不能直接发布', async () => {
    const { container, all, button, click, writes, close } = await openDesk(
      true, undefined, 'edit_car', undefined, 'haval-h6-classic-2024', 'accepted',
    );
    try {
      expect(container.textContent).toContain('你的投稿已由其他成员采纳');
      expect(button('导出脱敏变更单').disabled).toBe(true);
      expect(container.textContent).toContain('高风险复核');
      expect(container.textContent).not.toContain('发布到官网');
      expect(all('button').map(b => b.textContent)).not.toContain('确认采纳');
      await click(button('← 协作列表'));
      expect(container.textContent).toContain('核对变更单');
      expect(container.textContent).not.toContain('交由他人核对');
      expect(writes).toEqual([]);
    } finally { await close(); }
  });
  it.each([
    [true, 'reviewing', '不能自审'],
    [true, 'unconfirmed', '无法确认由其他成员采纳'],
    [false, 'accepted', '仅可查看'],
  ] as const)('站长视角 %s，%s 时不显示发布或自审入口', async (admin, state, message) => {
    const { container, all, writes, close } = await openDesk(admin, undefined, 'edit_car', undefined, car.id, state);
    try {
      expect(container.textContent).toContain(message);
      expect(all('button').map(b => b.textContent).join(' ')).not.toMatch(/导出脱敏变更单|确认采纳|退回修改/);
      expect(writes).toEqual([]);
    } finally { await close(); }
  });
});

describe('已有测试修正 · 编辑与审核', () => {
  const source = catalog.find(c => c.crashTests.some(test => test.agency === 'IIHS') && c.crashTests.length > 1)!;
  const reportIndex = source.crashTests.findIndex(test => test.agency === 'IIHS');
  const report = source.crashTests[reportIndex];
  const fields = { agency: report.agency, reportUrl: report.reportUrl, reportIndex, 'fix.testedTrim': '合成配置' };

  it('站长投稿区分已有报告修正与新碰撞线索，不能当作普通车型修订代审', async () => {
    const lead = { agency: report.agency, reportUrl: report.reportUrl };
    for (const [values, category] of [[fields, '报告修正'], [lead, '碰撞线索']] as const) {
      const desk = await openDesk(false, undefined, 'report', values, source.id, 'draft');
      try {
        expect(desk.container.textContent).toContain(category + '超出编辑代审范围');
        expect(desk.writes).toEqual([]);
      } finally { await desk.close(); }
    }
  });

  it('只保存指定的修正，丢失回执后保留后续编辑，不自动重发', async () => {
    const { all, button, click, fill, dirty, writes, close } = await openDesk(false, 'lost', 'report', fields, source.id);
    try {
      const trim = all('input').find(el => el.value === '合成配置')!;
      expect(trim).toBeDefined();
      expect(dirty.current).toBe(false);
      await fill(trim, '第一次修正');
      expect(writes).toEqual([]);
      await click(button('保存修改'));
      await fill(trim, '回执前的输入');
      await click(button('核对操作结果'));
      expect(writes).toHaveLength(1);
      expect(writes[0].payload?.fields).toEqual({ ...fields, 'fix.testedTrim': '第一次修正' });
      expect(all('input').some(el => el.value === '回执前的输入')).toBe(true);
      expect(dirty.current).toBe(true);
      await click(button('恢复原值 · 送测配置'));
      expect(button('保存修改').disabled).toBe(true);
      expect(button('提交审核').disabled).toBe(true);
      expect(writes).toHaveLength(1);
    } finally {
      await close();
    }
  });

  it('站长核对原报告和逐项差异，无法代替编辑修改或新增申请', async () => {
    const { all, button, container, writes, close } = await openDesk(true, undefined, 'report', fields, source.id);
    try {
      expect(container.textContent).toContain('原车历史报告');
      expect(container.textContent).toContain('原资料　' + report.testedTrim);
      expect(container.textContent).toContain('建议值　合成配置');
      expect(all('input[type="checkbox"]')).toHaveLength(4);
      expect(all('button').some(el => /提出修正|修改 · 送测配置|保存修改/.test(el.textContent))).toBe(false);
      expect(button('接收修正建议').disabled).toBe(true);
      expect(writes).toEqual([]);
    } finally {
      await close();
    }
  });

  it('旧欧规修正可查看、退回或撤销，有问题的建议仍显示，修正前禁止采纳和导出', async () => {
    const source = catalog.find(c => c.crashTests.some(t => euroProtocol(t) === 'new'))!;
    const reportIndex = source.crashTests.findIndex(t => euroProtocol(t) === 'new');
    const { agency, reportUrl } = source.crashTests[reportIndex];
    const valid = { agency, reportUrl, reportIndex, 'fix.testedTrim': '合成送测配置' };
    const note = '历史建议没有列出四个分项';
    const old = { ...valid, 'fix.details.additionalNotes': note };
    const review = await openDesk(true, undefined, 'report', old, source.id);
    try {
      expect(review.container.textContent).toContain('修正对照 · 2 项修改');
      expect(review.container.textContent).toContain('建议值　' + note);
      expect(review.container.textContent).toContain('建议值　合成送测配置');
      expect(review.container.textContent).toContain('人工核对原规程');
      const checks = review.all('input[type="checkbox"]');
      expect(checks).toHaveLength(5);
      for (const c of checks) await review.click(c);
      await review.fill(review.get('textarea'), '请核对规程');
      expect(review.button('接收修正建议').disabled).toBe(true);
      expect(review.button('退回修改').disabled).toBe(false);
      expect(review.writes).toEqual([]);
    } finally { await review.close(); }
    const edit = await openDesk(false, undefined, 'report', old, source.id);
    try {
      const input = edit.all('textarea').find(t => t.defaultValue === note)!;
      expect(input).toBeDefined();
      expect(edit.button('撤销草稿').disabled).toBe(false);
      expect(edit.button('提交审核').disabled).toBe(true);
      await edit.fill(input, '尚未补齐');
      expect(input.value).toBe('尚未补齐');
      expect(edit.button('保存修改').disabled).toBe(true);
      expect(edit.writes).toEqual([]);
      await edit.click(edit.button('恢复原值 · 细项说明（含撞后救援）'));
      await edit.click(edit.button('保存修改'));
      expect(edit.writes[0].payload?.fields).toEqual(valid);
      expect(edit.button('提交审核').disabled).toBe(false);
    } finally { await edit.close(); }
    const history = await openDesk(true, undefined, 'report', old, source.id, 'accepted');
    try {
      expect(history.container.textContent).toContain('建议值　' + note);
      expect(history.container.textContent).toContain('人工核对原规程');
      expect(history.container.textContent).not.toContain('导出脱敏变更单');
      expect(history.writes).toEqual([]);
    } finally { await history.close(); }
  });

  it('刷新遇到换绑到同车另一份有效报告的异常回复，保留原申请', async () => {
    let first = true;
    const fault: AlterReply = ({ item, history }) => {
      if (first) { first = false; return; }
      const index = source.crashTests.findIndex((_, i) => i !== reportIndex);
      const next = source.crashTests[index];
      item.payload.fields = { ...fields, reportIndex: index, agency: next.agency, reportUrl: next.reportUrl };
      item.rev = 2;
      history.unshift({ ...history[0], rev: 2 });
    };
    const { all, button, click, container, writes, close } = await openDesk(false, fault, 'report', fields, source.id);
    try {
      await click(button('刷新进度'));
      expect(container.textContent).toContain('未收到完整修订');
      expect(all('input').some(el => el.value === '合成配置')).toBe(true);
      expect(writes).toEqual([]);
    } finally {
      await close();
    }
  });
});

describe('团队审核 · 修订与回执一致性', () => {
  const unusable: [string, AlterReply][] = [
    [
      '审核中缺少依据',
      ({ item }) => {
        item.payload.note = '';
      },
    ],
    [
      '审核中缺少变更项',
      ({ item }) => {
        item.payload.fields = {};
      },
    ],
    [
      '列表与同版标题不一致',
      ({ item }) => {
        item.title = item.payload.title = '其他标题';
      },
    ],
    [
      '操作与进度冲突',
      ({ history }) => {
        history[0].action = 'submit';
      },
    ],
    [
      '修订与记录意见不同',
      ({ history }) => {
        history[0].reason = '另一条意见';
      },
    ],
    [
      '末尾历史被截断',
      ({ history }) => {
        history.pop();
      },
    ],
  ];
  it.each(unusable)('%s时停留在列表，不呈现审核入口', async (_, alter) => {
    const { all, container, writes, close } = await openDesk(true, alter);
    try {
      expect(container.textContent).toContain('未收到完整修订');
      expect(all('input[type="checkbox"]')).toHaveLength(0);
      expect(writes).toHaveLength(0);
    } finally {
      await close();
    }
  });

  it('同版建议被替换时保留原内容和审核意见，允许署名变化', async () => {
    let reads = 0;
    const { get, button, click, fill, container, close } = await openDesk(true, ({ item }) => {
      if (++reads === 2) item.name = '新署名';
      if (reads === 3) item.payload.note = '回执中的其他内容';
    });
    try {
      await click(button('刷新进度'));
      expect(container.textContent).toContain('新署名');
      await fill(get('textarea'), '核对中');
      vi.stubGlobal('confirm', () => true);
      await click(button('刷新进度'));
      expect(container.textContent).toContain('未收到完整修订');
      expect(container.textContent).not.toContain('回执中的其他内容');
      expect(get('textarea').value).toBe('核对中');
    } finally {
      await close();
    }
  });

  it('提交审核的回执不可更换已存建议，待核对期间不重发', async () => {
    let replies = 0;
    const { button, click, container, writes, close } = await openDesk(false, ({ item }) => {
      if (++replies === 2) item.payload.fields['price.note'] = '回执中的其他建议';
    });
    try {
      await click(button('提交审核'));
      expect(container.textContent).toContain('未收到完整修订');
      expect(container.textContent).not.toContain('回执中的其他建议');
      await click(button('核对操作结果'));
      expect(container.textContent).toContain('载入最新修订');
      expect(writes).toHaveLength(1);
    } finally {
      await close();
    }
  });

  it('超过 80 次修订时允许读取最新记录，标明展示范围', async () => {
    const { container, close } = await openDesk(false, ({ item, history }) => {
      item.rev = 81;
      const [save] = history;
      history.splice(0, 1, ...Array.from({ length: 80 }, (_, i) => ({ ...save, rev: 81 - i })));
    });
    try {
      expect(container.textContent).toContain('最近 80 条，共 81 条');
      expect(container.textContent).not.toContain('未收到完整修订');
    } finally {
      await close();
    }
  });

  it('空摘要与空变更仍可留在草稿，不套用送审条件', async () => {
    const { button, container, close } = await openDesk(false, ({ item }) => {
      item.payload = { title, note: '', fields: {} };
    });
    try {
      expect(container.textContent).toContain('还没有修改车型资料');
      expect(button('提交审核')).toBeDefined();
    } finally {
      await close();
    }
  });
});

describe('团队审核 · 安全配置与原档占位值', () => {
  const original = catalog.find(
    (row) =>
      row.hardware.airbags.baseCount === 0 &&
      row.hardware.airbags.knee === false &&
      row.hardware.airbags.note,
  )!;
  const fields = { 'hardware.airbags.baseCount': null, 'hardware.airbags.knee': null };

  it('保留原始数值和布尔值，说明未核实的含义，原档说明不增加勾选项', async () => {
    const { container, all, close } = await openDesk(true, undefined, 'edit_car', fields, original.id);
    try {
      expect(container.textContent).toContain('原资料　0');
      expect(container.textContent).toContain('原资料　否');
      expect(container.textContent).toContain('不能据此认定未配备');
      expect(container.textContent).toContain(original.hardware.airbags.note);
      expect(container.textContent.match(/建议值　未核实/g)).toHaveLength(2);
      expect(all('input[type="checkbox"]')).toHaveLength(2);
    } finally {
      await close();
    }
  });

  it('同时修改说明时只在原资料侧保留原文，建议侧自由文本不做枚举翻译', async () => {
    const changes = { ...fields, 'hardware.airbags.note': 'full' };
    const { container, close } = await openDesk(true, undefined, 'edit_car', changes, original.id);
    try {
      expect(container.textContent.split(original.hardware.airbags.note!)).toHaveLength(2);
      expect(container.textContent).toContain('原资料　' + original.hardware.airbags.note);
      expect(container.textContent).toContain('建议值　full');
      expect(container.textContent).not.toContain('原气囊说明');
    } finally {
      await close();
    }
  });

  it('只修改主动安全时不展示无关的气囊说明', async () => {
    const old = catalog.find((row) => row.hardware.activeSafety.aebStandard === false)!;
    const changes = { 'hardware.activeSafety.aebStandard': null };
    const { container, close } = await openDesk(true, undefined, 'edit_car', changes, old.id);
    try {
      expect(container.textContent).toContain('不能据此认定未配备');
      expect(container.textContent).toContain('建议值　未核实');
      expect(container.textContent).not.toContain('原气囊说明');
    } finally {
      await close();
    }
  });

  it('0 和否仍按原类型显示，其他字段的空值不解释为未核实', async () => {
    const changes = { 'hardware.airbags.baseCount': 0, 'hardware.activeSafety.l2Standard': false };
    const { container, close } = await openDesk(true, undefined, 'edit_car', changes);
    try {
      expect(container.textContent).toContain('建议值　0');
      expect(container.textContent).toContain('建议值　否');
      expect(container.textContent).toContain('建议的 0 或「否」须有明确依据');
      expect(container.textContent).not.toContain('原气囊说明');
    } finally {
      await close();
    }
    const old = catalog.find((row) => row.dataSourceNote)!;
    const other = await openDesk(true, undefined, 'edit_car', { dataSourceNote: null }, old.id);
    try {
      expect(other.container.textContent).toContain('建议值　未填写');
      expect(other.container.textContent).not.toContain('不能据此认定未配备');
    } finally {
      await other.close();
    }
  });
});

describe('团队新增车型 · 选择只用于当前申请', () => {
  async function start() {
    const desk = await openDesk();
    const { get, click, button } = desk;
    await click(button('← 协作列表'));
    await click(button('新增车型'));
    const energy = () => get('[aria-label="新增能源类型"]');
    const body = () => get('[aria-label="新增车身形式"]');
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    return { ...desk, energy, body, confirm };
  }

  it('尚未选择或手动清空时可直接取消，重新打开不会带入旧选项', async () => {
    const { button, close, click, fill, energy, body, confirm, dirty } = await start();
    try {
      expect(dirty.current).toBe(false);
      await fill(energy(), 'ev');
      expect(dirty.current).toBe(true);
      await fill(energy(), '');
      expect(dirty.current).toBe(false);
      await click(button('取消新增'));
      expect(confirm).not.toHaveBeenCalled();
      await click(button('新增车型'));
      expect(energy().value).toBe('');
      expect(body().value).toBe('');
      expect(button('开始填写').disabled).toBe(true);
    } finally {
      await close();
    }
  });

  it('筛选和刷新保留选择，取消放弃也保留，确认放弃后两项均清空', async () => {
    const { button, click, fill, close, energy, body, confirm, dirty, writes } = await start();
    try {
      await fill(energy(), 'ev');
      await fill(body(), 'mpv');
      await click(button('刷新列表'));
      await click(button('我的'));
      expect(confirm).not.toHaveBeenCalled();
      await click(button('取消新增'));
      expect(confirm).toHaveBeenCalledTimes(1);
      expect(energy().value).toBe('ev');
      expect(body().value).toBe('mpv');
      expect(dirty.current).toBe(true);
      confirm.mockReturnValue(true);
      await click(button('取消新增'));
      expect(dirty.current).toBe(false);
      await click(button('新增车型'));
      expect(energy().value).toBe('');
      expect(body().value).toBe('');
      expect(button('开始填写').disabled).toBe(true);
      expect(writes).toHaveLength(0);
    } finally {
      await close();
    }
  });

  it('只选一项时打开已有申请也先确认，完成切换后清除旧选择', async () => {
    const { all, button, click, fill, close, body, confirm, dirty } = await start();
    try {
      const existing = () => all('button').find((el) => el.textContent.includes(title))!;
      await fill(body(), 'sedan');
      await click(existing());
      expect(confirm).toHaveBeenCalledOnce();
      expect(body().value).toBe('sedan');
      confirm.mockReturnValue(true);
      await click(existing());
      expect(dirty.current).toBe(false);
      await click(button('← 协作列表'));
      await click(button('新增车型'));
      expect(body().value).toBe('');
    } finally {
      await close();
    }
  });

  it('开始填写不要求放弃当前选择，首个字段尚未改动时返回也需确认', async () => {
    const { button, click, fill, close, energy, body, confirm, dirty, writes } = await start();
    try {
      await fill(energy(), 'hybrid');
      await fill(body(), 'suv');
      await click(button('开始填写'));
      expect(confirm).not.toHaveBeenCalled();
      expect(dirty.current).toBe(true);
      await click(button('← 协作列表'));
      expect(confirm).toHaveBeenCalledOnce();
      expect(button('保存为草稿')).toBeDefined();
      confirm.mockReturnValue(true);
      await click(button('← 协作列表'));
      expect(dirty.current).toBe(false);
      await click(button('新增车型'));
      expect(energy().value).toBe('');
      expect(body().value).toBe('');
      expect(writes).toHaveLength(0);
    } finally {
      await close();
    }
  });
});

describe('团队审核 · 逐条核对来源', () => {
  const url = 'https://www.miit.gov.cn/synthetic/first';
  const link = { type: 'official-spec', label: 'full', url };
  const version = { modelYear: 2025, generation: 1, power: 'unknown', trim: null, sourceUrl: url };
  const report = { agency: 'C-IASI', reportUrl: 'https://www.ciasi.org.cn/products/show-906.html' };

  it('原资料仅展示一次，逐条列出新增来源，原样保留自由文本与网址', async () => {
    const second = { ...link, label: 'standard-curtain-airbag', url: url + '-second' };
    const fields = { referenceLinks: [...car.referenceLinks, link, second] };
    const { all, container, get, button, fill, dirty, writes, close } = await openDesk(
      true,
      undefined,
      'edit_car',
      fields,
    );
    try {
      expect(container.textContent).toContain('本次新增 2 条');
      for (const original of car.referenceLinks) {
        expect(container.textContent.split(original.url)).toHaveLength(2);
      }
      expect(container.textContent).toContain('full');
      expect(container.textContent).toContain(second.label);
      expect(all('a').map((a) => a.getAttribute('href'))).toEqual([url, second.url]);
      expect(all('input[type="checkbox"]')).toHaveLength(1);
      expect(dirty.current).toBe(false);
      await fill(get('textarea'), '本机核对');
      expect(button('确认采纳').disabled).toBe(true);
      expect(writes).toHaveLength(0);
    } finally {
      await close();
    }
  });

  it.each([
    ['version', version, url],
    ['report', report, report.reportUrl],
    ['edit_car', { referenceLinks: [...car.referenceLinks, link] }, url],
  ] as const)('%s 详情仅为校验过的来源提供独立窗口，不传递来源页面', async (kind, fields, address) => {
    const { all, get, close } = await openDesk(true, undefined, kind, fields);
    try {
      expect(all('a')).toHaveLength(1);
      const a = get('a');
      expect(a.textContent).toContain(address);
      expect(a.getAttribute('href')).toBe(address);
      expect(a.getAttribute('target')).toBe('_blank');
      expect(a.getAttribute('rel')).toBe('noopener noreferrer');
      expect(a.getAttribute('referrerPolicy')).toBe('no-referrer');
      expect(a.className).toContain('min-h-11');
    } finally {
      await close();
    }
  });

  it.each([
    ['edit_car', { 'price.note': url }],
    ['version', { ...version, trim: url, sourceUrl: '' }],
    ['version', { ...version, sourceUrl: 'https://example.org/synthetic' }],
    ['report', { ...report, reportUrl: url }],
    [
      'edit_car',
      { referenceLinks: [...car.referenceLinks, { ...link, url: 'http://www.miit.gov.cn/test' }] },
    ],
  ] as const)('%s 不将普通文本、空链接或不符合来源规则的内容变成跳转入口', async (kind, fields) => {
    const { all, close } = await openDesk(true, undefined, kind, fields);
    try {
      expect(all('a')).toHaveLength(0);
    } finally {
      await close();
    }
  });

  it('编辑中的文本不会生成可点击链接，新增长网址可完整核对', async () => {
    const fields = { referenceLinks: [...car.referenceLinks, link] };
    const { all, button, close } = await openDesk(false, undefined, 'edit_car', fields);
    try {
      expect(all('a')).toHaveLength(0);
      const entry = button('移除新增链接').parentElement!;
      expect(entry.textContent).toContain(url);
      expect(entry.querySelector('span')?.className).toContain('break-all');
      expect(entry.querySelector('span')?.className).toContain('flex-col');
    } finally {
      await close();
    }
  });
});

describe('团队车型修订 · 保留原始输入', () => {
  it('买前留意按条保存和恢复，保留其他条目及未完成的输入', async () => {
    const target = catalog.find(c => c.groupAdvice.pitfalls.length === 2)!;
    const [a,b] = target.groupAdvice.pitfalls;
    const key = 'groupAdvice.pitfalls.0';
    const desk = await openDesk(false, undefined, 'edit_car', { ...payload.fields, [key]: '先前的建议' }, target.id);
    const field = (i: number) => desk.get('[data-testid="wb-pitfall-' + i + '"]');
    try {
      expect(desk.container.textContent).toContain('建议值　先前的建议');
      expect(desk.all('button').some(button => button.textContent === '恢复第 2 条原文')).toBe(false);
      await desk.fill(field(1), '另一个建议');
      await desk.click(desk.button('恢复第 1 条原文'));
      expect(field(0).value).toBe(a);
      expect(field(1).value).toBe('另一个建议');
      expect(desk.button('提交审核').disabled).toBe(true);
      expect(desk.writes).toHaveLength(0);
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[0].payload?.fields).toEqual({ ...payload.fields, 'groupAdvice.pitfalls.1': '另一个建议' });
      for (const invalid of ['　', ' ' + a, '含\t制表符']) {
        await desk.fill(field(1), invalid);
        expect(desk.button('保存修改').disabled).toBe(true);
        expect(desk.button('提交审核').disabled).toBe(true);
      }
      await desk.fill(desk.get('[data-testid="wb-airbags-base-count"]'), '1.2');
      await desk.click(desk.button('恢复第 2 条原文'));
      expect(field(1).value).toBe(b);
      expect(desk.button('保存修改').disabled).toBe(true);
      expect(target.groupAdvice.pitfalls).toEqual([a,b]);
      expect(desk.writes).toHaveLength(1);
    } finally { await desk.close(); }
  });
  it('审核只读对照每一条买前留意，原文和自由文本不套用枚举', async () => {
    const target = catalog.find(c => c.groupAdvice.pitfalls.length === 2)!;
    const fields = { 'groupAdvice.pitfalls.0': 'unknown', 'groupAdvice.pitfalls.1': 'full' };
    const desk = await openDesk(true, undefined, 'edit_car', fields, target.id);
    try {
      const text = desk.container.textContent;
      expect(text).not.toContain('groupAdvice');
      expect(text).not.toContain('恢复第');
      expect(desk.all('[data-testid="wb-pitfall-0"]')).toHaveLength(0);
      for (const [i, value] of target.groupAdvice.pitfalls.entries()) {
        expect(text).toContain('已核对买前留意 · 第 ' + (i+1) + ' 条');
        expect(text).toContain('原资料　' + value);
      }
      expect(text).toContain('建议值　unknown');
      expect(text).toContain('建议值　full');
      const checks = desk.all('input[type="checkbox"]');
      await desk.fill(desk.get('textarea'), '合成核对意见');
      checks[0].checked = true;
      await desk.click(checks[0]);
      expect(desk.button('确认采纳').disabled).toBe(true);
      checks[1].checked = true;
      await desk.click(checks[1]);
      expect(desk.button('确认采纳').disabled).toBe(false);
    } finally { await desk.close(); }
  });
  it('原档没有气帘形态时，改回待核实只撤销形态建议，保留标配状态和其他编辑', async () => {
    const target = catalog.find(c => c.hardware.airbags.curtainType === undefined &&
      c.hardware.airbags.curtainStandard === false)!;
    const desk = await openDesk(false, undefined, 'edit_car', {
      'hardware.airbags.curtainStandard': true,
      'hardware.airbags.curtainType': 'full',
      'hardware.airbags.note': '保留本次备注',
    }, target.id);
    try {
      const select = desk.get('[data-testid="wb-curtain-type-select"]');
      await act(async () => setSelectValue(select, 'unknown'));
      expect(desk.dirty.current).toBe(true);
      expect(desk.button('提交审核').disabled).toBe(true);
      expect(desk.writes).toHaveLength(0);
      await desk.click(desk.button('保存修改'));
      expect(desk.writes).toHaveLength(1);
      expect(desk.writes[0].payload?.fields).toEqual({
        'hardware.airbags.curtainStandard': true,
        'hardware.airbags.note': '保留本次备注',
      });
      expect(target.hardware.airbags).not.toHaveProperty('curtainType');
    } finally { await desk.close(); }
  });

  it('旧稿已存待核实时，编辑其他内容不清理原稿，作者可以手动恢复未填写状态', async () => {
    const target = catalog.find(c => c.hardware.airbags.curtainType === undefined)!;
    const field = 'hardware.airbags.curtainType';
    const desk = await openDesk(false, undefined, 'edit_car', { [field]: 'unknown' }, target.id);
    try {
      expect(desk.dirty.current).toBe(false);
      await desk.fill(desk.get('[data-testid="wb-advice-recommended-trim-input"]'), '保留本次说明');
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[0].payload?.fields[field]).toBe('unknown');
      await desk.click(desk.button('恢复原值 · 未填写'));
      expect(desk.writes).toHaveLength(1);
      expect(desk.container.textContent).not.toContain('恢复原值 · 未填写');
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[1].payload?.fields).toEqual({ 'groupAdvice.recommendedTrim': '保留本次说明' });
    } finally { await desk.close(); }
  });

  it.each([
    ['full', 'unknown', '前后贯穿式全覆盖'],
    ['short', 'none', '短气帘（非完整贯穿）'],
    ['unknown', 'full', '形态待核实'],
  ] as const)('恢复原档 %s 时不提交占位值或改写原车', async (original, proposed, label) => {
    const target = catalog.find(c => c.hardware.airbags.curtainType === original)!;
    const desk = await openDesk(false, undefined, 'edit_car',
      { ...payload.fields, 'hardware.airbags.curtainType': proposed }, target.id);
    try {
      await desk.click(desk.button('恢复原值 · ' + label));
      expect(desk.writes).toHaveLength(0);
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[0].payload?.fields).toEqual(payload.fields);
      expect(target.hardware.airbags.curtainType).toBe(original);
    } finally { await desk.close(); }
  });

  it('原车标配气帘，改短并确认移除冲突标签后，恢复形态不会留下孤立的标签修改', async () => {
    const target = catalog.find(c => c.hardware.airbags.curtainType === undefined &&
      c.safetyTags.includes('standard-curtain-airbag'))!;
    const desk = await openDesk(false, undefined, 'edit_car', payload.fields, target.id);
    try {
      const select = desk.get('[data-testid="wb-curtain-type-select"]');
      await act(async () => setSelectValue(select, 'short'));
      const remove = '[data-testid="wb-remove-curtain-tag-btn"]';
      await desk.click(desk.get(remove));
      expect(desk.all(remove)).toHaveLength(0);
      await desk.click(desk.button('恢复原值 · 未填写'));
      expect(desk.writes).toHaveLength(0);
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[0].payload?.fields).toEqual(payload.fields);
      expect(target.safetyTags).toContain('standard-curtain-airbag');
    } finally { await desk.close(); }
  });

  it('撤销短气帘时，只有形态和标配都还原才撤销由冲突引起的标签移除', async () => {
    const target = catalog.find(c => c.hardware.airbags.curtainType === undefined &&
      c.safetyTags.includes('standard-curtain-airbag'))!;
    const tags = target.safetyTags.filter(tag => tag !== 'standard-curtain-airbag');
    const desk = await openDesk(false, undefined, 'edit_car', {
      ...payload.fields, safetyTags: tags,
      'hardware.airbags.curtainStandard': false, 'hardware.airbags.curtainType': 'short',
    }, target.id);
    try {
      await desk.click(desk.button('恢复原值 · 未填写'));
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[0].payload?.fields).toEqual({
        ...payload.fields, safetyTags: tags, 'hardware.airbags.curtainStandard': false,
      });
      const standard = desk.get('[data-testid="wb-bool-curtainStandard"]');
      await act(async () => setSelectValue(standard, 'true'));
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[1].payload?.fields).toEqual(payload.fields);
      expect(target.safetyTags).toContain('standard-curtain-airbag');
    } finally { await desk.close(); }
  });

  it('原档有明确形态时，选择待核实仍是修改，不得当作还原', async () => {
    const target = catalog.find(c => c.hardware.airbags.curtainType === 'short')!;
    const desk = await openDesk(false, undefined, 'edit_car', payload.fields, target.id);
    try {
      expect(desk.container.textContent).not.toContain('恢复原值');
      const select = desk.get('[data-testid="wb-curtain-type-select"]');
      await act(async () => setSelectValue(select, 'unknown'));
      await desk.click(desk.button('保存修改'));
      expect(desk.writes[0].payload?.fields).toEqual({
        ...payload.fields, 'hardware.airbags.curtainType': 'unknown',
      });
    } finally { await desk.close(); }
  });

  it('团队单一操作栏保留送审保护，长建议可以直接多行填写', async () => {
    const { container, get, button, click, fill, writes, close } = await openDesk();
    try {
      expect(container.querySelectorAll('[data-testid="wb-save-draft-btn"],[data-testid="wb-submit-draft-btn"]')).toHaveLength(0);
      expect(container.textContent).not.toMatch(/群内共识|提交人工审核|保存草稿更新/);
      expect(container.textContent).toContain('版本差异与选购建议');
      const field = get('[data-testid="wb-advice-recommended-trim-input"]');
      expect(field.tagName).toBe('TEXTAREA');
      const suggestion = '仅限两款演练资料。\n待核实。';
      await fill(field, suggestion);
      expect(button('提交审核').disabled).toBe(true);
      await click(button('保存修改'));
      expect(writes).toHaveLength(1);
      expect(writes[0].payload?.fields['groupAdvice.recommendedTrim']).toBe(suggestion);
    } finally { await close(); }
  });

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
        for (const text of ['保存修改', '提交审核']) {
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
        for (const text of ['保存修改', '提交审核']) {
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

  it('含制表符的旧稿可查看并手动修正，不自动清理、保存或提交', async () => {
    const text = '合成\t词';
    const edit = await openDesk(false, undefined, 'edit_car', { keywords: [text] });
    try {
      const input = edit.get('[data-testid="wb-keywords-input"]');
      expect(input.value).toBe(text);
      expect(edit.dirty.current).toBe(false);
      expect(edit.container.textContent).toContain('制表符');
      expect(edit.button('提交审核').disabled).toBe(true);
      expect(edit.button('撤销草稿').disabled).toBe(false);
      await edit.fill(input, '合成\t修改');
      expect(edit.button('保存修改').disabled).toBe(true);
      expect(edit.writes).toHaveLength(0);
      await edit.fill(input, '合成修改');
      expect(edit.container.textContent).not.toContain('制表符');
      await edit.click(edit.button('保存修改'));
      expect(edit.writes).toHaveLength(1);
      expect(edit.writes[0].payload?.fields).toEqual({ keywords: ['合成修改'] });
    } finally {
      await edit.close();
    }
    const review = await openDesk(true, undefined, 'edit_car', { keywords: [text] });
    try {
      expect(review.container.textContent).toContain('请退回修改后再采纳');
      await review.click(review.get('input[type="checkbox"]'));
      await review.fill(review.get('textarea'), '请核对文字');
      expect(review.button('确认采纳').disabled).toBe(true);
      expect(review.button('退回修改').disabled).toBe(false);
      expect(review.writes).toHaveLength(0);
    } finally {
      await review.close();
    }
  });
  it.each([
    ['广汽丰田官网', 'https://www.gac-toyota.com.cn/specs?car=%E5%A8%81%E5%85%B0%E8%BE%BE', '保留 car 车型参数'],
    ['一汽大众官网', 'https://vw.faw-vw.com/#/CarParamDetails?vsid=27', '去掉额外参数'],
    ['上汽大众官网', 'https://m.svw-volkswagen.com/carconfig/newsummary?customSeriesCode=4f8d6618005ec93a&customSubCode=2027_0', '去掉额外参数'],
  ])('追加%s配置表后可保存，复核时保留车型地址', async (label, url, hint) => {
    const edit = await openDesk();
    try {
      const address = edit.get('[aria-label="外链地址"]');
      await edit.fill(edit.get('[aria-label="链接标题"]'), label);
      await edit.fill(address, url + '&extra=1');
      await edit.click(edit.button('追加外链'));
      expect(edit.container.textContent).toContain(hint);
      expect(address.value).toBe(url + '&extra=1');
      await edit.fill(address, url);
      await edit.click(edit.button('追加外链'));
      expect(address.value).toBe('');
      expect(edit.writes).toHaveLength(0);
      await edit.click(edit.button('保存修改'));
      expect(edit.writes[0].payload?.fields.referenceLinks).toEqual([
        ...car.referenceLinks, { type: 'official-spec', label, url },
      ]);
      expect(edit.container.textContent).toContain('草稿已保存');
    } finally {
      await edit.close();
    }
    const review = await openDesk(true, undefined, 'edit_car', edit.writes[0].payload!.fields);
    try {
      expect(review.all('a').map((a) => a.getAttribute('href'))).toEqual([url]);
      expect(review.container.textContent).toContain(label);
      expect(review.writes).toHaveLength(0);
    } finally {
      await review.close();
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
      expect(container.querySelector('[data-testid="wb-submit-draft-btn"]')).toBeNull();
      expect(button('提交审核').disabled).toBe(true);
      await click(button('← 协作列表'));
      expect(confirm).toHaveBeenCalledOnce();
      expect(name.value).toBe('合成来源');
      await fill(url, 'https://example.org/synthetic');
      await click(button('追加外链'));
      expect(container.textContent).toContain('来源域名暂未收录');
      expect(url.value).toBe('https://example.org/synthetic');
      await fill(get('[data-testid="wb-keywords-input"]'), '演练修改');
      expect(container.querySelector('[data-testid="wb-save-draft-btn"]')).toBeNull();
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
        expect(button('保存修改').disabled).toBe(true);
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
        expect(button('保存修改').disabled).toBe(true);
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
