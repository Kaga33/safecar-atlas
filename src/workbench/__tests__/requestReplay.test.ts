import { act, createElement, type ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  changeVersion, clearPendingWrites, createSubmission, deleteEvidence, fetchBaseCatalog, fetchHealth, fetchSession,
  listReportLeads, pendingReports, previewMapping, receiveReportLead, reviewTransition, sendReportLead,
  submitDraft, toggleKillSwitch, updateDraft, uploadEvidence, validQueue, versionRequests,
  type Proposal, type VersionRequest, WorkbenchApiError,
} from '../api';
import type { CarModel } from '../../types/car';
import type { SubmissionSummary } from '../types';
import { createBlankNewCarDraft } from '../formHints';
import { formatApiErrorZh, formatDiffValueZh, formatFieldPathZh, formatActorLabel } from '../zhLabels';
import { ReportPanel } from '../components/ReportPanel';
import { VersionPanel } from '../components/VersionPanel';
import { clickElement, FakeEvent, installFakeDom, setInputValue } from './domTestHarness';

const draft = {
  id: 'a', version: 1, status: 'draft', kind: 'edit_car', title: '试填', summaryNote: '', targetCarId: 'car',
  authorId: 'demo', participantUserIds: ['demo'], blockingCodes: [], reviewHistory: [], evidenceAssets: [],
  riskReasons: [], eligible03cScopes: [], validationWarnings: [], validationErrors: [],
  carPayload: { ...createBlankNewCarDraft('demo'), id: 'car' },
};
const payload = {
  kind: 'edit_car' as const, targetCarId: 'car', title: '试填', summaryNote: '', carPayload: draft.carPayload as CarModel,
};
const reply = (data: unknown, status = 200) => Response.json(data, { status });
const reordered = (object: object) => Object.fromEntries(Object.entries(object).reverse());
const missing = { code: 'WRITE_UNCONFIRMED' } satisfies Partial<WorkbenchApiError>;
const invalid = { code: 'INVALID_RESPONSE' };
const now = '2026-12-22T00:00:00Z';

function service(...responses: (Response | Error)[]) {
  const keys: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_: string, init: RequestInit) => {
    keys.push(new Headers(init.headers).get('Idempotency-Key')!);
    const response = responses.shift();
    if (!response || response instanceof Error) throw response ?? new Error('unexpected request');
    return response;
  }));
  return keys;
}

afterEach(() => {
  clearPendingWrites();
  vi.unstubAllGlobals();
});

it('未知枚举和自由文本保留原文，仅修改后可以读草稿图注', () => {
  for (const word of ['constructor', 'toString', '__proto__']) {
    expect(formatDiffValueZh(word, 'energyType')).toBe(word);
    expect(formatDiffValueZh(word, 'price.note')).toBe(word);
    expect(formatFieldPathZh(word)).toContain(word);
    expect(formatActorLabel(word)).toBe(word);
  }
  const image = { url: '/images/evidence/example/test.webp', caption: '' };
  const carEvidenceImages = [{ ...image, caption: '新图注' }];
  for (const side of [undefined, 'before', 'after'] as const) {
    const text = formatDiffValueZh(image, 'evidenceImages', { carEvidenceImages, side });
    expect(text.includes('新图注')).toBe(side === 'after');
  }
});

