import { generateKeyPairSync, verify } from 'node:crypto';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { catalog, teamBase, type Entry } from '../teamContract';
import { publicationRequest, type PublishAction } from '../teamPublish';
import { publishGitHub, repository, repositoryId } from '../teamPublishGitHub';
import { publishRecord, type Instruction } from '../teamPublishRepo';
import { checkPublishedSite } from '../teamPublishLive';

vi.hoisted(() => {
  vi.stubGlobal('__TEAM_BASE__', '1'.repeat(64));
  vi.stubGlobal('__TEAM_HOSTS__', ['www.miit.gov.cn']);
  vi.stubGlobal('__TEAM_SOURCE_REF__', 'a'.repeat(40));
});
vi.mock('../teamPublishLive', () => ({ checkPublishedSite: vi.fn() }));
const car = structuredClone(catalog.find(c => c.id === 'honda-inspire-2023')!);
car.id = 'test-repository-car';
car.keywords = ['本田', 'INSPIRE'];
car.verificationStatus = 'unverified';
car.imageUrl = '/images/cars/test-photo.webp?v=1';
car.evidenceImages = [];
const entry: Entry = {
  id: '10000000-0000-4000-8000-000000000001', base: teamBase, kind: 'edit_car', status: 'accepted',
  independentlyAccepted: true, author: 'owner', name: '内部人', authorActive: 1, updated: 500,
  rev: 4, target: car.id, title: '私有标题', reason: '内部意见',
  payload: { title: '私有标题', note: '内部依据', fields: { keywords: [...car.keywords, '东风本田英仕派'] } },
};
const source = JSON.stringify({ cars: [car] }, null, 2) + '\n';
const candidate = JSON.stringify({ cars: [{ ...car, ...entry.payload.fields }] }, null, 2) + '\n';
const initial = 'a'.repeat(40), main = 'b'.repeat(40), head = 'c'.repeat(40), merged = 'd'.repeat(40);
const repo = { id: repositoryId, full_name: repository };
const pr = 8;
const confirmed = { action: 'publish', pr, head, main } as const;
const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const secret = JSON.stringify({
  client: 'test', installation: 9, key: privateKey.export({ format: 'der', type: 'pkcs8' }).toString('base64'),
});
let fingerprint: string;
beforeAll(async () => {
  catalog.push(car);
  fingerprint = (await publicationRequest(entry, 'status')).publication.fingerprint;
  return () => { catalog.splice(catalog.indexOf(car), 1); };
});
afterEach(() => { vi.restoreAllMocks(); vi.mocked(checkPublishedSite).mockReset(); });

