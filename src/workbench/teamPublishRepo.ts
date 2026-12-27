import { digest } from './teamAuth';
import { catalog, check, teamBase, type Entry } from './teamContract';
import { catalogConflicts, type PublishStatus } from './teamPublish';
import { resolveCandidate } from './teamPublishCandidate';
import { repository, repositoryId, type PublishGitHub } from './teamPublishGitHub';
import { publishedOnSite } from './teamPublishLive';

declare const __TEAM_SOURCE_REF__: string;
const dataFile = 'src/data/cars.json';
const changed = '主线或待发布版本已变化，请刷新后重新核对。';
const mismatch = '数据 PR 与本次采纳的单车变更不一致，已停止发布。';
const gitId = (s: unknown): s is string => typeof s === 'string' && /^[a-f0-9]{40}$/.test(s);
const positive = (n: unknown): n is number => Number.isSafeInteger(n) && Number(n) > 0;

type Branch = { sha: string; ref: string; repo: { id: number; full_name: string } };
type Pull = {
  number: number; base: Branch; head: Branch; state: string; merged: boolean; auto_merge: unknown;
  draft: boolean; changed_files: number; commits: number; mergeable: boolean | null; mergeable_state: string;
};
type File = { path: string; type: string; mode: string; sha: string };
type Commit = { sha: string; tree: { sha: string }; parents: { sha: string }[] };
type Check = { name: string; head_sha: string; app: { id: number }; status: string; conclusion: string | null };
type Review = { user: { id: number }; state: string };
export type Instruction =
  | { action: 'status' }
  | { action: 'prepare'; main: string }
  | { action: 'publish'; main: string; head: string; pr: number };

async function readTree(git: PublishGitHub, sha: string) {
  const result = await git.get<{ truncated: boolean; tree: File[] }>('/git/trees/' + sha + '?recursive=1');
  check(result.truncated === false && Array.isArray(result.tree), '无法核对完整仓库目录', 409);
  const files = new Map<string, File>();
  for (const file of result.tree) {
    check(gitId(file.sha) && !!file.path && !files.has(file.path), mismatch, 409);
    files.set(file.path, file);
  }
  const json = files.get(dataFile);
  check(json?.mode === '100644' && json.type === 'blob' && !files.has('src/data/versions.json'), mismatch, 409);
  return files;
}

// Same cross-catalog rule as scripts/team_catalog.py. Check the original car (in
// buildCandidate), ancestry and every referenced photo, even if its URL stayed put.
async function sourceCheck(git: PublishGitHub, main: string, source: string, item: Entry) {
  const ref = typeof __TEAM_SOURCE_REF__ === 'string' && __TEAM_SOURCE_REF__;
  if (!ref) {
    check(await digest(source) === teamBase, '请在工作台构建中指定原协作目录，再核对跨目录申请。', 409);
    return readTree(git, main);
  }
  check(gitId(ref), changed, 409);
  const path = '/compare/' + ref + '...' + main + '?page=2&per_page=1';
  // Page two omits the possibly very large diff. The merge base covers the entire comparison.
  const [relation, original, current] = await Promise.all([
    git.get<{ merge_base_commit: { sha: string } }>(path), readTree(git, ref), readTree(git, main),
  ]);
  check(relation.merge_base_commit.sha === ref, '原协作目录不在当前主线历史中。', 409);
  const car = catalog.find(row => row.id === item.target)!;
  for (const url of [car.imageUrl, ...car.evidenceImages?.map(image => image.url) ?? []]) {
    if (url === null) continue;
    const path = 'public' + url.split('?')[0];
    const old = original.get(path), next = current.get(path);
    check(old?.type === 'blob' && next?.type === 'blob' && old.mode === '100644' && next.mode === old.mode &&
      old.sha === next.sha, catalogConflicts.image, 409);
  }
  return current;
}

async function commitAt(git: PublishGitHub, sha: string) {
  const commit = await git.get<Commit>('/git/commits/' + sha);
  check(commit.sha === sha && gitId(commit.tree.sha), changed, 409);
  return commit;
}

async function verifyHead(git: PublishGitHub, main: string, base: Map<string, File>, head: string, candidate: string) {
  const [commit, next, contents] = await Promise.all([
    commitAt(git, head), readTree(git, head), git.catalog(head),
  ]);
  check(commit.parents.length === 1 && commit.parents[0].sha === main && contents === candidate &&
    next.size === base.size, mismatch, 409);
  for (const [path, file] of base) {
    const other = next.get(path);
    check(other?.type === file.type && other.mode === file.mode, mismatch, 409);
    // Only the catalog and its two enclosing tree objects can change.
    if (path !== dataFile && path !== 'src' && path !== 'src/data') check(other.sha === file.sha, mismatch, 409);
  }
}

async function ensureCurrent(git: PublishGitHub, main: string, recheck: () => Promise<void>) {
  check(await git.optionalRef('main') === main, changed, 409);
  await recheck();
}

