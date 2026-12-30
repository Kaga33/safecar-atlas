// Keep the first request independent of React, the editor and the full vehicle catalog.
import { cookieHelp } from './teamTransport';

declare const __TEAM_BASE__: string;
export const teamBase = typeof __TEAM_BASE__ === 'string' ? __TEAM_BASE__ : '';
export type Member = {
  id: string;
  name: string;
  role: 'admin' | 'contributor';
  active: number;
  generation: number;
};
export type Identity = { user: Member; csrf: string; expires: number; base: string };

export class Problem extends Error {
  constructor(
    message: string,
    readonly status = 400,
  ) {
    super(message);
  }
}
export function check(condition: unknown, message: string, status = 400): asserts condition {
  if (!condition) throw new Problem(message, status);
}
export function record(val: unknown): val is Record<string, unknown> {
  return typeof val === 'object' && val !== null && !Array.isArray(val);
}
export function validMember(val: unknown): val is Member {
  return (
    record(val) &&
    typeof val.id === 'string' &&
    !!val.id &&
    typeof val.name === 'string' &&
    !!val.name.trim() &&
    (val.role === 'admin' || val.role === 'contributor') &&
    (val.active === 1 || val.active === 0) &&
    typeof val.generation === 'number' &&
    Number.isSafeInteger(val.generation) &&
    val.generation > 0
  );
}
export function validIdentity(val: unknown): val is Identity {
  return (
    record(val) &&
    validMember(val.user) &&
    val.user.active === 1 &&
    typeof val.base === 'string' &&
    !!val.base &&
    typeof val.csrf === 'string' &&
    !!val.csrf &&
    typeof val.expires === 'number' &&
    Number.isSafeInteger(val.expires) &&
    val.expires > 0
  );
}

export type RequestTeam = <T>(path: string, body?: unknown) => Promise<T>;
export function createRequest(me: Identity | null, locked: (message: string) => void): RequestTeam {
  const api: RequestTeam = async <T>(path: string, body?: unknown) => {
    const headers = new Headers();
    if (me) headers.set('X-CSRF-Token', me.csrf);
    if (body !== undefined) headers.set('Content-Type', 'application/json');
    let response: Response;
    try {
      response = await fetch('/api/' + path, {
        method: body === undefined ? 'GET' : 'POST',
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.timeout(path === 'drafts' && record(body) &&
          Object.hasOwn(body, 'publication') ? 45000 : 15000),
      });
    } catch {
      throw new Problem('连接中断，请恢复网络后核对进度', 0);
    }
    // Lock even if an intermediary replaced the authentication response with HTML.
    if (response.status === 401 || response.status === 419) {
      const invalid = response.status === 419 && response.headers.get('X-Atlas-Session') === 'invalid-cookie';
      const message = invalid ? cookieHelp : me ? '账号状态已变化，请重新登录' : '请先登录';
      locked(me || invalid ? message : '');
      throw new Problem(message, response.status);
    }
    const result: unknown = await response.json().catch(() => null);
    if (!response.ok && record(result) && typeof result.error === 'string') {
      throw new Problem(result.error, response.status);
    }
    if (
      !response.ok ||
      !(path === 'members' ? Array.isArray(result) : record(result)) ||
      (path === 'session' && !validIdentity(result)) ||
      (path === 'logout' && (!record(result) || result.ok !== true))
    ) {
      throw new Problem('未收到完整回复，请稍后核对进度', 0);
    }
    return result as T;
  };
  return api;
}
