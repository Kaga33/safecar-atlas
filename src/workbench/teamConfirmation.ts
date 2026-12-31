import { check, isId, record, type Entry, type Payload } from './teamContract';
import { validHash } from './teamGallery';

export const origins = { owner: '站长请你确认', ai: 'AI 复核建议', rule: '资料对照提示' };
export const answers = {
  keep: '确认无误，保留原意见', add: '补充依据或图片', revise: '接受建议，提出修订',
  comment: '有其他说明', later: '暂时无法确认',
};
export const decisions = { retain: '保留原意见', review: '转交专项核对', corrected: '已另行更正' };
export type Prompt = {
  id: string; draft: string; rev: number; title: string; name: string; available: number;
  origin: keyof typeof origins; topic: string; question: string; evidence: string; asked: number;
  deferred: number | null; answer: Exclude<keyof typeof answers, 'later'> | null; note: string;
  answered: number | null; sha: string | null; decision: keyof typeof decisions | null; closed: number | null;
};
export type Inbox = { items: Prompt[]; more: boolean; waiting: number; returned: number; deferred: number };
const confirmationKinds = ['edit_car', 'new_car'];
export function canAsk(item: Entry) {
  return confirmationKinds.includes(item.kind) && item.status === 'accepted' && item.author !== 'owner' &&
    !!item.authorActive && !!item.independentlyAccepted && Number.isSafeInteger(item.authorGeneration);
}

// Automatic prompts compare only claims that the author submitted together.
// Never infer an omission from missing factory documents or an older catalog.
export function conflictPrompts(payload: Payload) {
  const prompts: {topic:string; question:string}[] = [];
  const f = payload.fields;
  const airbags = f['hardware.airbags.note'];
  if (f['hardware.airbags.rearSide'] === true && typeof airbags === 'string' &&
      /(?:^|[。；，\n])\s*全系(?:均)?(?:无|没有|不配备|未配备)后排侧气囊(?:[。；，\n]|$)/.test(airbags)) {
    prompts.push({ topic: 'hardware.airbags.rearSide',
      question: '稿件勾选了后排侧气囊，气囊说明又写了全系未配备。两处是否分别指向不同的年款或版本？如实车已经确认，可直接保留原意见。' });
  }
  if (f['hardware.activeSafety.aebStandard'] === true &&
      Object.entries(f).some(([key, value]) =>
        (key.startsWith('groupAdvice.') || key === 'dataSourceNote') && typeof value === 'string' &&
        /(?:^|[。；，\n])\s*(?:仅|只有)(?:高配|顶配)(?:车型|版本)?才?(?:配备|标配|有|配有)\s*(?:AEB|自动紧急制动)(?:[。；，\n]|$)/i.test(value))) {
    prompts.push({ topic: 'hardware.activeSafety.aebStandard',
      question: '稿件勾选了标配自动紧急制动，文字同时提到仅高配或顶配配备。两处说的是同一组年款和版本吗？确认原判断即可，也可补充适用范围。' });
  }
  return prompts;
}

const natural = (v: unknown) => Number.isSafeInteger(v) && Number(v) >= 0;
const stamp = (v: unknown, min = 1) => natural(v) && Number(v) >= min;
const valid = (s: unknown, n: number, required = false) => typeof s === 'string' &&
  s.length <= n && (!required || !!s.trim()) && !/[\x00-\x09\x0b-\x1f\x7f\ud800-\udfff]/u.test(s);
const invalid = '确认记录不完整，请刷新核对。';

export function checkPrompt(p: Prompt, id?: string) {
  check(record(p) && isId(p.id) && (!id || id === p.id) && isId(p.draft) && stamp(p.rev) &&
    valid(p.title, 240, true) && valid(p.name, 24, true) && [0,1].includes(p.available) &&
    typeof p.origin === 'string' && Object.hasOwn(origins,p.origin) && valid(p.topic,128,true) &&
    valid(p.question,600,true) && valid(p.evidence,360) && valid(p.note,800) && stamp(p.asked) &&
    (p.deferred === null || stamp(p.deferred,p.asked)) &&
    (p.answer === null ? p.answered === null && p.note === '' && p.sha === null :
      typeof p.answer === 'string' && Object.hasOwn(answers,p.answer) && (p.answer as string) !== 'later' &&
      stamp(p.answered,p.deferred ?? p.asked) && (p.answer === 'keep' || !!p.note.trim() || p.sha !== null)) &&
    (p.sha === null || (p.answer === 'add' && validHash(p.sha))) &&
    (p.decision === null ? p.closed === null : typeof p.decision === 'string' &&
      Object.hasOwn(decisions,p.decision) && p.answered !== null && stamp(p.closed,p.answered)) &&
    (p.answer !== 'keep' || p.decision === 'retain'),invalid,503);
}
export function checkInbox(v: Inbox) {
  check(record(v) && natural(v.waiting) && natural(v.returned) && natural(v.deferred) &&
    typeof v.more === 'boolean' && Array.isArray(v.items) && v.items.length <= 20 &&
    (!v.more || v.items.length === 20),invalid,503);
  for (const p of v.items) checkPrompt(p);
  check(new Set(v.items.map(p=>p.id)).size === v.items.length,invalid,503);
}