describe('本机只在同一次操作结果未确认时复用请求编号', () => {
  it('创建和保存必须读回本次完整内容，标题、摘要按服务规则去掉首尾空格', async () => {
    const sent = { ...payload, title: ' 试填 ', summaryNote: ' 测试 ' };
    const confirmed = { ...draft, summaryNote: '测试' };
    const saved = { ...confirmed, version: 2 };
    const keys = service(reply(draft), reply(confirmed), reply({ ...saved, title: '上次标题' }),
      reply({ ...saved, carPayload: { ...saved.carPayload, keywords: undefined } }),
      reply({ ...saved, carPayload: { ...saved.carPayload, keywords: ['过期内容'] } }), reply(saved));
    await expect(createSubmission('actor', sent)).rejects.toMatchObject(missing);
    await expect(createSubmission('actor', sent)).resolves.toEqual(confirmed);
    const save = () => updateDraft('actor', draft.id, { ...sent, expectedVersion: 1 });
    for (let i = 0; i < 3; i++) await expect(save()).rejects.toMatchObject(missing);
    await expect(save()).resolves.toEqual(saved);
    expect(keys[0]).toBe(keys[1]);
    expect(new Set(keys.slice(2)).size).toBe(1);
  });

  it('草稿允许服务重排对象键、保留空值和省略未定义字段，仍逐项核对类型与数组顺序', async () => {
    const { hardware, price } = payload.carPayload;
    const airbags = { ...hardware.airbags, knee: false };
    const car = { ...payload.carPayload, hardware: { ...hardware, airbags }, keywords: ['一', '二'], dataSourceNote: undefined };
    const wrong = [
      { imageUrl: undefined }, { dataSourceNote: null }, { keywords: ['二', '一'] }, { price: { ...price, msrpMin: '0' } },
      { hardware: { ...hardware, airbags: { ...airbags, knee: 0 } } },
    ];
    const confirmed = { ...draft, carPayload: { ...reordered(car), hardware: reordered(car.hardware) } };
    const keys = service(...wrong.map(patch => reply({ ...draft, carPayload: { ...car, ...patch } })), reply(confirmed));
    const save = () => createSubmission('actor', { ...payload, carPayload: car });
    for (const _ of wrong) await expect(save()).rejects.toMatchObject(missing);
    await expect(save()).resolves.toEqual({ ...draft, carPayload: car });
    expect(new Set(keys).size).toBe(1);
  });

  it('上传回执匹配图片说明、来源、绑定项和修订，接受服务返回的默认值', async () => {
    const receipt = {
      submissionId: draft.id, submissionVersion: 2, assetId: 'ev_1', carId: 'car', previewUrl: '/api/workbench/evidence/ev_1',
      canonicalUrl: '/images/evidence/car/test.webp', repoRelPath: 'public/images/evidence/car/test.webp',
      sha256: 'a'.repeat(64), width: 10, height: 20, sizeBytes: 120,
      caption: '合成示例', category: 'other', sourceNote: '', boundFieldPath: 'evidenceImages',
    };
    const wrong = [{ sourceNote: '其他' }, { caption: '上次' }, { boundFieldPath: 'price.note' },
      { submissionId: 'other' }, { width: true }, { submissionVersion: 1 }, { sha256: undefined }];
    const keys = service(...wrong.map(patch => reply({ ...receipt, ...patch }, 201)), reply(receipt, 201));
    const upload = () => uploadEvidence('actor', draft.id, {
      expectedVersion: 1, imageBase64: 'YQ==', caption: ' 合成示例 ', category: 'other',
    });
    for (const _ of wrong) await expect(upload()).rejects.toMatchObject(missing);
    await expect(upload()).resolves.toEqual(receipt);
    expect(new Set(keys).size).toBe(1);
  });

  it('回执必须匹配原稿、车型、修订、动作和表单结构，审计临时冻结不清除待核对编号', async () => {
    const updated = { ...draft, version: 2 };
    const wrong = [
      draft, { ...updated, id: 'b' }, { ...updated, status: 'submitted' }, { ...updated, reviewHistory: null },
      { ...updated, carPayload: { id: 'car' } }, { ...updated, participantUserIds: undefined },
      { ...updated, targetCarId: 'other', carPayload: { ...draft.carPayload, id: 'other' } },
    ];
    const keys = service(...wrong.map(value => reply(value)), reply({ error: { code: 'AUDIT_ANCHOR_FROZEN' } }, 409),
      reply(updated));
    const save = () => updateDraft('actor', 'a', { expectedVersion: 1, carPayload: payload.carPayload });
    for (const _ of wrong) await expect(save()).rejects.toMatchObject(missing);
    await expect(save()).rejects.toMatchObject({ code: 'AUDIT_ANCHOR_FROZEN' });
    await expect(save()).resolves.toEqual(updated);
    expect(new Set(keys).size).toBe(1);
  });

  it('保存后拒绝旧版和残缺列表，允许筛选把原单排除', () => {
    const previous = draft as unknown as SubmissionSummary;
    const item = { ...previous, version: 2 };
    expect(validQueue({} as Parameters<typeof validQueue>[0], item)).toBe(false);
    expect(validQueue({ items: [item], total: 0 }, item)).toBe(false);
    expect(validQueue({ items: [previous], total: 1 }, item)).toBe(false);
    expect(validQueue({ items: [{ ...item, status: 'submitted' }], total: 1 }, item)).toBe(false);
    expect(validQueue({ items: [{ ...item, status: 'human_approved_blocked_awaiting_03c' }], total: 1 })).toBe(true);
    for (const status of ['constructor', '__proto__', 'unknown', ['draft']]) {
      expect(validQueue({ items: [{ ...item, status } as SubmissionSummary], total: 1 })).toBe(false);
    }
    expect(validQueue({ items: [item], total: 1 }, item)).toBe(true);
    expect(validQueue({ items: [], total: 0 }, item)).toBe(true);
  });

  it('删除图片不能接受另一张图的回执，送审不通过也应识别已提交的修订', async () => {
    const keys = service(reply({ deleted: true, assetId: 'other', submissionVersion: 2 }),
      reply({ deleted: true, assetId: 'pic', submissionVersion: 2 }),
      reply({ ...draft, status: 'validation_failed', version: 3 }));
    await expect(deleteEvidence('actor', 'a', 'pic', 1)).rejects.toMatchObject(missing);
    await expect(deleteEvidence('actor', 'a', 'pic', 1)).resolves.toMatchObject({ assetId: 'pic' });
    expect(keys[0]).toBe(keys[1]);
    await expect(submitDraft('actor', 'a', 2)).resolves.toMatchObject({ status: 'validation_failed' });
  });

  it('网络中断、非 JSON、缺字段和内部异常都不能冒充成功，成功后再次新建使用新编号', async () => {
    const keys = service(new Error('offline'), new Response('<html>'), reply({}),
      reply({ error: { code: 'INTERNAL_ERROR' } }, 500), reply(draft, 201), reply(draft, 201));
    const save = () => createSubmission('test-a', structuredClone(payload));
    for (let i = 0; i < 4; ++i) {
      await expect(save()).rejects.toMatchObject(missing);
      expect(keys).toHaveLength(i + 1);
    }
    await expect(save()).resolves.toEqual(draft);
    expect(keys[0]).toMatch(/^create-/);
    expect(new Set(keys).size).toBe(1);
    await save();
    expect(keys[5]).not.toBe(keys[0]);
  });

  it('明确拒绝仍展示服务端错误，切换账号、修改内容、清理会话和不同稿件各自隔离', async () => {
    const keys = service(reply({ error: { code: 'VALIDATION_ERROR' } }, 400));
    const save = (csrf = 'a', id = '1', version = 1) => updateDraft(csrf, id, { expectedVersion: version });
    await expect(save()).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    for (const attempt of [() => save(), () => save('b'), () => save('a', '2'), () => save('a', '1', 2)]) {
      await expect(attempt()).rejects.toMatchObject(missing);
    }
    expect(new Set(keys).size).toBe(5);
    await expect(save()).rejects.toMatchObject(missing);
    expect(keys[5]).toBe(keys[1]);
    clearPendingWrites();
    await expect(save()).rejects.toMatchObject(missing);
    expect(keys[6]).not.toBe(keys[1]);
  });

  it('修订、动作和上传内容参与核对，重新创建请求信号不改变编号', async () => {
    const keys = service();
    const attempts = [
      () => submitDraft('actor', '1', 3),
      () => reviewTransition('actor', '1', 'withdraw', 3, new AbortController().signal),
      () => uploadEvidence('actor', '1', { expectedVersion: 3, imageBase64: 'YQ==', caption: '合成', category: 'other' }),
      () => deleteEvidence('actor', '1', 'picture', 3),
    ];
    for (const attempt of [...attempts, ...attempts]) await expect(attempt()).rejects.toMatchObject(missing);
    expect(new Set(keys).size).toBe(attempts.length);
    expect(keys.slice(0, attempts.length)).toEqual(keys.slice(attempts.length));
  });

  it('迟到的旧会话回执不能清掉新会话的待核对编号', async () => {
    let finish!: (value: Response) => void;
    let sent!: () => void;
    const old = new Promise<Response>(resolve => { finish = resolve; });
    const started = new Promise<void>(resolve => { sent = resolve; });
    const keys: string[] = [];
    vi.stubGlobal('fetch', async (_: string, options: RequestInit) => {
      keys.push(new Headers(options.headers).get('Idempotency-Key')!);
      if (keys.length > 1) throw new Error('offline');
      sent();
      return old;
    });
    const save = () => createSubmission('actor', payload);
    const first = save();
    await started;
    clearPendingWrites();
    await expect(save()).rejects.toMatchObject(missing);
    finish(reply(draft));
    await first;
    await expect(save()).rejects.toMatchObject(missing);
    expect(keys[0]).not.toBe(keys[1]);
    expect(keys[2]).toBe(keys[1]);
  });
});