function fixture() {
  const branch = 'publish/vehicle-' + fingerprint;
  const state = {
    hasBranch: false, hasPr: false, landing: false, current: main,
    oldPhoto: false, history: initial, extra: false, badMode: false, inconsistent: false,
    wrongGrant: false, truncated: false, catalog: candidate, loseResponse: false, moved: false,
    approvals: [] as string[], run: {
      name: 'validate-test-build', app: { id: 15368 }, head_sha: head, status: 'completed', conclusion: 'success',
    }, pull: {
      number: pr, state: 'open', merged: false, auto_merge: null as unknown, draft: false, commits: 1, changed_files: 1,
      head: { repo: { ...repo }, ref: branch, sha: head }, base: { repo: { ...repo }, ref: 'main', sha: main },
      mergeable: true, mergeable_state: 'clean',
    },
  };
  const ref = (name: string, sha: string) => Response.json({ ref: 'refs/heads/' + name, object: { sha, type: 'commit' } });
  const writes: string[] = [];
  const writesData: unknown[] = [];
  const requests: { method: string; url: string; body: string }[] = [];
  const scopes: unknown[] = [];
  const recheck = vi.fn(async () => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (dest, init) => {
    const url = new URL(String(dest));
    const path = url.pathname + url.search;
    const headers = new Headers(init?.headers);
    const method = init?.method || '';
    const raw = String(init?.body ?? '');
    const body = raw ? JSON.parse(raw) : null;
    const auth = headers.get('Authorization') || '';
    expect(url.origin).toBe('https://api.github.com');
    expect(init?.redirect).toBe('manual');
    expect(headers.has('Cookie')).toBe(false);
    expect(headers.has('X-CSRF-Token')).toBe(false);
    if (path === '/app/installations/9/access_tokens') {
      const [header, claims, signature] = auth.replace(/^Bearer /, '').split('.');
      expect(verify('sha256', Buffer.from(header + '.' + claims), publicKey, Buffer.from(signature, 'base64url'))).toBe(true);
      expect(body.repository_ids).toEqual([repositoryId]);
      scopes.push(body.permissions);
      return Response.json({ token: 'test-token', repositories: state.wrongGrant ? [repo, repo] : [repo] }, { status: 201 });
    }
    requests.push({ method, url: path, body: raw });
    expect(auth).toBe('Bearer test-token');
    expect(path.startsWith('/repos/' + repository + '/')).toBe(true);
    const endpoint = path.slice(('/repos/' + repository).length);
    if (method !== 'GET') {
      writes.push(method + ' ' + endpoint);
      writesData.push(body);
      if (endpoint === '/git/trees') return Response.json({ sha: head });
      if (endpoint === '/git/commits') return Response.json({ sha: head });
      if (endpoint === '/git/refs') { state.hasBranch = true; return Response.json({}); }
      if (endpoint === '/pulls') { state.hasPr = true; return Response.json(state.pull); }
      if (endpoint === '/pulls/8/merge') {
        state.landing = true;
        if (state.loseResponse) throw Error('lost after receiving');
        return Response.json({ sha: merged, merged: true });
      }
    }
    if (endpoint === '/git/ref/heads/main') {
      const sha = state.current;
      if (state.moved) state.current = merged;
      return ref('main', sha);
    }
    if (endpoint === '/git/ref/heads/' + branch)
      return state.hasBranch ? ref(branch, head) : new Response('', { status: 404 });
    if (endpoint === '/contents/src/data/cars.json?ref=' + main)
      return new Response(state.landing ? candidate : source);
    if (endpoint === '/contents/src/data/cars.json?ref=' + head) return new Response(state.catalog);
    if (endpoint.startsWith('/compare/' + initial + '...' + main + '?'))
      return Response.json({ merge_base_commit: { sha: state.history } });
    if (endpoint.startsWith('/git/trees/')) {
      const sha = endpoint.split('/')[3].split('?')[0];
      const file = (path: string, sha: string, mode = '100644') => ({ path, sha, mode, type: 'blob' });
      const photo = sha === initial && state.oldPhoto ? initial : main;
      const tree = [file('src/data/cars.json', sha), file('public/images/cars/test-photo.webp', photo),
        file('README.md', state.extra && sha === head ? head : main, state.badMode && sha === head ? '100755' : '100644')];
      return Response.json({ tree, truncated: state.truncated });
    }
    if (endpoint.startsWith('/git/commits/')) return Response.json({
      sha: endpoint.split('/')[3], parents: [{ sha: state.inconsistent ? initial : main }], tree: { sha: main },
    });
    if (endpoint.startsWith('/pulls?')) {
      expect(url.searchParams.get('head')).toBe('Kaga33:' + branch);
      return Response.json(state.hasPr ? [state.pull] : []);
    }
    if (endpoint === '/pulls/8') return Response.json(state.pull);
    if (endpoint.startsWith('/pulls/8/reviews')) return Response.json(state.approvals.map(state => ({ user: { id: 4 }, state })));
    if (endpoint.startsWith('/commits/' + head + '/check-runs?'))
      return Response.json({ total_count: 1, check_runs: [state.run] });
    return new Response('private failure', { status: 500 });
  });
  const send = async (command: Instruction = { action: 'status' }, grant: PublishAction = command.action) =>
    publishRecord(await publishGitHub(secret, grant), entry, fingerprint, command, recheck);
  return { state, send, branch, writes, writesData, requests, scopes, recheck };
}

