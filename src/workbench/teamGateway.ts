import { bodyLimit, cookieHelp, entryOrigin, entryPath, mobileCookie, readBytes, routeAllowed, tokenPattern } from './teamTransport';

type Settings = { origin: string; upstream: string; issuer: string; token: string };
type Transport = (url: string, init: RequestInit) => Promise<Response>;
type Context = { request: Request; env: { TEAM_ENTRY?: string } };

function headers() {
  return new Headers({
    'Cache-Control': 'private, no-store',
    'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    'X-Content-Type-Options': 'nosniff',
    'X-Robots-Tag': 'noindex, nofollow',
    'Referrer-Policy': 'no-referrer',
  });
}

function failure(status = 503) {
  const error = status === 413 ? '请求过大' : '工作台连接暂不可用，请稍后刷新核对。';
  const h = headers();
  h.set('Content-Type', 'application/json; charset=utf-8');
  return new Response(JSON.stringify({ error }), { status, headers: h });
}

class InvalidCookie extends Error {}

function cookie(req: Request, name: string) {
  const key = mobileCookie + name + '=';
  const matches = (req.headers.get('Cookie') || '').split(';').map(s => s.trim()).filter(s => s.startsWith(key));
  if (matches.length === 0) return undefined;
  const value = matches[0].slice(key.length);
  if (matches.length !== 1 || !tokenPattern.test(value)) throw new InvalidCookie();
  return value;
}

const fetchOptions = { redirect: 'manual', credentials: 'omit' } as const;

async function publicFile(path: string, settings: Settings, send: Transport) {
  // Reuse exactly the Worker release, without attaching gateway or browser credentials.
  const res = await send(settings.upstream + path, { ...fetchOptions, method: 'GET' });
  const type = (res.headers.get('Content-Type') || '').split(';')[0].trim().toLowerCase();
  const html = path === '/';
  const valid = html ? type === 'text/html' : path.endsWith('.css') ? type === 'text/css' :
    type === 'text/javascript' || type === 'application/javascript';
  if (res.status !== 200 || res.redirected || res.headers.has('Set-Cookie') || !valid) return failure(502);
  const h = headers();
  h.set('Content-Type', type + '; charset=utf-8');
  if (html) {
    const csp = res.headers.get('Content-Security-Policy') || '';
    if (!csp.includes("frame-ancestors 'none'") || !csp.includes("style-src 'self' 'sha256-") ||
      !csp.endsWith("form-action 'self' " + settings.issuer)) return failure(502);
    h.set('Content-Security-Policy', csp);
    // The native login POST must keep its same-origin Origin header.
    h.set('Referrer-Policy', 'same-origin');
  } else if (res.headers.get('Cache-Control') === 'private, max-age=31536000, immutable') {
    h.set('Cache-Control', 'private, max-age=31536000, immutable');
  }
  return new Response(res.body, { headers: h });
}

function reply(result: Response, url: URL, settings: Settings) {
  const raw = result.headers.get('X-Atlas-Result');
  if (result.redirected || result.status < 200 || (result.status >= 300 && result.status < 400) ||
    result.headers.has('Set-Cookie') || !raw ||
    result.headers.get('Content-Type')?.split(';')[0] !== 'application/json') return failure(502);
  const { location, cookies } = JSON.parse(raw);
  const login = url.pathname === '/auth/login';
  const callback = url.pathname === '/auth/callback';
  const logout = url.pathname === '/api/logout';
  const h = headers();
  if (!Array.isArray(cookies) || cookies.length > 2) return failure(502);
  for (const value of cookies) {
    if (typeof value !== 'string' || !value.startsWith(mobileCookie)) return failure(502);
    const name = value.slice(mobileCookie.length);
    if (!/^(login|session)=[A-Za-z0-9_-]{0,128}; Path=\/; Max-Age=(0|300|14400); HttpOnly; SameSite=Lax; Secure$/.test(name) ||
      !(callback || (login && name.startsWith('login=')) || (logout && name.startsWith('session=;'))))
      return failure(502);
    h.append('Set-Cookie', value);
  }
  if (login || callback) {
    if (result.status !== 200 || !cookies.length || typeof location !== 'string') return failure(502);
    if (login) {
      const target = new URL(location);
      const redirects = target.searchParams.getAll('redirect_uri');
      if (!location.startsWith(settings.issuer + 'authorize?') || target.hash ||
        redirects.length !== 1 || redirects[0] !== settings.origin + '/auth/callback') return failure(502);
    } else if (!['/', '/?login=failed', '/?login=denied'].includes(location)) return failure(502);
    h.set('Location', location);
    return new Response(null, { status: 303, headers: h });
  }
  if (location !== null) return failure(502);
  h.set('Content-Type', 'application/json; charset=utf-8');
  return new Response(result.body, { status: result.status, headers: h });
}

async function handle(req: Request, config: string, send: Transport) {
  const settings: Settings = JSON.parse(config);
  const { origin, upstream, issuer, token } = settings;
  const url = new URL(req.url);
  if (!entryOrigin.test(origin) || origin !== url.origin || url.username || url.password ||
    (req.headers.has('Host') && req.headers.get('Host') !== url.host)) return failure(403);
  if (!/^https:\/\/[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev$/.test(upstream) || upstream === origin ||
    !/^https:\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)*\.auth0\.com\/$/.test(issuer) ||
    !/^[0-9a-f]{64}$/.test(token)) return failure();
  const { method } = req;
  const { pathname, search } = url;
  if (method === 'GET') {
    if (pathname === '/' || (!search && /^\/assets\/[\w-]+-[\w-]{8,}\.(js|css)$/.test(pathname)))
      return publicFile(pathname, settings, send);
    if (pathname === '/favicon.ico') return new Response(null, { status: 204, headers: headers() });
  }
  if (!routeAllowed(url, method)) return failure(404);
  const site = req.headers.get('Sec-Fetch-Site');
  const source = req.headers.get('Origin');
  if ((method === 'POST' && source !== origin) ||
    (pathname !== '/auth/callback' && ((site && site !== 'same-origin') || (source && source !== origin))))
    return failure(403);
  const api = pathname.startsWith('/api/');
  const csrf = api ? req.headers.get('X-CSRF-Token') ?? undefined : undefined;
  if (csrf !== undefined && !tokenPattern.test(csrf)) return failure(403);
  let body: string | undefined;
  if (method === 'POST' && api) {
    if (req.headers.get('Content-Type')?.split(';')[0] !== 'application/json') return failure(415);
    const bytes = await readBytes(req, bodyLimit);
    if (!bytes) return failure(413);
    body = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  }
  // Only this server knows the fixed endpoint and its token. The body is never retried.
  const result = await send(upstream + entryPath, {
    ...fetchOptions,
    method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      method, path: pathname + search, origin: source, csrf, body,
      login: pathname === '/auth/callback' ? cookie(req, 'login') : undefined,
      session: api || pathname === '/auth/callback' ? cookie(req, 'session') : undefined,
    }),
  });
  return reply(result, url, settings);
}

export async function gateway(req: Request, config: string | undefined, send: Transport) {
  try {
    return config ? await handle(req, config, send) : failure();
  } catch (error) {
    if (error instanceof InvalidCookie) {
      const h = headers();
      h.set('X-Atlas-Session', 'invalid-cookie');
      h.set('Content-Type', 'text/plain; charset=utf-8');
      return new Response(cookieHelp, { status: 419, headers: h });
    }
    return failure();
  }
}

export function onRequest({ request, env }: Context) {
  return gateway(request, env?.TEAM_ENTRY, fetch);
}
