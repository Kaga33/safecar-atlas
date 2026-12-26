import { check, type Entry } from './teamContract';
import { transferContents } from './teamTransfer';

export type PublishStatus = {
  state: 'review' | 'checking' | 'ready' | 'blocked' | 'deploying' | 'live';
  main: string;
  pr?: number;
  head?: string;
};
export type PublishAction = 'status' | 'prepare' | 'publish';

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
