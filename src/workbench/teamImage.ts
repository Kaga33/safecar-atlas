import { check } from './teamSession';
import { maxBytes, validateFile, type FileRow } from './teamGallery';

// JPEG previews come from the browser's canvas, never from the original File bytes.
// Only baseline 8-bit JPEG is allowed. Strip optional APP/COM blocks in the
// browser. Reject them in the worker, along with multiple frames and trailers.
export function jpeg(bytes: Uint8Array, strip = false) {
  const error = '图片格式不符合要求，请重选清晰的 JPG、PNG 或 WebP 静态图';
  check(bytes.length >= 64 && bytes.length <= (strip ? maxBytes+65536 : maxBytes) &&
    bytes[0] === 255 && bytes[1] === 216, error);
  const parts: Uint8Array[] = [bytes.subarray(0,2)];
  let pos = 2, width = 0, height = 0, tables = 0, huffman = 0, scans = 0;
  while (pos+4 < bytes.length && !scans) {
    const marker = bytes[pos+1], size = bytes[pos+2]*256 + bytes[pos+3];
    const end = pos+2+size;
    check(bytes[pos] === 255 && size >= 2 && end < bytes.length, error);
    if ((marker >= 224 && marker <= 239) || marker === 254) {
      check(strip,error);
      pos = end;
      continue;
    }
    if (marker === 192) {
      check(!width && size === 17 && bytes[pos+4] === 8 && bytes[pos+9] === 3, error);
      height = bytes[pos+5]*256 + bytes[pos+6];
      width = bytes[pos+7]*256 + bytes[pos+8];
      check(width >= 16 && height >= 16 && width <= 2048 && height <= 2048, '图片宽高须在 16 至 2048 像素内');
    } else if (marker === 219) tables++;
    else if (marker === 196) huffman++;
    else if (marker === 218) {
      check(tables && huffman && width && size === 12 && bytes[pos+4] === 3, error);
      scans++;
    } else check(marker === 221 && size === 4, error);
    parts.push(bytes.subarray(pos,end));
    pos = end;
  }
  check(scans && pos+2 < bytes.length && bytes.at(-2) === 255 && bytes.at(-1) === 217, error);
  for (let i=pos; i<bytes.length-2; i++) {
    if (bytes[i] !== 255) continue;
    const next = bytes[++i];
    check(next === 0 || (next >= 208 && next <= 215),error);
  }
  if (!strip) return { width, height, bytes };
  parts.push(bytes.subarray(pos));
  const clean = new Uint8Array(parts.reduce((n,p) => n+p.length,0));
  let start = 0;
  for (const p of parts) { clean.set(p,start); start+=p.length; }
  return { width, height, bytes: clean };
}

export function toBase64(bytes: Uint8Array) {
  let binary = '';
  for (let i = 0; i < bytes.length; i+=8192)
    binary += String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(binary);
}

export function fromBase64(content: string) {
  const binary = atob(content), data = new Uint8Array(binary.length);
  for (let i=0; i<binary.length; i++) data[i] = binary.charCodeAt(i);
  return data;
}

export async function imageHash(data: Uint8Array<ArrayBuffer>) {
  const sha = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(sha), b => b.toString(16).padStart(2,'0')).join('');
}

// Compare the exact encoded prefix, including base64 padding, before resuming.
export const prefixDigest = (content:string) => imageHash(new TextEncoder().encode(content));

export async function confirmedJpeg(file: unknown) {
  validateFile(file);
  const data = fromBase64(file.content);
  const parsed = jpeg(data);
  check(parsed.width === file.width && parsed.height === file.height && file.sha === await imageHash(data),
    '图片校验失败，请重新读取');
  return data;
}

export async function fetchPhoto(api: import('./teamSession').RequestTeam, draft: string, id: string) {
  const file = await api<FileRow>('drafts?photo=' + id + '&draft=' + draft);
  const bytes = await confirmedJpeg(file);
  check(file.photo === id, '图片不匹配，请重新读取');
  return { file, bytes };
}
