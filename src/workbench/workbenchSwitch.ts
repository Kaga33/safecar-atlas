/// <reference types="vite/client" />

/**
 * Fail-closed workbench activation switches and route detection.
 * Defaults to OFF so the public static catalog experience and main bundle stay unaffected.
 */

// A literal import.meta.env access lets Vite remove the disabled dynamic import.
export const WORKBENCH_ENABLED = import.meta.env.VITE_WORKBENCH_ENABLED === 'true';

export function isWorkbenchFeatureEnabled(flagValue?: string | boolean | null): boolean {
  if (flagValue !== undefined) {
    return flagValue === true || flagValue === 'true';
  }
  return WORKBENCH_ENABLED;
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
  const raw = override !== undefined ? override : import.meta.env.VITE_WORKBENCH_API_BASE;
  if (!raw || typeof raw !== 'string') return '';
  return raw.replace(/\/+$/, '');
}
