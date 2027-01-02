import { isActiveCar } from '../utils/catalogVisibility';
import { catalog, validEditValue, isId, record, teamBase, valueAt, type Entry } from './teamContract';
import { categoryOptions, galleryKey, galleryTextIssue, isPhotoId, maxPhotos, publicImages, validHash, type GalleryProposal } from './teamGallery';

export type Decision = 'same' | 'edited' | 'scope' | 'held' | 'proof';
export type ReceiptMark = { key: string; decision: Decision; publishedIndex?: number };
export type ReceiptNotes = { marks: ReceiptMark[]; recordedAt: number };

export const decisionText: Record<Decision, string> = {
  same: '按原稿收录', edited: '调整表述后收录', scope: '只收录有依据的部分',
  held: '本次未收录', proof: '仅供核对',
};
const narrative = new Set([
  'price.note', 'dataSourceNote', 'hardware.airbags.note', 'groupAdvice.oneLiner',
  'groupAdvice.recommendedTrim', 'hardware.bodyStructure.frontBumperMaterial',
]);

export function targetCar(item: Entry) {
  return catalog.find(car => car.id === item.target && isActiveCar(car));
}

// Historical records must not be materialized against the new catalog. Only
// compare the recorded proposal and the current public value with the same ID.
export function canCompare(item: Entry): boolean {
  const car = targetCar(item);
  if (item.kind !== 'edit_car' || item.status !== 'accepted' || item.imagesRestricted ||
      !isId(item.id) || !validHash(teamBase) || !validHash(item.base) || item.base === teamBase ||
      !Number.isSafeInteger(item.rev) || item.rev < 1 || !car ||
      !record(item.payload?.fields)) return false;
  const fields = Object.keys(item.payload.fields);
  const pictures = item.payload.images;
  if (pictures !== undefined) {
    if (!Array.isArray(pictures) || !pictures.length || pictures.length > maxPhotos) return false;
    const seen = new Set<string | number>();
    for (const p of pictures) {
      if (!record(p) || (p.usage !== 'gallery' && p.usage !== 'proof') ||
          Object.keys(p).some(k => !['usage','category','caption','source','index','photo'].includes(k)) ||
          !categoryOptions.some(([key]) => key === p.category) || galleryTextIssue(p.caption,'caption') ||
          typeof p.source !== 'string' || (p.source && galleryTextIssue(p.source,'source'))) return false;
      if (p.index !== undefined) {
        if (p.usage !== 'gallery' || p.photo !== undefined || !Number.isSafeInteger(p.index) ||
            p.index < 0 || seen.has(p.index)) return false;
        seen.add(p.index);
      } else {
        if (!isPhotoId(p.photo) || !p.source || seen.has(p.photo)) return false;
        seen.add(p.photo);
      }
    }
  }
  return !!(fields.length || pictures?.length) &&
    fields.every(key => validEditValue(key, item.payload.fields[key], car));
}

export type Compared = {
  key: string;
  proposed: unknown;
  current: unknown;
  image?: GalleryProposal;
  choices: Decision[];
};

// Unknowns cannot establish publication. A negative hardware value can
// be checked alongside other fields but is not sufficient by itself.
function known(value: unknown) {
  return value != null && value !== 0 &&
    !(typeof value === 'string' && (!value.trim() ||
      /^(?:未知|待核实|待核验|未核实|未记录|未提供|待(?:群友)?补充|unknown|n\/a)(?:$|[（(，。·：:\s])/i.test(value.trim()))) &&
    !(Array.isArray(value) && !value.length);
}
function sameValue(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((v,i) => sameValue(v,b[i]));
  if (record(a) && record(b)) return Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every(key => Object.hasOwn(b,key) && sameValue(a[key],b[key]));
  return a === b;
}
export function comparisonRows(item: Entry): Compared[] {
  if (!canCompare(item)) return [];
  const car = targetCar(item)!;
  const rows: Compared[] = Object.entries(item.payload.fields).map(([key, proposed]) => {
    const current = valueAt(car, key);
    const choices: Decision[] = ['held'];
    if (known(current) && known(proposed)) {
      if (sameValue(current,proposed)) {
        choices.unshift('same');
        if (key === 'hardware.seatbelts.rear.type' && car.hardware?.seatbelts?.rear?.note) choices.splice(1,0,'scope');
      } else if (narrative.has(key) && typeof current === 'string' && typeof proposed === 'string')
        choices.unshift('edited', 'scope');
      // A link already present before the edit can occur on both sides.
      // Never credit an appended link just because an earlier one survived.
      else if (Array.isArray(current) && Array.isArray(proposed) &&
        proposed.every(v => current.some(c => sameValue(c,v)))) choices.unshift('scope');
    }
    return { key, proposed, current, choices };
  });
  item.payload.images?.forEach((image, index) => rows.push({
    key: galleryKey(index), proposed: image.caption, current: undefined, image,
    choices: image.usage === 'proof' ? ['proof'] : ['same', 'edited', 'scope', 'held'],
  }));
  return rows;
}

// No automated decision from matching text. In particular, 0, false, null and
// an absent value are not interchangeable. The owner must map each published
// photo separately. The old index is never an index into the new catalog.
export function validMarks(item: Entry, marks: unknown): marks is ReceiptMark[] {
  const rows = comparisonRows(item);
  if (!rows.length || !Array.isArray(marks) || marks.length !== rows.length) return false;
  const published = publicImages(targetCar(item)!);
  const used = new Set<number>();
  let included = false;
  for (const [i, row] of rows.entries()) {
    const mark: unknown = marks[i];
    if (!record(mark) || mark.key !== row.key || !row.choices.includes(mark.decision as Decision) ||
        Object.keys(mark).some(key => !['key', 'decision', 'publishedIndex'].includes(key))) return false;
    const adopted = mark.decision !== 'held' && mark.decision !== 'proof';
    if (row.image && adopted) {
      const idx = mark.publishedIndex;
      if (typeof idx !== 'number' || !Number.isSafeInteger(idx) || idx < 0 || !published[idx] || used.has(idx)) return false;
      const photo = published[idx];
      if (!row.image.source || photo.source !== row.image.source) return false;
      if (mark.decision === 'same' && (photo.caption !== row.image.caption || photo.category !== row.image.category))
        return false;
      used.add(idx);
    } else if (Object.hasOwn(mark, 'publishedIndex')) return false;
    included ||= adopted && row.proposed !== false;
  }
  return included;
}