async function prepare(git: PublishGitHub, main: string, branch: string, base: Map<string, File>,
  candidate: string, recheck: () => Promise<void>): Promise<PublishStatus> {
  // Never force-push, replace a branch or modify main. Recover a lost POST response
  // only by reading back the exact immutable commit, after another owner confirmation.
  let head = await git.optionalRef(branch);
  if (head === undefined) {
    const parent = await commitAt(git, main);
    await ensureCurrent(git, main, recheck);
    const tree = await git.create<{ sha: string }>('/git/trees', {
      base_tree: parent.tree.sha, tree: [{ path: dataFile, type: 'blob', mode: '100644', content: candidate }],
    });
    check(gitId(tree.sha), mismatch, 409);
    const commit = await git.create<{ sha: string }>('/git/commits', {
      message: '更新已复核的车型资料', tree: tree.sha, parents: [main],
    });
    check(gitId(commit.sha), mismatch, 409);
    head = commit.sha;
    await ensureCurrent(git, main, recheck);
    await git.create('/git/refs', { ref: 'refs/heads/' + branch, sha: head });
  }
  check(gitId(head), mismatch, 409);
  await verifyHead(git, main, base, head, candidate);
  await ensureCurrent(git, main, recheck);
  const pull = await git.create<Pull>('/pulls', {
    title: '更新已复核的车型资料', head: branch, base: 'main',
    body: '仅更新一款车型的公开字段。请核对目录差异与必需检查，检查通过后由站长手动发布。',
  });
  check(positive(pull.number) && pull.head.sha === head && pull.base.sha === main, changed, 409);
  return { state: 'checking', main, head, pr: pull.number };
}

async function checks(git: PublishGitHub, pull: Pull): Promise<'blocked' | 'checking' | 'ready'> {
  const [runs, reviews] = await Promise.all([
    git.get<{ total_count: number; check_runs: Check[] }>('/commits/' + pull.head.sha +
      '/check-runs?check_name=validate-test-build&filter=latest&per_page=100'),
    git.get<Review[]>('/pulls/' + pull.number + '/reviews?per_page=100'),
  ]);
  if (!Array.isArray(reviews) || reviews.length >= 100 || runs.total_count !== runs.check_runs.length)
    return 'blocked';
  const objections = new Set<number>();
  for (const review of reviews) {
    const state = String(review.state).toUpperCase();
    if (['COMMENTED', 'PENDING', 'DISMISSED'].includes(state)) continue;
    if (!positive(review.user?.id)) return 'blocked';
    if (state === 'CHANGES_REQUESTED') objections.add(review.user.id);
    else if (state === 'APPROVED') objections.delete(review.user.id);
    else return 'blocked';
  }
  if (objections.size || pull.mergeable === false || pull.mergeable_state === 'behind') return 'blocked';
  const required = runs.check_runs.filter(run => run.name === 'validate-test-build' &&
    run.head_sha === pull.head.sha && run.app.id === 15368);
  if (!required.length || required.some(run => run.status !== 'completed')) return 'checking';
  if (required.some(run => run.conclusion !== 'success')) return 'blocked';
  if (pull.mergeable === null || pull.mergeable_state === 'unknown') return 'checking';
  return pull.mergeable === true && pull.mergeable_state === 'clean' ? 'ready' : 'blocked';
}

function matches(pull: Pull, pr: number, main: string, branch: string, head: string) {
  const sameRepo = (ref: Branch) => ref.repo?.id === repositoryId && ref.repo.full_name === repository;
  return pull.number === pr && sameRepo(pull.base) && sameRepo(pull.head) && pull.base.ref === 'main' &&
    pull.base.sha === main && pull.head.ref === branch && gitId(head) && pull.head.sha === head &&
    pull.auto_merge === null && pull.commits === 1 && pull.changed_files === 1 &&
    pull.state === 'open' && pull.draft === false && pull.merged === false;
}

export async function publishRecord(git: PublishGitHub, item: Entry, fingerprint: string,
  command: Instruction, recheck: () => Promise<void>): Promise<PublishStatus> {
  const main = await git.optionalRef('main');
  check(gitId(main) && (command.action === 'status' || command.main === main), changed, 409);
  // Derived exclusively from public fields. No draft IDs or identities go to GitHub.
  const branch = 'publish/vehicle-' + fingerprint;
  const query = '/pulls?state=all&base=main&head=' + encodeURIComponent('Kaga33:' + branch) + '&per_page=2';
  const [source, pulls] = await Promise.all([git.catalog(main), git.get<{ number: number }[]>(query)]);
  check(Array.isArray(pulls) && pulls.length <= 1, mismatch, 409);
  const pr = pulls[0]?.number;
  if (pr !== undefined) check(positive(pr), mismatch, 409);
  const candidate = resolveCandidate(item, source);
  if (candidate === null) {
    check(command.action === 'status', '主线已有这份变更，请刷新进度核对官网。', 409);
    return { main, pr, state: await publishedOnSite(item) ? 'live' : 'deploying' };
  }
  if (!pr) {
    check(command.action !== 'publish', changed, 409);
    const base = await sourceCheck(git, main, source, item);
    if (command.action === 'status') return { main, state: 'review' };
    return prepare(git, main, branch, base, candidate, recheck);
  }
  const pull = await git.get<Pull>('/pulls/' + pr);
  const head = pull.head.sha;
  if (!matches(pull, pr, main, branch, head)) {
    check(command.action === 'status', mismatch, 409);
    return { main, pr, state: 'blocked' };
  }
  if (command.action === 'publish') check(pr === command.pr && head === command.head, changed, 409);
  // For a manual release use the most recent checks *after* reading the trees.
  const state = command.action === 'publish' ? 'ready' : await checks(git, pull);
  if (state !== 'ready') {
    check(command.action !== 'publish', '必需检查尚未通过，请重新核对。', 409);
    return { main, pr, head, state };
  }
  const base = await sourceCheck(git, main, source, item);
  await verifyHead(git, main, base, head, candidate);
  if (command.action !== 'publish') return { main, pr, head, state };
  // The only path to a merge is a separate, foreground owner action on a previously
  // displayed green SHA. No callbacks, timers, CI events or retries can call it.
  const latest = await git.get<Pull>('/pulls/' + pr);
  check(matches(latest, pr, main, branch, head) && await checks(git, latest) === 'ready', changed, 409);
  await ensureCurrent(git, main, recheck);
  const merged = await git.manualMerge(pr, head);
  return { main: merged, pr, head, state: 'deploying' };
}
