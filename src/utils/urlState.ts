const COMPARE_STORAGE_KEY = 'safecar_atlas_compare_ids_v1';

export interface ParsedUrlState {
  carId: string | null;
  compareIds: string[];
  compareOpen: boolean;
}

/** 从当前 URL 查询参数恢复直达详情或 PK 对比状态 */
export function parseUrlState(validIds: Set<string>): ParsedUrlState {
  if (typeof window === 'undefined') {
    return { carId: null, compareIds: [], compareOpen: false };
  }
  const params = new URLSearchParams(window.location.search);
  const rawCar = params.get('car');
  const carId = rawCar && validIds.has(rawCar) ? rawCar : null;

  const rawCompare = params.get('compare');
  const compareIds: string[] = [];
  if (rawCompare) {
    for (const part of rawCompare.split(',')) {
      const id = part.trim();
      if (id && validIds.has(id) && !compareIds.includes(id)) {
        compareIds.push(id);
        if (compareIds.length >= 3) break;
      }
    }
  }

  return {
    carId,
    compareIds,
    compareOpen: !carId && compareIds.length >= 2,
  };
}

/** Remove unavailable cars from old bookmarks without adding a step to Back. */
export function pruneCatalogUrl(validIds: Set<string>): void {
  if (typeof window === 'undefined') return;
  const url = new URL(window.location.href);
  const params = url.searchParams;
  const invalidCar = params.getAll('car').some(id => !validIds.has(id));
  const invalidCompare = params.getAll('compare').some(value =>
    value.split(',').some(id => !validIds.has(id.trim())));
  if (!invalidCar && !invalidCompare) return;
  const { carId, compareIds } = parseUrlState(validIds);
  if (invalidCar) {
    if (carId) params.set('car', carId);
    else params.delete('car');
  }
  if (invalidCompare) {
    if (compareIds.length) params.set('compare', compareIds.join(','));
    else params.delete('compare');
  }
  try {
    window.history.replaceState(window.history.state, '', url.href);
  } catch { /* Some embedded browsers deny history updates. The selection is already filtered. */ }
}

/** 从 localStorage 读取已选对比车单 */
export function loadSavedCompareIds(validIds: Set<string>): string[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(COMPARE_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const result: string[] = [];
    for (const item of parsed) {
      if (typeof item === 'string' && validIds.has(item) && !result.includes(item)) {
        result.push(item);
        if (result.length >= 3) break;
      }
    }
    return result;
  } catch {
    return [];
  }
}

/** 持久化已选对比车单至 localStorage */
export function saveCompareIds(ids: string[]): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(COMPARE_STORAGE_KEY, JSON.stringify(ids.slice(0, 3)));
  } catch {
    // 忽略无痕模式或存储受限错误
  }
}

/** 计算与当前浮层对应的相对路径 */
export function buildRelativeUrl(state: {
  carId: string | null;
  compareIds: string[];
  compareOpen: boolean;
}): string {
  if (typeof window === 'undefined') return '/';
  const url = new URL(window.location.href);
  url.searchParams.delete('car');
  url.searchParams.delete('compare');

  if (state.carId) {
    url.searchParams.set('car', state.carId);
  } else if (state.compareOpen && state.compareIds.length >= 2) {
    url.searchParams.set('compare', state.compareIds.join(','));
  }

  return `${url.pathname}${url.search}${url.hash}`;
}

/** 推入或替换浏览器历史栈，支持微信/浏览器返回键关闭浮层 */
export function writeUrlState(
  state: {
    carId: string | null;
    compareIds: string[];
    compareOpen: boolean;
  },
  mode: 'push' | 'replace',
): boolean {
  if (typeof window === 'undefined') return false;
  const nextRelative = buildRelativeUrl(state);
  const current = () => window.location.pathname + window.location.search + window.location.hash;
  if (nextRelative === current()) return false;
  try {
    if (mode === 'push') {
      window.history.pushState({ safecarOverlay: true }, '', nextRelative);
    } else {
      window.history.replaceState(null, '', nextRelative);
    }
    // Some embedded browsers silently ignore writes. Never pop an entry we did not add.
    return current() === nextRelative;
  } catch {
    return false;
  }
}

/** 生成完整可转发的直达链接 */
export function buildShareUrl(params: {
  carId?: string;
  compareIds?: string[];
}): string {
  if (typeof window === 'undefined') return '';
  const url = new URL(window.location.origin + window.location.pathname);
  if (params.carId) {
    url.searchParams.set('car', params.carId);
  } else if (params.compareIds && params.compareIds.length >= 2) {
    url.searchParams.set('compare', params.compareIds.join(','));
  }
  return url.toString();
}

/** 兼容微信 WebView / 本地 HTTP 的剪贴板复制函数 */
export async function copyToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // 降级走 textarea 方案
  }
  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    textarea.style.pointerEvents = 'none';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}
