/**
 * Fail-closed workbench activation switches and route detection.
 * Defaults to OFF so the public static catalog experience and main bundle stay unaffected.
 */

interface ViteImportMetaEnv {
  VITE_WORKBENCH_ENABLED?: string | boolean;
  VITE_WORKBENCH_API_BASE?: string;
}

function readMetaEnv(): ViteImportMetaEnv {
  return (import.meta as unknown as { env?: ViteImportMetaEnv }).env ?? {};
}

export function isWorkbenchFeatureEnabled(flagValue?: string | boolean | null): boolean {
  if (flagValue !== undefined) {
    return flagValue === true || flagValue === 'true';
  }
  const envFlag = readMetaEnv().VITE_WORKBENCH_ENABLED;
  return envFlag === 'true' || envFlag === true;
}

export function isWorkbenchRoute(pathname?: string): boolean {
  const path =
    pathname !== undefined
      ? pathname
      : typeof window !== 'undefined'
        ? window.location.pathname
        : '/';
  return path === '/workbench' || path.startsWith('/workbench/');
}

export function getWorkbenchApiBase(override?: string): string {
  const raw = override !== undefined ? override : readMetaEnv().VITE_WORKBENCH_API_BASE;
  if (!raw || typeof raw !== 'string') return '';
  return raw.replace(/\/+$/, '');
}
