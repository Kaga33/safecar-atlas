import { createRequest, Problem, teamBase, type Identity } from './teamSession';
import { cookieHelp } from './teamTransport';

const entry = document.getElementById('entry')!;
const message = document.getElementById('entry-status')!;
const retry = document.getElementById('retry')!;
const form = entry.querySelector('form')!;
const title = entry.querySelector('h2')!;
const loginTitle = title.textContent;
const login = new URLSearchParams(location.search).get('login');

function showLogin(text: string, canRetry = false) {
  entry.hidden = false;
  form.hidden = false;
  title.textContent = loginTitle;
  message.textContent = text;
  retry.hidden = !canRetry;
}

// WebKit can remember a failed module across a normal page reload. Retry only
// the build's public assets, once on a user click, before requesting a fresh page.
function offerRetry() {
  message.textContent = '工作台资源加载失败，请检查网络后重新加载。';
  retry.onclick = async (event) => {
    event.preventDefault();
    if (retry.hidden) return;
    retry.hidden = true;
    message.textContent = '正在重新加载工作台…';
    const links = document.querySelectorAll<HTMLLinkElement>(
      'link[rel="modulepreload"],link[rel="stylesheet"]',
    );
    await Promise.allSettled(
      Array.from(links, async (link) => {
        const url = new URL(link.href);
        if (
          link.sheet ||
          url.origin !== location.origin ||
          !/^\/assets\/[\w-]+\.(js|css)$/.test(url.pathname) ||
          url.search
        )
          return;
        const res = await fetch(url, {
          cache: 'reload',
          redirect: 'error',
          signal: AbortSignal.timeout(8000),
        });
        if (res.ok) await res.arrayBuffer();
      }),
    );
    location.replace('/');
  };
}

async function start() {
  const issue = login === 'denied' ? '账号未开通或已停用，请联系站长' : login ? '登录未完成，请重试' : '';
  // Keep the native form usable during a slow session check.
  const slow = setTimeout(() => showLogin(issue || '正在核对登录状态…', true), 1200);
  let me: Identity;
  try {
    me = await createRequest(null, () => {})<Identity>('session');
  } catch (error) {
    if (error instanceof Problem && (error.status === 401 || error.status === 419))
      showLogin(error.message === cookieHelp ? cookieHelp : issue);
    else showLogin('暂时无法核对登录状态，请检查网络后重新加载。', true);
    return;
  } finally {
    clearTimeout(slow);
  }
  if (me.base !== teamBase) return showLogin('目录已更新，请重新加载。', true);
  if (me.expires * 1000 <= Date.now()) return showLogin('会话已到期，请重新登录');
  history.replaceState(null, '', '/');
  form.hidden = true;
  title.textContent = '已登录团队工作台';
  message.textContent = '正在加载工作台…';
  retry.hidden = false;
  try {
    const { mountTeam } = await import('./team');
    if (me.expires * 1000 <= Date.now()) return showLogin('会话已到期，请重新登录');
    mountTeam(me, showLogin);
    entry.hidden = true;
  } catch {
    offerRetry();
  }
}

void start();
