import { check, Problem, record } from './teamSession';
import { readBytes } from './teamTransport';
import type { PublishAction } from './teamPublish';

export const repository = 'Kaga33/safecar-atlas';
export const repositoryId = 1486128750;
const api = 'https://api.github.com';
const unavailable = '暂时无法核对仓库状态，请刷新进度。请勿重复发起发布。';
const configuration = '站长发布服务尚未接通，请核对单仓应用设置。';
const b64url = (b: string) => btoa(b).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
const encoder = new TextEncoder();

async function appProof(client: string, key: string) {
  const seconds = Math.floor(Date.now() / 1000);
  const header = b64url(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
  const payload = b64url(JSON.stringify({ iss: client, iat: seconds - 60, exp: seconds + 240 }));
  const message = header + '.' + payload;
  const algorithm = { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' };
  const signer = await crypto.subtle.importKey('pkcs8', Uint8Array.from(atob(key), c => c.charCodeAt(0)),
    algorithm, false, ['sign']);
  const signed = await crypto.subtle.sign(algorithm, signer, encoder.encode(message));
  return message + '.' + b64url(String.fromCharCode(...new Uint8Array(signed)));
}

// Never follow Location, use response links as request destinations or forward remote
// error text to the team. In particular a timeout on PUT has an unknown outcome.
async function request(path: string, bearer: string, method: 'POST' | 'GET' | 'PUT', body?: unknown, raw = false) {
  try {
    return await fetch(api + path, {
      method, redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(9000),
      headers: {
        Authorization: 'Bearer ' + bearer, 'User-Agent': 'SafeCar-Atlas-Publish',
        Accept: raw ? 'application/vnd.github.raw+json' : 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28', 'Cache-Control': 'no-cache',
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Problem(unavailable, 503);
  }
}

async function content(response: Response, limit = 1024 * 1024) {
  if (![200, 201].includes(response.status) || response.headers.has('content-range')) {
    await response.body?.cancel();
    const conflict = [405, 409, 422].includes(response.status);
    throw new Problem(conflict ? '待发布版本或仓库检查已有变化，请刷新进度并核对数据 PR。' : unavailable,
      conflict ? 409 : 503);
  }
  const bytes = await readBytes(response, limit);
  check(bytes?.length, unavailable, 503);
  return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
}

async function json<T>(response: Response): Promise<T> {
  return JSON.parse(await content(response));
}

export async function publishGitHub(secret: string | undefined, action: PublishAction) {
  const app: unknown = secret && JSON.parse(secret);
  check(record(app) && typeof app.client === 'string' && /^[A-Za-z0-9_.-]+$/.test(app.client) &&
    Number.isSafeInteger(app.installation) && Number(app.installation) > 0 && typeof app.key === 'string',
  configuration, 503);
  const proof = await appProof(app.client, app.key);
  const permissions = {
    contents: action === 'status' ? 'read' : 'write',
    pull_requests: action === 'prepare' ? 'write' : 'read',
    checks: 'read',
  };
  const minted = await request('/app/installations/' + app.installation + '/access_tokens', proof, 'POST',
    { repository_ids: [repositoryId], permissions });
  check(minted.status === 201, configuration, 503);
  const grant: unknown = await json(minted);
  check(record(grant) && typeof grant.token === 'string' && !!grant.token, configuration, 503);
  const token = grant.token;
  // Some token responses omit repositories. Never infer the scope from an
  // omitted list, even though the request specified a single repository ID.
  const repos = grant.repositories === undefined
    ? (await json<{ repositories: unknown }>(await request('/installation/repositories?per_page=2', token, 'GET'))).repositories
    : grant.repositories;
  check(Array.isArray(repos) && repos.length === 1 && repos[0].id === repositoryId &&
    repos[0].full_name === repository, configuration, 503);
  const root = '/repos/' + repository;
  return {
    async get<T>(path: string): Promise<T> {
      return json<T>(await request(root + path, token, 'GET'));
    },
    async catalog(sha: string) {
      return content(await request(root + '/contents/src/data/cars.json?ref=' + sha, token, 'GET',
        undefined, true), 2 * 1024 * 1024);
    },
    async optionalRef(name: string) {
      const result = await request(root + '/git/ref/heads/' + name, token, 'GET');
      if (result.status === 404) {
        await result.body?.cancel();
        return;
      }
      const ref: unknown = await json(result);
      check(record(ref) && ref.ref === 'refs/heads/' + name && record(ref.object) && ref.object.type === 'commit',
        unavailable, 503);
      return ref.object.sha;
    },
    async create<T>(path: '/git/trees' | '/git/commits' | '/git/refs' | '/pulls', body: unknown): Promise<T> {
      check(action === 'prepare', '请先确认公开范围', 403);
      return json<T>(await request(root + path, token, 'POST', body));
    },
    async manualMerge(pr: number, head: string) {
      check(action === 'publish', '仅站长手动发布可合并', 403);
      const result: unknown = await json(await request(root + '/pulls/' + pr + '/merge',
        token, 'PUT', { merge_method: 'merge', sha: head }));
      check(record(result) && result.merged === true && typeof result.sha === 'string' &&
        /^[a-f0-9]{40}$/.test(result.sha), unavailable, 503);
      return result.sha;
    },
  };
}
export type PublishGitHub = Awaited<ReturnType<typeof publishGitHub>>;
