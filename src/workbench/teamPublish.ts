import { check, type Entry } from './teamContract';
import { transferContents } from './teamTransfer';

export const siteIssues = {
  timeout: '官网响应超时。',
  response: '官网资源读取失败或响应异常。',
  homepage: '无法识别官网首页的脚本入口。',
  entry: '无法从首页脚本确认所用的车型目录。',
  catalog: '无法读取官网的车型目录格式。',
  target: '无法在官网目录中核对唯一的目标车型。',
  different: '官网车型与原车和本稿都不一致，请核对后续变更。',
};
export type SiteCheck = { state: 'deploying' | 'live' } |
  { state: 'unconfirmed'; issue: keyof typeof siteIssues };
export type PublishStatus = (SiteCheck | { state: 'review' | 'checking' | 'ready' | 'blocked' }) & {
  main: string;
  pr?: number;
  head?: string;
};
export type PublishAction = 'status' | 'prepare' | 'publish';

// Safe, fixed messages shared by the Worker and the publication panel.
export const catalogConflicts = {
  car: '原车型资料已变化，请逐项复核，不可直接套用旧稿。',
  verified: '主线中的这款车已核验，后续更正须单独进行专项复核。',
  image: '原车型引用的图片有变化，请先逐图复核。',
};

// The browser can identify the record and attest to what it saw. It can never supply a
// patch, a branch, a repository, a destination URL, or a replacement review decision.
export async function publicationRequest(item: Entry, action: PublishAction, observed?: PublishStatus) {
  const { id, rev, base } = item;
  const bytes = new TextEncoder().encode(transferContents(item));
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  const fingerprint = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
  const shared = { action, id, rev, base, fingerprint };
  if (action === 'status') return { publication: shared };
  check(observed?.state === (action === 'prepare' ? 'review' : 'ready'), '请先核对最新发布进度', 409);
  const { main, pr, head } = observed;
  return { publication: { ...shared, confirmed: true, main, ...(action === 'publish' ? { pr, head } : {}) } };
}
