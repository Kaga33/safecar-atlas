// Private, same-service transport. The two endpoints have different runtime settings.
// Never trust an incoming Host, Forwarded header or query parameter to select an origin.
export const entryPath = '/__team/entry';
export const bodyLimit = 32 * 1024;
export const mobileCookie = '__Host-atlas_mobile_';
export const cookieHelp = '登录信息异常。请关闭其他工作台页面，清除此站点的 Cookie 后重新登录。';
export const entryOrigin = /^https:\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)+$/;
export const tokenPattern = /^[a-zA-Z0-9_-]{1,128}$/;

export function routeAllowed(url: URL, method: string) {
  const { pathname: path, search } = url;
  if (url.hash || search.length > 8192) return false;
  if (method === 'GET') {
    if (path === '/auth/callback' || path === '/api/drafts') return true;
    return !search && (path === '/api/session' || path === '/api/members');
  }
  return method === 'POST' && !search && [
    '/auth/login', '/api/drafts', '/api/logout', '/api/members', '/api/review-file',
  ].includes(path);
}

// Bound the actual stream too. A browser or intermediary can omit Content-Length.
export async function readBytes(req: Pick<Request, 'body' | 'headers'>, limit: number) {
  if (!req.body) return new Uint8Array(0);
  if (!(Number(req.headers.get('Content-Length') ?? 0) <= limit)) return null;
  const bytes = new Uint8Array(limit);
  const reader = req.body.getReader();
  let length = 0;
  while (true) {
    const { value, done } = await reader.read();
    if (done) return bytes.subarray(0, length);
    // EdgeOne yields ArrayBuffer chunks, while Workers and browsers yield Uint8Array.
    const raw: unknown = value;
    const chunk = raw instanceof ArrayBuffer ? new Uint8Array(raw) : raw;
    if (!(chunk instanceof Uint8Array) || length + chunk.byteLength > limit) {
      await reader.cancel();
      return null;
    }
    bytes.set(chunk, length);
    length += chunk.byteLength;
  }
}
