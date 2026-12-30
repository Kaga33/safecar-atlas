import type { Entry } from './teamContract';
import { checkPublishedTarget } from './teamPublishCandidate';
import type { SiteCheck } from './teamPublish';

const site = 'https://www.safecar.dpdns.org';

// Only GET the root and two Vite asset names. No incoming request, token or draft
// data is forwarded. Bound decoded bytes even if the CDN omits Content-Length.
async function read(path: string, limit: number, signal: AbortSignal) {
  if (signal.aborted) throw Error();
  const url = site + path;
  const response = await fetch(url, {
    method: 'GET',
    credentials: 'omit',
    redirect: 'manual',
    cache: 'no-store',
    headers: { 'Cache-Control': 'no-cache' },
    signal,
  });
  const { headers, body } = response;
  const length = headers.get('content-length');
  const mime = headers.get('content-type')?.split(';')[0].trim().toLowerCase();
  if (response.status !== 200 || response.redirected || (response.url && response.url !== url) ||
      !body || headers.has('content-range') ||
      (length !== null && (!/^\d+$/.test(length) || Number(length) > limit)) ||
      (path === '/' ? mime !== 'text/html' : !/^(?:text|application)\/(?:x-)?javascript$/.test(mime ?? ''))) {
    throw Error();
  }

  const reader = body.getReader();
  const bytes = new Uint8Array(limit);
  let size = 0;
  while (!signal.aborted) {
    const { done, value } = await reader.read();
    if (done) {
      if (length !== null && !headers.has('content-encoding') && size !== Number(length)) throw Error();
      return new TextDecoder('utf-8', { fatal: true }).decode(bytes.subarray(0, size));
    }
    if (!(value instanceof Uint8Array) || !value.byteLength || size + value.byteLength > limit) {
      await reader.cancel();
      break;
    }
    bytes.set(value, size);
    size += value.byteLength;
  }
  throw Error();
}

// Accept only the public build's module script and optional preload. A hint
// alone cannot establish which catalog the current entry point actually uses.
function assets(html: string) {
  const head = /^(?:<!doctype html>\s*)?<html(?:\s[^<>]*)?>\s*<head>([\s\S]*?)<\/head>/i.exec(html.trimStart())?.[1];
  if (!head || !html.trimEnd().endsWith('</html>') || html.match(/<script\s/gi)?.length !== 1) return;
  // Strip only known non-entry elements. Comments, templates, a base URL,
  // additional scripts or other unexpected markup must not hide a stale URL.
  const script = head.replace(/<script>[^<]*<\/script>|<title>[^<]*<\/title>|<(?:link|meta)\s[^<>]*>/g, '').trim();
  const entry = /^<script type="module"(?: crossorigin)? src="(\/assets\/index-[\w-]{1,64}\.js)"><\/script>$/.exec(script);
  const preload = /<link rel="modulepreload"(?: crossorigin)? href="\/assets\/(cars-data-[\w-]{1,64}\.js)">/.exec(head);
  if (!entry || (html.match(/cars-data-/g)?.length ?? 0) !== (preload ? 1 : 0)) return;
  return { entry: entry[1], hint: preload?.[1] };
}

function importedCatalog(index: string) {
  const binding = /(?:^|;)\s*import\{c as [\w$]+(?:,s as [\w$]+)?\}from"\.\/(cars-data-[\w-]{1,64}\.js)"(?=;)/.exec(index);
  if (!binding || binding.index > 8192) return;
  // The current build starts with a Vite dependency table and static imports.
  // Don't recognize a quoted string, comment or dynamic import as the binding.
  const name = binding[1];
  const prefix = index.slice(0, binding.index);
  if (/['"\\/\x60]/.test(prefix.replace(/"[^"\\\n]*"/g, '')) ||
      prefix.replace('"assets/' + name + '"', '').includes('cars-data-') ||
      index.slice(binding.index + binding[0].length).includes('cars-data-')) return;
  return name;
}

// Decode a single literal in the exact src/config/publicCatalog.ts build
// envelope. Never load the module. Reject expressions and extra statements.
function catalogSource(js: string): string | undefined {
  const start = /^const ([a-zA-Z_$][\w$]*)=JSON\.parse\((['"])/.exec(js);
  if (!start) return;
  const quote = start[2];
  const from = start[0].length;
  let end = from;
  while (end < js.length && js[end] !== quote) end += js[end] === '\\' ? 2 : 1;
  const tail = /^\),([a-zA-Z_$][\w$]*)=new Set\((\[[^\]]*\])\);export\{([\w$]+) as c,([\w$]+) as s\};\s*$/.exec(js.slice(end + 1));
  if (!tail || tail[3] !== start[1] || tail[4] !== tail[1] || tail[1] === start[1]) return;
  const shared: unknown = JSON.parse(tail[2]);
  if (!Array.isArray(shared) || !shared.every(path => typeof path === 'string')) return;
  if (quote === '"') return JSON.parse(js.slice(from - 1, end + 1));
  const literal = js.slice(from, end);
  if (/[\r\n]/.test(literal)) return;
  if (!literal.includes('\\')) return literal;
  // Convert single-quoted JS to a JSON string, preserving escaped backslashes.
  return JSON.parse('"' + literal.replace(/\\.|"/g, s => s === '"' ? '\\"' : s === "\\'" ? "'" : s) + '"');
}

async function verify(item: Entry, signal: AbortSignal): Promise<SiteCheck> {
  const refs = assets(await read('/', 64 * 1024, signal));
  if (!refs) return { state: 'unconfirmed', issue: 'homepage' };
  const name = importedCatalog(await read(refs.entry, 1024 * 1024, signal));
  if (!name || (refs.hint && name !== refs.hint)) return { state: 'unconfirmed', issue: 'entry' };
  const js = await read('/assets/' + name, 2 * 1024 * 1024, signal);
  if (signal.aborted) return { state: 'unconfirmed', issue: 'timeout' };
  let source;
  try { source = catalogSource(js); } catch { /* Invalid literal in the expected build format. */ }
  if (!source) return { state: 'unconfirmed', issue: 'catalog' };
  return checkPublishedTarget(item, source);
}

export async function checkPublishedSite(item: Entry): Promise<SiteCheck> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<SiteCheck>(resolve => {
    timer = setTimeout(() => resolve({ state: 'unconfirmed', issue: 'timeout' }), 8000);
  });
  try {
    return await Promise.race([verify(item, controller.signal), deadline]);
  } catch {
    return { state: 'unconfirmed', issue: 'response' };
  } finally {
    clearTimeout(timer);
    controller.abort();
  }
}
