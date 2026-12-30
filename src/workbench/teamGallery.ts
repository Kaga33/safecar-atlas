import { EVIDENCE_CATEGORY_LABELS, type CarModel, type EvidenceImage, type EvidenceImageCategory } from '../types/car';
import { evidencePhoto } from '../utils/fieldEvidence';
import { check, record, teamBase } from './teamSession';
import type { CarDraftModel } from './types';

export type GalleryProposal = {
  usage: 'proof' | 'gallery';
  category: EvidenceImageCategory;
  caption: string;
  source: string;
  // One of the two paths. An index always refers to an existing, immutable URL.
  index?: number;
  photo?: string;
};
export type FileRow = { photo: string; sha: string; width: number; height: number; content: string };
export type PendingUpload = { photo: string; parts: number; updated: number; stamp: string; hasGap?: true };
export type SurveyImage = { position: number; caption: string; sha: string; width: number; height: number; preview: string };

export const maxPhotos = 12;
export const maxBytes = 368640;
export const pieceLength = 30720;
export const maxParts = maxBytes * 4 / 3 / pieceLength;
export const maxStagedParts = 96;
export const stagingLifetimeSeconds = 24 * 60 * 60;
export function validUploadStamp(s: unknown, parts: number): s is string {
  if(typeof s !== 'string' || s.length > maxParts * 20)return false;
  if(parts===0)return s==='';
  const ids=s.split(',');
  return ids.length===parts && ids.every(id=>/^[1-9][0-9]{0,18}$/.test(id));
}
export type UploadProgress = {
  draft:string; rev:number; base:string; photo:string; parts:number; stamp:string; digest:string;
};
export const categoryOptions = Object.entries(EVIDENCE_CATEGORY_LABELS);
export const isPhotoId = (x: unknown): x is string =>
  typeof x === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(x);
export const validHash = (v: unknown): v is string => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v);
export const galleryKey = (i: number) => 'image.' + i;
export const galleryTitle = (image: GalleryProposal) => (image.usage === 'proof' ? '仅供核对' :
  image.index === undefined ? '新增资料图' : '修改图文') + ' · ' + EVIDENCE_CATEGORY_LABELS[image.category];

export function publicImages(car: CarDraftModel) {
  // evidencePhoto checks only the immutable ID and path, never draft safety data.
  return (car.evidenceImages ?? []).filter(i => evidencePhoto(car as CarModel, i.url));
}

export function captionValid(value: unknown, limit: number): value is string {
  return typeof value === 'string' && value === value.trim() && !!value && value.length <= limit &&
    !/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]|[@＠]|(?:\d[ -]*){11}|https?:|www\.|[a-z]:[\\/]|[\\/]{2}/i.test(value);
}

export function validateImages(raw: unknown, original: EvidenceImage[], carEdit: boolean): GalleryProposal[] | undefined {
  if (raw === undefined) return;
  const err = '请核对图片、用途、分类、图注及公开来源，勿包含个人信息或网址';
  check(Array.isArray(raw) && raw.length >= 1 && raw.length <= maxPhotos, '每单最多处理 ' + maxPhotos + ' 张图片');
  const used = new Set<string | number>();
  return raw.map((row): GalleryProposal => {
    check(record(row) && Object.keys(row).every(k => ['usage','photo','index','caption','source','category'].includes(k)) &&
      (row.usage === 'proof' || (row.usage === 'gallery' && carEdit)) &&
      typeof row.category === 'string' && Object.hasOwn(EVIDENCE_CATEGORY_LABELS,row.category) &&
      captionValid(row.caption,180) && typeof row.source === 'string', err);
    const category = row.category as EvidenceImageCategory;
    const meta = { usage: row.usage as GalleryProposal['usage'], category, caption: row.caption, source: row.source };
    if (Object.hasOwn(row,'index')) {
      const i = row.index;
      check(typeof i === 'number' && Number.isSafeInteger(i) && i>=0 && i<original.length &&
        !used.has(i) && row.usage === 'gallery' && !Object.hasOwn(row,'photo'),err);
      const before = original[i];
      check(meta.source === (before.source ?? ''), '已有图片保留原来源与署名');
      check(meta.caption !== before.caption || meta.category !== before.category,
        '图文未改动，请保留原图');
      used.add(i);
      return { ...meta, index: i };
    }
    check(isPhotoId(row.photo) && !used.has(row.photo) && captionValid(row.source,90),err);
    used.add(row.photo);
    return { ...meta, photo: row.photo };
  });
}

export function validateFile(value: unknown): asserts value is FileRow {
  check(record(value) && isPhotoId(value.photo) && validHash(value.sha) &&
    Number.isSafeInteger(value.width) && Number.isSafeInteger(value.height) &&
    typeof value.content === 'string' && value.content.length <= 4*maxBytes/3,
    '图片回复不完整，请重新获取');
}

export function galleryPackage(kind: string, target: string, images: GalleryProposal[], originals: EvidenceImage[], files: FileRow[]) {
  const selected = images.filter(i => i.usage === 'gallery');
  check((kind === 'edit_car' || kind === 'new_car') && selected.length && !!teamBase,'没有可供复核的资料图');
  const clean = validateImages(selected, originals, true)!;
  return {
    schema: 'SafeCarGalleryReviewV1', catalogSha256: teamBase, kind, target,
    proposals: clean.map(row => {
      const {category,caption,source} = row;
      if (row.index !== undefined) return {category,caption,source, original: originals[row.index].url};
      const file = files.find(f => f.photo === row.photo);
      validateFile(file);
      return {category,caption,source, jpeg: file.content, sha256: file.sha};
    }),
  };
}
