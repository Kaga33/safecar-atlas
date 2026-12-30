import type { CarModel } from '../types/car';
import { validVersionSources, type VersionMapping } from '../workbench/versionContract';
import rules from '../../scripts/shared_rules.json';
import { versionDirectory } from './versionRelease';

type Manifest = { sha256: string; size: number };
declare const __ATLAS_VERSIONS__: Manifest | null;

// Builds with no snapshot (including isolated tests without the Vite config) make no request.
export const publicManifest = typeof __ATLAS_VERSIONS__ === 'undefined' ? null : __ATLAS_VERSIONS__;
export type PublicVersions =
  | { status: 'loading' | 'unavailable' }
  | { status: 'ready'; directory: ReturnType<typeof versionDirectory> };

async function verifiedDirectory(cars: CarModel[], manifest: Manifest, signal: AbortSignal) {
  const { sha256, size } = manifest;
  if (!/^[0-9a-f]{64}$/.test(sha256) || !Number.isSafeInteger(size) || size < 1 || size > 4194304)
    throw new Error('Invalid version manifest');
  const response = await fetch('/assets/versions-' + sha256 + '.json', {
    signal, credentials: 'omit', redirect: 'error', mode: 'same-origin',
  });
  if (!response.ok || !response.body) throw new Error('Version resource unavailable');
  // Limit decoded bytes even for compressed responses or an HTML history fallback.
  const reader = response.body.getReader();
  const bytes = new Uint8Array(size);
  let offset = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (value.length > size - offset) throw new Error('Oversized version resource');
    bytes.set(value, offset);
    offset += value.length;
  }
  if (offset !== size) throw new Error('Incomplete version resource');
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (Array.from(digest, b => b.toString(16).padStart(2, '0')).join('') !== sha256)
    throw new Error('Version digest mismatch');

  // Only the exact bytes checked by the Python build contract can reach the renderer.
  const data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  if (data?.schema !== 'SafeCarVersionCatalogV1' || !Array.isArray(data.mappings) || !data.mappings.length)
    throw new Error('Unexpected version format');
  const hosts = [...rules.agencySourceHosts, ...rules.officialEvidenceHosts, ...rules.mediaSourceHosts];
  const mappings = data.mappings.map(({ revision: _revision, ...identity }: VersionMapping & { revision: number }) => {
    if (!validVersionSources(identity.sourceIds, hosts) || identity.sourceIds.length !== 1)
      throw new Error('Invalid version source');
    return identity;
  });
  return versionDirectory(cars, mappings);
}

// Do not expose partial rows or reuse an earlier snapshot after a failed request.
export async function loadPublicVersions(cars: CarModel[], manifest: Manifest, signal: AbortSignal): Promise<PublicVersions> {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (signal.aborted) return { status: 'unavailable' };
  signal.addEventListener('abort', cancel, { once: true });
  const timer = setTimeout(cancel, 5000);
  try {
    const directory = await verifiedDirectory(cars, manifest, controller.signal);
    if (!controller.signal.aborted) return { status: 'ready', directory };
  } catch {
    // All failures use the original catalog. Never query a workbench or an alternate URL.
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', cancel);
    cancel();
  }
  return { status: 'unavailable' };
}