describe('本机版本申请与报告线索回执', () => {
  const signal = new AbortController().signal;
  const scope = { carId: 'example', baseCommit: 'a'.repeat(40), mappingRevision: 0 };
  const proposal: Proposal = {
    kind: 'initial', versionId: null, seriesId: scope.carId, seriesName: '示例', sourceUrl: 'https://example.test/a',
    generation: 'unknown', modelYear: 2026, power: 'unknown', trim: null, note: '合成资料',
  };
  const row: VersionRequest = {
    id: 'vr_1', revision: 1, carId: scope.carId, state: 'draft', mine: true, reviewing: false,
    reason: '', proposal, updatedAt: now,
  };
  const lead = {
    ...scope, versionId: scope.carId, kind: 'new', agency: 'IIHS', note: '合成线索',
    reportUrl: 'https://www.iihs.org/ratings/vehicle/example/sample/2025',
  } as const;
  const car = { ...payload.carPayload, id: scope.carId, brand: '示例', model: '测试车' };
  const target = { versionId: car.id, generation: 'unknown', modelYear: 'unknown', market: 'unknown',
    trim: null, power: 'BEV' } as const;
  const catalog = {
    baseCommit: scope.baseCommit, baseCatalogJsonSha256: 'b'.repeat(64), version: '1', updatedAt: now,
    cars: [car], versionSourceHosts: [], versionsByCar: { [car.id]: [target] }, mappingRevisions: {},
    versionMappings: {}, publishedMappings: {},
  };

  it('目录允许无映射的原车型和已映射车型，拒绝缺车、缺目标或不配套的版本资料', async () => {
    const mapped = { ...target, versionId: 'v1', market: 'CN', origin: 'local', modelYear: 2026 };
    const mapping = { ...mapped, carId: car.id, seriesId: car.id, seriesName: car.model, sourceIds: [proposal.sourceUrl] };
    const current = { ...catalog, versionSourceHosts: ['example.test'],
      versionsByCar: { [car.id]: [mapped] }, mappingRevisions: { [car.id]: 1 },
      versionMappings: { [car.id]: [mapping] } };
    const wrong = [{}, { cars: [null] }, { ...catalog, versionsByCar: {} }, { ...catalog, versionMappings: null },
      { ...current, mappingRevisions: { [car.id]: true } }, { ...current, versionMappings: {} },
      { ...current, versionSourceHosts: ['elsewhere.test'] },
      ...[['http://example.test/a'], [' '], 'https://example.test/a', ['https://example.test:443/a']]
        .map(sourceIds => ({ ...current, versionMappings: { [car.id]: [{ ...mapping, sourceIds }] } })),
      { ...current, versionsByCar: { [car.id]: [{ ...mapped, origin: 'correction' }] },
        publishedMappings: { v1: { ...mapping, sourceIds: ['https://elsewhere.test/a'] } } },
      { ...current, versionsByCar: { [car.id]: [{ ...mapped, origin: 'correction' }] } }];
    service(...wrong.map(value => reply(value)), reply({ cars: [car] }), reply(catalog), reply(current));
    for (const _ of wrong) await expect(fetchBaseCatalog()).rejects.toMatchObject(invalid);
    await expect(fetchBaseCatalog()).resolves.toEqual({ cars: [car] });
    await expect(fetchBaseCatalog()).resolves.toEqual(catalog);
    await expect(fetchBaseCatalog()).resolves.toEqual(current);
  });

  async function renderPanel(element: ReactElement) {
    const dom = installFakeDom();
    const { createRoot } = await import('react-dom/client');
    const root = createRoot(dom.container as unknown as HTMLElement);
    const create = dom.document.createElement.bind(dom.document);
    dom.document.createElement = tag => Object.assign(create(tag), { showModal() {}, close() {}, scrollTo() {} });
    Object.assign(window, {
      addEventListener: dom.document.addEventListener.bind(dom.document),
      removeEventListener: dom.document.removeEventListener.bind(dom.document),
      confirm: vi.fn(() => false),
      history: { state: null as unknown, pushState(value: unknown) { this.state = value; }, back() { this.state = null; } },
    });
    const button = (label: string) => dom.container.querySelectorAll('button').find(el => el.textContent.includes(label));
    const click = (label: string) => act(async () => clickElement(button(label)!));
    const close = async () => {
      await act(async () => root.unmount());
      dom.cleanup();
    };
    try {
      await act(async () => root.render(element));
      return { ...dom, button, click, close };
    } catch (error) {
      await close();
      throw error;
    }
  }

  it('草稿保护提示仅接收有效的剩余秒数，不显示设备标识或错误原文', () => {
    const busy = (retryAfterSeconds: unknown) => formatApiErrorZh(new WorkbenchApiError(409, 'DEVICE_BUSY',
      'private', { reasonCode: 'private', device: 'private', retryAfterSeconds }));
    const legacy = formatApiErrorZh(new WorkbenchApiError(409, 'DEVICE_BUSY', 'private'));
    expect(legacy.message).toContain('两分钟');
    expect(busy(120).message).toContain('120 秒');
    expect(busy(0).message).toContain('现在可手动重试');
    expect(busy(20)).toEqual({ message: expect.stringContaining('20 秒'), technicalCode: 'DEVICE_BUSY' });
    for (const value of [undefined, null, false, '12', -1, 1.5, NaN, Infinity, 121, {}]) {
      expect(busy(value)).toEqual(legacy);
    }
  });

  it.each(['网络中断', '回执残缺', '审计冻结', '草稿保护'])('版本自动保存遇到%s后，继续输入不重发，手动重试确认后恢复自动保存', async failure => {
    const saved = { ...row, revision: 2, proposal: { ...proposal, seriesName: '新名称' } };
    const next = { ...row, revision: 3, proposal: { ...proposal, seriesName: '再次修改' } };
    const keys = service(reply({ items: [row], baseCommit: scope.baseCommit }),
      failure === '网络中断' ? new Error('offline') : failure === '回执残缺' ? reply({}) :
        failure === '草稿保护' ? reply({ error: { code: 'DEVICE_BUSY', details: { retryAfterSeconds: 32 } } }, 409) :
          reply({ error: { code: 'AUDIT_ANCHOR_FROZEN' } }, 409), reply(saved), reply(next));
    const panel = await renderPanel(createElement(VersionPanel, {
      catalog: { ...catalog, versionSourceHosts: ['example.test'] }, csrf: 'actor', admin: false,
      busy: false, update: vi.fn(), onLoad: vi.fn(),
    }));
    try {
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
      Object.assign(window, { setTimeout });
      await panel.click('补充首个版本');
      const series = () => panel.container.querySelectorAll('input').find(x => x.getAttribute('placeholder') === '不含品牌、年款和配置')!;
      const edit = (value: string) => act(async () => setInputValue(series(), value));
      const waitForWrite = (count: number) => vi.waitFor(() => expect(keys.filter(Boolean)).toHaveLength(count), { interval: 5 });
      await edit('新名称');
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1800);
        await waitForWrite(1);
      });
      expect(panel.container.textContent).toContain('自动保存已暂停');
      if (failure === '草稿保护') {
        expect(panel.container.textContent).toContain('32 秒');
        await act(async () => { await vi.advanceTimersByTimeAsync(33000); });
        expect(keys.filter(Boolean)).toHaveLength(1);
      }
      for (const value of ['其他输入', '新名称 ']) {
        await edit(value);
        await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
        expect(series().value).toBe(value);
        expect(panel.container.textContent).toContain('自动保存已暂停');
        expect(keys.filter(Boolean)).toHaveLength(1);
      }
      await panel.click('预览修改');
      await act(async () => {
        clickElement(panel.button('保存修改')!);
        await waitForWrite(2);
      });
      if (failure === '草稿保护') expect(keys[2]).not.toBe(keys[1]);
      else expect(keys[2]).toBe(keys[1]);
      expect(panel.container.textContent).toContain('已保存 · 第 2 次修订');
      await panel.click('返回修改');
      await edit('再次修改');
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1800);
        await waitForWrite(3);
      });
      expect(keys[3]).not.toBe(keys[2]);
      expect(panel.container.textContent).toContain('已保存 · 第 3 次修订');
    } finally { vi.useRealTimers(); await panel.close(); }
  });

  it('重新打开申请后，相同内容的自动保存不能重发未确认请求，手动重试仍沿用原编号', async () => {
    const saved = { ...row, revision: 2 };
    const keys = service(new Error('offline'), reply(saved));
    const body = { ...scope, action: 'save' as const, id: row.id, expectedRevision: 1, device: 'tab', proposal };
    await expect(changeVersion('actor', body, 'original', signal, 'automatic')).rejects.toMatchObject(missing);
    await expect(changeVersion('actor', body, 'later', signal, 'automatic')).rejects.toMatchObject(missing);
    expect(keys).toEqual(['original']);
    await expect(changeVersion('actor', body, 'manual', signal)).resolves.toEqual(saved);
    expect(keys).toEqual(['original', 'original']);
  });

  it('申请刷新失败时隐藏旧条目，保留只读刷新入口', async () => {
    service(reply({ items: [row], baseCommit: scope.baseCommit }), reply({}), reply(catalog));
    const panel = await renderPanel(createElement(VersionPanel, {
      catalog, csrf: 'actor', admin: true, busy: false, update: vi.fn(), onLoad: vi.fn(),
    }));
    try {
      expect(panel.button('补充首个版本')).toBeDefined();
      await panel.click('刷新版本列表');
      expect(panel.button('补充首个版本')).toBeUndefined();
      expect(panel.button('刷新版本列表')?.disabled).toBe(false);
    } finally { await panel.close(); }
  });

  it('线索后退与刷新保护输入，接收后回查落后时隐藏旧操作，只读刷新恢复', async () => {
    const item = { ...lead, id: 'lead_1', mine: 0, createdAt: now, receivedAt: null };
    const keys = service(reply({ pending: [{ carId: car.id, count: 1 }] }), reply({ items: [item] }),
      reply({ id: item.id, status: 'received' }), reply({ items: [item] }),
      reply({ items: [{ ...item, receivedAt: now }] }), reply({}));
    const panel = await renderPanel(createElement(ReportPanel, { catalog, csrf: 'actor', admin: true }));
    const back = () => act(async () => {
      window.history.back();
      panel.document.dispatchEvent(new FakeEvent('popstate'));
    });
    const unload = () => panel.document.dispatchEvent(new FakeEvent('beforeunload', { cancelable: true }));
    try {
      await panel.click('1 条');
      await act(async () => setInputValue(panel.container.querySelector('textarea')!, '未提交的输入'));
      expect(unload()).toBe(false);
      await back();
      expect(window.confirm).toHaveBeenCalledOnce();
      expect(window.history.state).toEqual({ workbenchDialog: true });
      expect(panel.container.querySelector('textarea')?.value).toBe('未提交的输入');
      await act(async () => {
        clickElement(panel.button('确认接收')!);
        await vi.waitFor(() => expect(keys.length).toBeGreaterThanOrEqual(3), { interval: 5 });
      });
      expect(panel.button('确认接收')).toBeUndefined();
      await panel.click('线索加载失败');
      expect(panel.container.textContent).toContain('已接收，待核实');
      expect(panel.container.querySelector('textarea')?.value).toBe('未提交的输入');
      vi.mocked(window.confirm).mockReturnValue(true);
      await back();
      expect(unload()).toBe(true);
      expect(panel.button('1 条')).toBeUndefined();
      expect(panel.container.textContent).toContain('待接收线索加载失败');
      expect(keys.filter(Boolean)).toHaveLength(1);
    } finally { await panel.close(); }
  });

  it('初次保存时拒绝不完整、错车、错误状态和与送出内容不符的申请', async () => {
    const wrong = [{}, { ...row, carId: 'other' }, { ...row, revision: true }, { ...row, mine: false },
      { ...row, state: 'submitted' }, { ...row, proposal: { ...proposal, modelYear: 2025 } }, { ...row, proposal: {} }];
    const keys = service(new Error('offline'), ...wrong.map(replyBody => reply(replyBody)),
      reply({ ...row, proposal: reordered(proposal) }));
    const save = (key: string) => changeVersion('actor', {
      ...scope, action: 'create', device: 'tab', proposal, expectedRevision: 0,
    }, key, signal);
    await expect(save('original')).rejects.toMatchObject(missing);
    for (const _ of wrong) await expect(save('other')).rejects.toMatchObject(missing);
    await expect(save('other')).resolves.toEqual(row);
    expect(new Set(keys)).toEqual(new Set(['original']));
  });

  it('版本写入核对当前申请、下一修订、操作者与服务端状态', async () => {
    const actions = [
      ['save', 'draft'], ['submit', 'submitted'], ['withdraw', 'draft'], ['cancel', 'cancelled'],
      ['start', 'reviewing'], ['release', 'submitted'], ['approve', 'approved'], ['return', 'returned'], ['reject', 'rejected'],
    ] as const;
    for (const [action, state] of actions) {
      const mine = ['save', 'submit', 'withdraw', 'cancel'].includes(action);
      const reviewing = !mine && action !== 'release';
      const reason = ['approve', 'return', 'reject'].includes(action) ? '合成意见' : '';
      const confirmed = { ...row, revision: 2, state, mine, reviewing, reason };
      const keys = service(reply({ ...confirmed, id: 'other' }), reply({ ...confirmed, revision: 1 }), reply(confirmed));
      const change = () => changeVersion('actor', {
        ...scope, action, id: row.id, expectedRevision: 1, ...(mine ? { device: 'tab' } : {}),
        ...(['save', 'submit'].includes(action) ? { proposal } : {}), ...(reason ? { reason } : {}),
      }, action, signal);
      await expect(change()).rejects.toMatchObject(missing);
      await expect(change()).rejects.toMatchObject(missing);
      await expect(change()).resolves.toEqual(confirmed);
      expect(new Set(keys).size).toBe(1);
    }
  });

  it('申请列表拒绝残缺和落后修订，审核人可以不再看到已退回的申请', async () => {
    const list = (items: unknown[]) => reply({ baseCommit: scope.baseCommit, items });
    const updated = { ...row, revision: 2 };
    service(reply({}), list([{ ...row, proposal: {} }]), list([]), list([row]), list([{ ...updated, state: 'submitted' }]),
      list([{ ...reordered(updated), proposal: reordered(proposal) }]), list([updated]), list([]),
      reply({ carId: scope.carId, proposal, excludedChanges: [] }));
    for (let i = 0; i < 5; i++) await expect(versionRequests(signal, updated)).rejects.toMatchObject(invalid);
    await expect(versionRequests(signal, updated)).resolves.toMatchObject({ items: [updated] });
    await expect(versionRequests(signal, row)).resolves.toMatchObject({ items: [updated] });
    await expect(versionRequests(signal, { ...updated, mine: false, state: 'returned' })).resolves.toMatchObject({ items: [] });
    await expect(previewMapping('actor', scope.baseCommit, '{}', signal)).rejects.toMatchObject(invalid);
  });

  it('同页再次提交相同线索复用待确认编号，提交和接收各自核对状态', async () => {
    const pending = { id: 'lead_1', status: 'pending' };
    const received = { ...pending, status: 'received' };
    const keys = service(reply({}), reply(received), reply(pending, 201), reply(pending, 201),
      reply({ ...received, id: 'lead_2' }), reply(pending), reply(received));
    const send = (key: string) => sendReportLead('actor', lead, key, signal);
    await expect(send('first')).rejects.toMatchObject(missing);
    await expect(send('second')).rejects.toMatchObject(missing);
    await expect(send('third')).resolves.toEqual(pending);
    await expect(send('fourth')).resolves.toEqual(pending);
    expect(keys.slice(0, 4)).toEqual(['first', 'first', 'first', 'fourth']);
    const receive = () => receiveReportLead('reviewer', pending.id, signal);
    await expect(receive()).rejects.toMatchObject(missing);
    await expect(receive()).rejects.toMatchObject(missing);
    await expect(receive()).resolves.toEqual(received);
    expect(new Set(keys.slice(4)).size).toBe(1);
  });

  it('线索列表校验归属和接收进度，保留原版本已变化的历史记录', async () => {
    const previous = { id: 'lead_1', status: 'received' } as const;
    const record = { ...lead, id: previous.id, versionId: 'old', createdAt: now, receivedAt: now, mine: 0 };
    const list = (items: unknown[]) => reply({ items });
    service(reply({ pending: [{ carId: scope.carId, count: true }] }), reply({ pending: [] }),
      reply({}), list([null]), list([{ ...record, carId: 'other' }]), list([]), list([{ ...record, receivedAt: null }]),
      list([record]));
    await expect(pendingReports(signal)).rejects.toMatchObject(invalid);
    await expect(pendingReports(signal)).resolves.toEqual({ pending: [] });
    const read = () => listReportLeads(scope.carId, signal, previous);
    for (let i = 0; i < 5; i++) await expect(read()).rejects.toMatchObject(invalid);
    await expect(read()).resolves.toMatchObject({ items: [record] });
  });
});

