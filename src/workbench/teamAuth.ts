import type { D1Database } from '@cloudflare/workers-types';
import * as oauth from 'oauth4webapi';
import { check, Problem, type Member } from './teamContract';
import { mobileCookie } from './teamTransport';

export interface Env {
  DB: D1Database;
  ASSETS: { fetch(req: Request): Promise<Response> };
  TEAM_ORIGIN: string;
  AUTH_ISSUER: string;
  CLIENT_ID: string;
  CLIENT_SECRET: string;
  OWNER_SUB: string;
  TEAM_GATEWAY?: string;
  TEAM_PEER_REVIEW?: string;
  TEAM_RECEIPT_SNAPSHOT?: string;
  // Worker secret only. A repository-scoped App is independent of member login.
  TEAM_PUBLISH_APP?: string;
  // Only set on the per-request copy after the Worker authenticates the gateway.
  mobile?: true;
}
export interface Session extends Member {
  hash: string;
  csrf: string;
  expires: number;
}
const TTL = 4 * 3600;
const local = /^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/;
const databaseUser = /^auth0\|[a-zA-Z0-9_-]{1,120}$/;
export const now = () => Math.floor(Date.now() / 1000);
export async function digest(value: string) {
  const sha = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
  return Array.from(new Uint8Array(sha), (b) => b.toString(16).padStart(2, '0')).join('');
}
export function configuration(env: Env, req: Request) {
  const { TEAM_ORIGIN: origin, AUTH_ISSUER: issuer } = env;
  const dev = local.test(origin);
  check(
    origin === new URL(req.url).origin &&
      (dev || origin.startsWith('https://')) &&
      ((dev && /^http:\/\/localhost:[1-9]\d{0,4}\/$/.test(issuer)) ||
        /^https:\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)*\.auth0\.com\/$/.test(issuer)) &&
      databaseUser.test(env.OWNER_SUB) &&
      env.CLIENT_ID &&
      env.CLIENT_SECRET,
    '工作台未配置',
    503,
  );
}
export function identity(env: Env, subject: string) {
  check(databaseUser.test(subject), '请使用指定数据库连接的 Auth0 用户编号');
  return digest(JSON.stringify([env.AUTH_ISSUER, env.CLIENT_ID, subject]));
}
function cookieName(env: Env, name: string) {
  if (env.mobile === true) return mobileCookie + name;
  return (local.test(env.TEAM_ORIGIN) ? '' : '__Host-') + 'atlas_' + name;
}
// Separate database keys even if a cookie is manually copied and renamed.
function sessionKey(env: Env, token: string) {
  return digest(token).then((hash) => (env.mobile === true ? 'mobile:' : '') + hash);
}
function binding(env: Env, purpose: 'state' | 'nonce', verifier: string) {
  return digest((env.mobile === true ? env.TEAM_ORIGIN + ':' : '') + purpose + ':' + verifier);
}
function cookie(env: Env, name: string, value: string, age: number) {
  return (
    cookieName(env, name) +
    '=' +
    value +
    '; Path=/; Max-Age=' +
    age +
    '; HttpOnly; SameSite=Lax' +
    (local.test(env.TEAM_ORIGIN) ? '' : '; Secure')
  );
}
function readCookie(env: Env, req: Request, name: string) {
  const prefix = cookieName(env, name) + '=';
  return req.headers
    .get('Cookie')
    ?.split(';')
    .map((s) => s.trim())
    .find((s) => s.startsWith(prefix))
    ?.slice(prefix.length);
}
function redirect(location: string, cookies: string[]) {
  const headers = new Headers({ Location: location });
  for (const entry of cookies) headers.append('Set-Cookie', entry);
  return new Response(null, { status: 303, headers });
}

export async function startLogin(env: Env) {
  // A separate short-lived HttpOnly cookie binds state, verifier and nonce to this browser.
  const key = oauth.generateRandomCodeVerifier();
  const url = new URL('authorize', env.AUTH_ISSUER);
  url.search = new URLSearchParams({
    client_id: env.CLIENT_ID,
    response_type: 'code',
    scope: 'openid',
    prompt: 'login',
    redirect_uri: env.TEAM_ORIGIN + '/auth/callback',
    state: await binding(env, 'state', key),
    code_challenge_method: 'S256',
    code_challenge: await oauth.calculatePKCECodeChallenge(key),
    nonce: await binding(env, 'nonce', key),
  }).toString();
  return redirect(url.href, [cookie(env, 'login', key, 300)]);
}

