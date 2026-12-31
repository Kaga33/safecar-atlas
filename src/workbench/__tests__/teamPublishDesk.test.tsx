import { createHash } from 'node:crypto';
import { act } from 'react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { TeamDesk } from '../components/TeamDesk';
import { catalog, teamBase, type Entry, type Identity } from '../teamContract';
import { Problem, type RequestTeam } from '../teamSession';
import { transferContents } from '../teamTransfer';
import { clickElement, FakeEvent, installFakeDom } from './domTestHarness';

vi.hoisted(() => { vi.stubGlobal('__TEAM_BASE__', 'a'.repeat(64)); });
const car = structuredClone(catalog.find(c => c.id === 'honda-inspire-2023')!);
car.id = 'simulated-team-desk';
car.verificationStatus = 'unverified';
car.keywords = ['本田', 'INSPIRE', '本田INSPIRE', 'DHW7151CUCSF', '东风本田汽车有限公司', 'C-IASI', '中保研'];
const alias = '东风本田英仕派';
const main = 'b'.repeat(40), head = 'c'.repeat(40), pr = 134;
const review = { state: 'review', main };
const checking = { state: 'checking', main, head, pr };
const ready = { ...checking, state: 'ready' };
const deploying = { state: 'deploying', main: 'd'.repeat(40), head, pr };
const live = { state: 'live', main: deploying.main };
const title = '英仕派检索词核对';
beforeAll(() => {
  catalog.push(car);
  return () => { catalog.splice(catalog.indexOf(car), 1); };
});
beforeEach(() => {
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
});
let cleanupDesk: (() => Promise<void>) | undefined;
async function unmount() {
  await cleanupDesk?.();
  cleanupDesk = undefined;
}
afterEach(async () => {
  await unmount();
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function delayed<T>() {
  let send!: (value: T) => void;
  const promise = new Promise<T>(resolve => { send = resolve; });
  return { promise, send };
}

// Use the actual list, editor, candidate checks, digest and request builder.
// Only the server replies are simulated. No live requests or file downloads.
async function openDesk(replies: unknown[], configure?: (item: Entry, me: Identity) => void) {
  const { container, cleanup, document } = installFakeDom();
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(container as unknown as HTMLElement);
  cleanupDesk = async () => {
    await act(async () => root.unmount());
    cleanup();
  };
  window.scrollTo = vi.fn();
  const dirty = { current: false };
  const me: Identity = {
    user: { id: 'owner', role: 'admin', name: '站长', active: 1, generation: 1 },
    csrf: 'local', expires: 123, base: teamBase,
  };
  const item: Entry = {
    id: 'f3c2ce1c-d63f-4385-94d6-e7bc060787a1', rev: 4, kind: 'edit_car', base: teamBase,
    title, author: 'owner', authorActive: 1, name: '站长', updated: 4, status: 'accepted',
    reason: '内部审核', independentlyAccepted: true, target: car.id,
    payload: { title, note: '内部依据', fields: { keywords: [...car.keywords, alias] } },
  };
  configure?.(item, me);
  const requests: { publication: { action: string } }[] = [];
  const api: RequestTeam = async <T,>(path: string, body?: unknown) => {
    if (path.startsWith('drafts?confirm=inbox') && !body) return {items:[],more:false,waiting:0,returned:0,deferred:0} as T;
    if (path === 'drafts?gallery=access') return { allowed: false } as T;
    if (path.startsWith('drafts?offset=')) {
      const { payload, reason, authorActive, independentlyAccepted, ...card } = item;
      return { items: [card], more: false } as T;
    }
    if (path.startsWith('drafts?id=' + item.id)) {
      const history = ['accept', 'start', 'submit', 'save'].map((action, i) => ({
        rev: 4 - i, action, name: i < 2 ? '审核编辑' : '站长', reason: i ? '' : item.reason, updated: 4 - i,
      }));
      return structuredClone({ item, history }) as T;
    }
    requests.push(body as (typeof requests)[number]);
    if (path !== 'drafts' || !replies.length) throw new Error('意外请求');
    const next = replies.shift();
    if (next instanceof Error) throw next;
    return await next as T;
  };
  const buttons = () => container.querySelectorAll('button');
  const button = (text: string) => buttons().find(el => el.textContent.trim() === text)!;
  const click = (text: string, twice = false) => act(async () => {
    const target = button(text);
    clickElement(target);
    if (twice) clickElement(target);
  });
  const checkbox = () => container.querySelector('input[type="checkbox"]');
  const confirm = () => act(async () => {
    const el = checkbox()!;
    el.checked = true;
    clickElement(el);
    clickElement(el);
  });
  const wait = (count: number) => act(async () => {
    await vi.waitFor(() => expect(requests).toHaveLength(count), { interval: 2 });
  });
  const tick = (ms = 15000) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
  const visibility = (hidden: boolean) => act(async () => {
    Object.assign(document, { hidden });
    document.dispatchEvent(new FakeEvent('visibilitychange'));
  });
  const open = () => act(async () => clickElement(buttons().find(el => el.textContent.includes(title))!));
  await act(async () => root.render(<TeamDesk api={api} dirty={dirty} me={me}/>));
  await open();
  return { container, dirty, item, requests, button, click, open, checkbox, confirm, wait, tick, visibility };
}

describe('站长在独立采纳的原稿内发布', () => {
  it.each([['timeout', '响应超时'], ['entry', '首页脚本'], ['different', '后续变更']])(
    '主线已收录但无法核对 %s 时只允许手动重读，成功后才展示官网链接', async (issue, note) => {
      const { wait, tick, click, requests, button, container } = await openDesk([
        { ...deploying, state: 'unconfirmed', issue }, live,
      ]);
      await wait(1);
      expect(container.textContent).toContain('暂时无法核对官网');
      expect(container.textContent).toContain(note);
      expect(container.textContent).not.toMatch(/等待官网更新|已在官网核对|查看官网车型资料/);
      expect(button('发布到官网')).toBeUndefined();
      await tick(60000);
      expect(requests).toHaveLength(1);
      await click('刷新发布进度');
      await wait(2);
      expect(requests.map(r => r.publication.action)).toEqual(['status', 'status']);
      expect(container.textContent).toContain('已在官网核对');
    });

  it('不向界面回显非预期的核对原因', async () => {
    const { wait, container } = await openDesk([{ ...deploying, state: 'unconfirmed', issue: '内部请求详情' }]);
    await wait(1);
    expect(container.textContent).not.toMatch(/内部请求详情|已在官网核对/);
    expect(container.textContent).toContain('核对发布进度');
  });

  it('英仕派检索词从只读核对到官网回读，每次外部写入均须本人操作且防连点', async () => {
    const prepare = delayed<unknown>(), publish = delayed<unknown>();
    const desk = await openDesk([review, prepare.promise, ready, publish.promise, live]);
    const { container, dirty, item, requests, button, click, wait, tick } = desk;
    const { id, rev, base } = item;
    const fingerprint = createHash('sha256').update(transferContents(item)).digest('hex');
    const common = { id, rev, base, fingerprint };
    const status = { publication: { ...common, action: 'status' } };
    await wait(1);
    expect(requests).toEqual([status]);
    expect(container.textContent).toContain(alias);
    expect(container.textContent).toContain('公开仓库创建独立数据 PR');
    expect(container.textContent).not.toMatch(/导出|核对变更单|发布到官网/);
    expect(button('确认采纳')).toBeUndefined();
    expect(dirty.current).toBe(false);
    await desk.confirm();
    await wait(2);
    expect(requests[1]).toEqual({ publication: { ...common, action: 'prepare', confirmed: true, main } });
    expect(dirty.current).toBe(true);
    expect(button('← 协作列表').disabled).toBe(true);
    expect(button('刷新进度').disabled).toBe(true);
    await act(async () => prepare.send(checking));
    expect(dirty.current).toBe(false);
    expect(button('发布到官网')).toBeUndefined();
    expect(container.querySelectorAll('a').map(a => a.getAttribute('href')))
      .toContain('https://github.com/Kaga33/safecar-atlas/pull/134');
    await desk.visibility(true);
    await tick(60000);
    expect(requests).toHaveLength(2);
    await desk.visibility(false);
    await wait(3);
    expect(requests[2]).toEqual(status);
    await tick(300000);
    expect(requests).toHaveLength(3);
    expect(button('发布到官网').disabled).toBe(false);
    await click('发布到官网', true);
    await wait(4);
    expect(requests[3]).toEqual({ publication: { ...common, action: 'publish', confirmed: true, main, pr, head } });
    expect(dirty.current).toBe(true);
    expect(button('发布到官网').disabled).toBe(true);
    expect(button('刷新发布进度').disabled).toBe(true);
    await act(async () => publish.send(deploying));
    expect(dirty.current).toBe(false);
    expect(container.textContent).toContain('等待官网更新');
    expect(container.textContent).not.toContain('已在官网核对');
    expect(button('发布到官网')).toBeUndefined();
    await tick();
    await wait(5);
    expect(requests[4]).toEqual(status);
    expect(container.textContent).toContain('已在官网核对');
    expect(container.textContent).toContain('另行逐项核对');
    expect(container.textContent).not.toContain('登记时有收录');
    expect(container.textContent).not.toContain(fingerprint);
    expect(container.querySelectorAll('a').map(a => a.getAttribute('href')))
      .toContain('https://www.safecar.dpdns.org/?car=' + car.id);
    await tick(300000);
    expect(requests).toHaveLength(5);
  });

  it.each([
    '原车型资料已变化，请逐项复核，不可直接套用旧稿。',
    '主线中的这款车已核验，后续更正须单独进行专项复核。',
    '原车型引用的图片有变化，请先逐图复核。',
  ])('仅展示已知的目录差异提示，不显示附加内容或允许发布 · %s', async message => {
    const desk = await openDesk([new Problem(message, 409), new Problem(message + '内部备注', 409)]);
    await desk.wait(1);
    expect(desk.container.textContent).toContain(message);
    expect(desk.button('发布到官网')).toBeUndefined();
    expect(desk.checkbox()).toBeNull();
    await desk.click('核对发布进度');
    await desk.wait(2);
    expect(desk.container.textContent).not.toContain('内部备注');
    expect(desk.container.textContent).not.toContain(message);
    expect(desk.container.textContent).toContain('请刷新稿件后重新核对');
    expect(desk.requests.map(r => r.publication.action)).toEqual(['status','status']);
  });

  it.each(['prepare', 'publish'])('%s 断网后不重提，核对仍失败也仅可再读', async action => {
    const initial = action === 'prepare' ? review : ready;
    const desk = await openDesk([initial, new Problem('内部错误', 0), new Problem('内部错误', 403), live]);
    const { wait, click, tick, button, container, requests } = desk;
    await wait(1);
    if (action === 'prepare') await desk.confirm();
    else await click('发布到官网');
    for (const count of [2, 3]) {
      await wait(count);
      expect(container.textContent).toContain('操作结果尚未确认');
      if (count === 3) expect(container.textContent).toContain('请重新登录站长账号');
      expect(container.textContent).not.toContain('内部错误');
      expect(desk.dirty.current).toBe(false);
      expect(button('发布到官网')).toBeUndefined();
      expect(desk.checkbox()).toBeNull();
      await tick(300000);
      expect(requests).toHaveLength(count);
      await click('核对发布进度', true);
    }
    await wait(4);
    expect(requests.map(r => r.publication.action)).toEqual(['status', action, 'status', 'status']);
    expect(container.textContent).toContain('已在官网核对');
  });

  it('刷新稿件后忽略旧的就绪通知，主线或分支变动须单独核对', async () => {
    const stale = delayed<unknown>();
    const { wait, click, button, container, requests, tick } = await openDesk([stale.promise, { state: 'blocked', main }]);
    await wait(1);
    await click('刷新进度');
    await wait(2);
    await act(async () => stale.send(ready));
    expect(container.textContent).toContain('旧分支或主线已有变化');
    expect(button('发布到官网')).toBeUndefined();
    await tick(300000);
    expect(requests).toHaveLength(2);
  });

  it.each([
    [review, { ...ready, main: '9'.repeat(40) }],
    [ready, { ...deploying, pr: 135 }],
    [ready, { ...deploying, head: '9'.repeat(40) }],
    [ready, live],
  ])('写入回执与已核对的内容不符或跳过官网回读时只可再读 %#', async (initial, wrong) => {
    const desk = await openDesk([initial, wrong, checking]);
    await desk.wait(1);
    if (initial === review) await desk.confirm();
    else await desk.click('发布到官网');
    await desk.wait(2);
    expect(desk.container.textContent).toContain('操作结果尚未确认');
    expect(desk.container.textContent).not.toMatch(/发布到官网|已在官网核对|查看公开变更/);
    await desk.click('核对发布进度');
    await desk.wait(3);
    expect(desk.container.textContent).toContain('正在检查公开变更');
  });

  it('计算摘要时退出编辑器不会迟发请求', async () => {
    const digest = delayed<ArrayBuffer>();
    vi.spyOn(crypto.subtle, 'digest').mockReturnValueOnce(digest.promise);
    const { click, requests, container } = await openDesk([]);
    expect(container.textContent).toContain('正在核对发布进度');
    await click('← 协作列表');
    await act(async () => digest.send(new ArrayBuffer(32)));
    expect(requests).toEqual([]);
  });

  it('准备公开 PR 时切换账号，卸载后不会向团队库补发写入', async () => {
    const { wait, confirm, requests, dirty } = await openDesk([review]);
    await wait(1);
    const digest = delayed<ArrayBuffer>();
    vi.spyOn(crypto.subtle, 'digest').mockReturnValueOnce(digest.promise);
    await confirm();
    expect(dirty.current).toBe(true);
    await unmount();
    digest.send(new ArrayBuffer(32));
    await vi.advanceTimersByTimeAsync(1);
    expect(requests.map(r => r.publication.action)).toEqual(['status']);
  });

  it.each(['proof', 'gallery'] as const)('附图用途为 %s 时保留相应复核入口', async usage => {
    const desk = await openDesk([review], item => {
      item.payload.images = [{ usage, caption: '内部图片', category: 'airbag', source: '内部出处', photo: item.id }];
    });
    if (usage === 'proof') {
      await desk.wait(1);
      expect(desk.container.textContent).toContain('附图都不随稿发布');
      expect(desk.button('导出脱敏变更单')).toBeUndefined();
    } else {
      expect(desk.container.textContent).toContain('核对授权和公开范围');
      expect(desk.button('导出脱敏变更单').disabled).toBe(true);
      expect(desk.requests).toEqual([]);
    }
    await desk.click('← 协作列表');
    await desk.click('已采纳');
    await desk.click('对照原档与建议　' + title);
    if (usage === 'proof') {
      expect(desk.container.textContent).toContain('仅在原稿提示「待核对公开范围」时');
      expect(desk.requests.map(r => r.publication.action)).toEqual(['status']);
    } else {
      expect(desk.container.textContent).toContain('本稿须单独复核');
      expect(desk.container.textContent).not.toMatch(/打开原稿核对发布进度|勾选即创建公开 PR/);
      expect(desk.requests).toEqual([]);
    }
  });

  it('原稿已回读官网后，列表只说明采纳和历史回执，重新打开仍只读', async () => {
    const { wait, click, open, container, requests } = await openDesk([live, live]);
    await wait(1);
    expect(container.textContent).toContain('已在官网核对');
    await click('← 协作列表');
    await click('已采纳');
    expect(container.textContent).toContain('匹配历史回执 0 份');
    const row = container.querySelectorAll('button').find(el => el.textContent.includes(title))!;
    expect(row.textContent).toContain('已采纳');
    expect(row.textContent).toContain('打开原稿查看发布或复核说明');
    expect(row.textContent).not.toMatch(/收录待核对|待发布|已在官网核对|登记时有收录/);
    await click('对照原档与建议　' + title);
    expect(container.textContent).toContain('已上线的稿件无需重复操作');
    expect(requests).toHaveLength(1);
    await open();
    await wait(2);
    expect(container.textContent).toContain('已在官网核对');
    expect(container.textContent).not.toMatch(/发布到官网|登记时有收录/);
    expect(requests.map(r => r.publication.action)).toEqual(['status', 'status']);
  });

  it('历史收录回执单独计数，不推定官网现状', async () => {
    const { click, container, requests } = await openDesk([], item => {
      item.base = 'e'.repeat(64);
      item.release = { outcome: 'listed', carId: item.target };
    });
    await click('← 协作列表');
    await click('已采纳');
    expect(container.textContent).toContain('匹配历史回执 1 份');
    expect(container.textContent).toContain('其中 1 份在登记时有收录');
    expect(container.textContent).toContain('登记时有收录 · 当前内容请核对官网');
    expect(container.textContent).not.toMatch(/已在官网核对|发布到官网/);
    expect(requests).toEqual([]);
  });

  it.each(['protected', 'year'] as const)('历史回执 %s 计入回执总数，不能算作收录', async outcome => {
    const { click, container, requests } = await openDesk([], item => {
      item.base = 'e'.repeat(64);
      item.release = { outcome, carId: item.target };
    });
    await click('← 协作列表');
    await click('已采纳');
    expect(container.textContent).toContain('匹配历史回执 1 份');
    expect(container.textContent).toContain('其中 0 份在登记时有收录');
    expect(container.textContent).toContain('登记时未收录');
    expect(requests).toEqual([]);
  });

  it('历史原稿未匹配当前目录回执时，不推断未上线或要求再发', async () => {
    const { click, container, requests } = await openDesk([], item => { item.base = 'e'.repeat(64); });
    expect(container.textContent).toContain('未匹配当前目录的回执');
    await click('← 协作列表');
    await click('已采纳');
    expect(container.textContent).toContain('匹配历史回执 0 份');
    expect(container.textContent).not.toMatch(/收录待核对|待发布|已在官网核对|登记时未收录/);
    expect(requests).toEqual([]);
  });

  it('站长列表只展示对照和公开范围提示，展开不创建 PR', async () => {
    const { wait, click, container, requests } = await openDesk([review]);
    await wait(1);
    await click('← 协作列表');
    await click('已采纳');
    expect(container.textContent).toContain('已核验车更正、含车型资料图的稿件和其他类型申请须单独复核');
    await click('对照原档与建议　' + title);
    expect(container.textContent).toContain('勾选即创建公开 PR 并发起检查');
    expect(container.textContent).not.toMatch(/核对变更单|导出|发布到官网/);
    expect(requests.map(r => r.publication.action)).toEqual(['status']);
  });

  it.each([
    { ...ready, pr: '1/../../other' }, { ...ready, pr: -1 }, { ...ready, pr: 1.1 },
    { ...ready, pr: Number.MAX_SAFE_INTEGER + 1 }, { ...ready, head: undefined },
    { ...ready, main: 'bad' }, { ...ready, state: 'constructor' }, new Problem('隐私', 409),
  ])('拒绝不完整或异常的发布回执 %#，手动刷新时不沿用就绪态', async invalid => {
    const { wait, click, button, container } = await openDesk([ready, invalid]);
    await wait(1);
    expect(button('发布到官网')).toBeDefined();
    await click('刷新发布进度');
    await wait(2);
    expect(button('发布到官网')).toBeUndefined();
    expect(button('核对发布进度')).toBeDefined();
    expect(container.textContent).not.toContain('隐私');
    expect(container.querySelectorAll('a').some(a => a.getAttribute('href')?.includes('other'))).toBe(false);
  });

  it.each([
    ['普通成员', (_: Entry, me: Identity) => { me.user.role = 'contributor'; }],
    ['其他管理员', (_: Entry, me: Identity) => { me.user.id = 'other'; }],
    ['缺失独立采纳', (item: Entry) => { delete item.independentlyAccepted; }],
    ['旧目录', (item: Entry) => { item.base = 'e'.repeat(64); }],
    ['已登记', (item: Entry) => {
      item.base = 'e'.repeat(64);
      item.release = { outcome: 'listed', carId: item.target };
    }],
    ['私人文字', (item: Entry) => { item.payload.fields = { 'price.note': '请联络 13800000000' }; }],
    ['未知硬件', (item: Entry) => {
      item.payload.fields = { 'hardware.bodyStructure.frontBumperMaterial': '未知' };
    }],
  ] as const)('%s 不提供发布、导出或自动检查', async (_, configure) => {
    const { container, requests, tick } = await openDesk([], configure);
    await tick();
    expect(container.textContent).toContain('内部依据');
    expect(container.textContent).not.toMatch(/导出脱敏|官网发布|发布到官网|核对发布进度/);
    expect(requests).toEqual([]);
  });
});
