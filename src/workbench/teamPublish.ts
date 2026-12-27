import { check, type Entry } from './teamContract';
import { transferContents } from './teamTransfer';

export type PublishStatus = {
  state: 'review' | 'checking' | 'ready' | 'blocked' | 'deploying' | 'live';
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