it('开关结果不明时提示只读核对，不自动重试或信任残缺的健康状态', async () => {
  const switched = { enabled: false, updatedAt: now };
  const health = { enabled: false, baseCommit: 'a'.repeat(40), catalogVersion: '1', carCount: 2, verifiedCount: 1 };
  const keys = service(new Error('offline'), reply({}), reply({ ...switched, enabled: true }),
    reply({ error: { code: 'INTERNAL_ERROR' } }, 500), reply({ error: { code: 'FORBIDDEN' } }, 403), reply(switched),
    reply({}), reply({ ...health, enabled: 1 }), reply({ ...health, baseCommit: null }),
    reply({ ...health, verifiedCount: 3 }), reply(health), reply({}));
  const toggle = () => toggleKillSwitch('actor', false, '演练');
  for (let i = 0; i < 4; i++) await expect(toggle()).rejects.toMatchObject({ code: 'SWITCH_UNCONFIRMED' });
  await expect(toggle()).rejects.toMatchObject({ code: 'FORBIDDEN' });
  await expect(toggle()).resolves.toEqual(switched);
  expect(keys).toEqual(Array(6).fill(null));
  for (let i = 0; i < 4; i++) await expect(fetchHealth()).rejects.toMatchObject(invalid);
  await expect(fetchHealth()).resolves.toEqual(health);
  await expect(fetchSession()).rejects.toMatchObject(invalid);
});