describe('站长通过受保护的数据 PR 发布', () => {
  it.each([302, 206, 413])('仓库响应 %i 时不跟随跳转、不接收分段或超大正文', async status => {
    const { requests } = fixture();
    const git = await publishGitHub(secret, 'status');
    vi.mocked(fetch).mockResolvedValueOnce(new Response('private failure', {
      status: status === 413 ? 200 : status,
      headers: status === 302 ? { Location: 'https://other.invalid/' } :
        status === 206 ? { 'Content-Range': 'bytes 0-1/12' } : { 'Content-Length': '3000000' },
    }));
    await expect(git.catalog(main)).rejects.toThrow(/暂时无法核对/);
    expect(requests).toHaveLength(0);
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it('只核对不写仓库，先明确公开范围，绿灯后单次点击才合并；必须随后回读官网', async () => {
    const { state, send, scopes, writes, writesData, requests, branch } = fixture();
    await expect(send()).resolves.toEqual({ state: 'review', main });
    expect(writes).toEqual([]);
    await expect(send({ action: 'prepare', main })).resolves.toEqual({ state: 'checking', main, head, pr });
    expect(writes).toEqual(['POST /git/trees', 'POST /git/commits', 'POST /git/refs', 'POST /pulls']);
    expect(writesData[0]).toEqual({ base_tree: main,
      tree: [{ type: 'blob', mode: '100644', path: 'src/data/cars.json', content: candidate }] });
    expect(writesData[1]).toMatchObject({ parents: [main] });
    expect(writesData[2]).toEqual({ ref: 'refs/heads/' + branch, sha: head });
    expect(writesData[3]).toMatchObject({ base: 'main', head: branch });
    state.run.status = 'in_progress';
    await expect(send()).resolves.toMatchObject({ state: 'checking' });
    state.run.status = 'completed';
    await expect(send()).resolves.toEqual({ state: 'ready', main, head, pr });
    await expect(send({ action: 'prepare', main })).resolves.toMatchObject({ state: 'ready' });
    expect(writes).toHaveLength(4);
    await expect(send(confirmed)).resolves.toEqual({ state: 'deploying', main: merged, pr, head });
    expect(writes.at(-1)).toBe('PUT /pulls/8/merge');
    expect(writesData.at(-1)).toEqual({ merge_method: 'merge', sha: head });
    expect(scopes[0]).toEqual({ contents: 'read', pull_requests: 'read', checks: 'read' });
    expect(scopes[1]).toEqual({ contents: 'write', pull_requests: 'write', checks: 'read' });
    expect(scopes.at(-1)).toEqual({ contents: 'write', pull_requests: 'read', checks: 'read' });
    expect(JSON.stringify(requests)).not.toMatch(/内部|私有|10000000-0000-|test-token|auto_merge/);
    expect(checkPublishedSite).not.toHaveBeenCalled();
    vi.mocked(checkPublishedSite).mockResolvedValueOnce({ state: 'unconfirmed', issue: 'response' })
      .mockResolvedValueOnce({ state: 'deploying' }).mockResolvedValueOnce({ state: 'live' });
    await expect(send()).resolves.toMatchObject({ state: 'unconfirmed', issue: 'response' });
    await expect(send()).resolves.toMatchObject({ state: 'deploying' });
    await expect(send()).resolves.toMatchObject({ state: 'live' });
    await expect(send(confirmed)).rejects.toThrow(/已有/);
    expect(writes).toHaveLength(5);
  });
  it('分支已建但回复丢失时仅经再次确认续建 PR，合并回复丢失只读恢复', async () => {
    const { state, send, writes } = fixture();
    state.hasBranch = true;
    await send({ action: 'prepare', main });
    state.loseResponse = true;
    await expect(send(confirmed)).rejects.toThrow(/刷新/);
    vi.mocked(checkPublishedSite).mockResolvedValueOnce({ state: 'deploying' });
    await expect(send()).resolves.toMatchObject({ state: 'deploying' });
    expect(writes).toEqual(['POST /pulls', 'PUT /pulls/8/merge']);
  });
  it('应用授权不唯一时，或状态请求误用写入路径时，一律阻止', async () => {
    const { state, send, writes, requests } = fixture();
    state.wrongGrant = true;
    await expect(send()).rejects.toThrow(/单仓/);
    expect(requests).toHaveLength(0);
    state.wrongGrant = false;
    await expect(send({ action: 'prepare', main }, 'status')).rejects.toThrow(/公开范围/);
    state.hasPr = true;
    await expect(send(confirmed, 'status')).rejects.toThrow(/手动/);
    expect(writes).toHaveLength(0);
  });
  it.each(['main', 'history', 'oldPhoto', 'truncated', 'moved', 'lostSession'] as const)(
    '准备期间出现 %s 时不能写入任何 Git 对象', async key => {
      const { state, send, writes, recheck } = fixture();
      if (key === 'lostSession') recheck.mockRejectedValueOnce(new Error('失效'));
      else if (key === 'main') state.current = merged;
      else if (key === 'history') state.history = head;
      else state[key] = true;
      await expect(send({ action: 'prepare', main })).rejects.toThrow();
      expect(writes).toEqual([]);
    });
  it.each(['extra', 'badMode', 'inconsistent', 'truncated', 'oldPhoto', 'moved', 'head', 'pr', 'main', 'content',
    'repo', 'autoMerge', 'draft', 'mergeable', 'blocked', 'behind', 'failed', 'pending', 'wrongCheck', 'oldCheck',
    'wrongApp', 'review', 'unknownReview', 'lowercase', 'session', 'noPR', 'base', 'multiple', 'anotherBranch'] as const)(
    '点发布后遇到 %s 仍不得合并', async key => {
      const { state, send, writes, recheck } = fixture();
      state.hasPr = true;
      const request = { ...confirmed };
      switch (key) {
        case 'head': request.head = initial; break;
        case 'main': request.main = initial; break;
        case 'pr': state.pull.number++; break;
        case 'content': state.catalog += ' '; break;
        case 'repo': state.pull.head.repo.id++; break;
        case 'autoMerge': state.pull.auto_merge = {}; break;
        case 'draft': state.pull.draft = true; break;
        case 'mergeable': state.pull.mergeable = false; break;
        case 'blocked': state.pull.mergeable_state = 'blocked'; break;
        case 'behind': state.pull.mergeable_state = 'behind'; break;
        case 'failed': state.run.conclusion = 'failure'; break;
        case 'pending': state.run.status = 'queued'; break;
        case 'wrongCheck': state.run.name = 'docs'; break;
        case 'oldCheck': state.run.head_sha = main; break;
        case 'wrongApp': state.run.app.id++; break;
        case 'review': state.approvals = ['CHANGES_REQUESTED', 'COMMENTED']; break;
        case 'lowercase': state.approvals = ['changes_requested', 'pending']; break;
        case 'unknownReview': state.approvals = ['UNRECOGNIZED']; break;
        case 'session': recheck.mockRejectedValueOnce(new Error('已退出')); break;
        case 'noPR': state.hasPr = false; break;
        case 'base': state.pull.base.sha = initial; break;
        case 'multiple': state.pull.changed_files++; break;
        case 'anotherBranch': state.pull.head.ref = 'another'; break;
        default: state[key] = true;
      }
      await expect(send(request)).rejects.toThrow();
      expect(writes).toEqual([]);
    });
});