async function authenticate(env: Env, req: Request) {
  const verifier = readCookie(env, req, 'login');
  check(verifier, '登录已失效', 401);
  const issuer = env.AUTH_ISSUER;
  const as: oauth.AuthorizationServer = {
    issuer,
    token_endpoint: issuer + 'oauth/token',
    jwks_uri: issuer + '.well-known/jwks.json',
  };
  const client: oauth.Client = { client_id: env.CLIENT_ID, id_token_signed_response_alg: 'RS256' };
  const options = {
    [oauth.allowInsecureRequests]: local.test(env.TEAM_ORIGIN),
    signal: () => AbortSignal.timeout(6000),
  };
  const params = oauth.validateAuthResponse(as, client, new URL(req.url), await binding(env, 'state', verifier));
  const result = await oauth.authorizationCodeGrantRequest(
    as,
    client,
    oauth.ClientSecretPost(env.CLIENT_SECRET),
    params,
    env.TEAM_ORIGIN + '/auth/callback',
    verifier,
    options,
  );
  const token = await oauth.processAuthorizationCodeResponse(as, client, result, {
    requireIdToken: true,
    expectedNonce: await binding(env, 'nonce', verifier),
  });
  await oauth.validateApplicationLevelSignature(as, result, options);
  const claims = oauth.getValidatedIdTokenClaims(token);
  check(claims && claims.aud === env.CLIENT_ID && typeof claims.sub === 'string', '登录失败', 401);
  return identity(env, claims.sub);
}

export async function callback(env: Env, req: Request) {
  const clear = cookie(env, 'login', '', 0);
  let subject: string;
  try {
    subject = await authenticate(env, req);
  } catch {
    return redirect('/?login=failed', [clear]);
  }
  const owner = await identity(env, env.OWNER_SUB);
  const db = env.DB;
  if (subject === owner) {
    await db
      .prepare(
        "INSERT INTO members(id,identity,name,role) VALUES('owner',?,'站长','admin') ON CONFLICT DO NOTHING",
      )
      .bind(owner)
      .run();
  }
  const token = oauth.generateRandomState();
  const old = readCookie(env, req, 'session');
  const results = await db.batch([
    db.prepare('DELETE FROM sessions WHERE expires<=? OR hash=?').bind(now(), old ? await sessionKey(env, old) : ''),
    db
      .prepare(
        `INSERT INTO sessions(hash,member,generation,csrf,expires)
      SELECT ?,id,generation,?,? FROM members WHERE identity=? AND active=1
      AND EXISTS(SELECT 1 FROM members WHERE id='owner' AND identity=?)`,
      )
      .bind(await sessionKey(env, token), oauth.generateRandomState(), now() + TTL, subject, owner),
  ]);
  if (results[1].meta.changes !== 1)
    return redirect('/?login=denied', [clear, cookie(env, 'session', '', 0)]);
  return redirect('/', [clear, cookie(env, 'session', token, TTL)]);
}

export async function getSession(env: Env, req: Request) {
  const raw = readCookie(env, req, 'session');
  if (!raw) throw new Problem('请先登录', 401);
  const row = await env.DB.prepare(
    `SELECT m.id,m.name,m.role,m.active,m.generation,s.hash,s.csrf,s.expires
    FROM sessions s JOIN members m ON m.id=s.member AND m.generation=s.generation
    WHERE s.hash=? AND s.expires>? AND m.active=1
    AND EXISTS(SELECT 1 FROM members WHERE id='owner' AND identity=?)`,
  )
    .bind(await sessionKey(env, raw), now(), await identity(env, env.OWNER_SUB))
    .first<Session>();
  check(row, '会话已过期或账号停用，请重新登录', 401);
  return row;
}
export async function logout(env: Env, user: Session) {
  await env.DB.prepare('DELETE FROM sessions WHERE hash=?').bind(user.hash).run();
  return Response.json({ ok: true }, { headers: { 'Set-Cookie': cookie(env, 'session', '', 0) } });
}
