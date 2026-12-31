import {
  check, isId, nextStatus, record, teamBase, validatePayload,
  type Action, type Entry, type Identity, type Kind, type Revision,
} from './teamContract';
import type { RequestTeam } from './teamSession';
import { fromBase64, imageHash, jpeg } from './teamImage';
import { checkBoard, validPicks, type Opinion, type Pick, type SurveyBoard } from './teamSurvey';
import type { FileRow } from './teamGallery';

type Detail = { item: Entry; history: Revision[] };
export type Mode = 'admin' | 'preview' | 'edit';

function editorBoard(value: SurveyBoard, own: Map<number,Opinion>) {
  checkBoard(value);
  for (const c of value.cases) {
    delete c.history;
    for (const row of c.related) delete row.sameSource;
    for (const s of [c.final,c.returned]) {
      if (s) { s.name = '站长'; s.note = ''; s.basedOn = 0; delete s.sameSource; }
    }
    const opinion = own.get(c.number);
    c.suggestions = opinion && !c.final ? [opinion] : [];
    if (opinion) c.rev = Math.max(opinion.rev,c.rev);
  }
  return value;
}

// The actual role and the authenticated session never change. Only the owner
// can deliberately send a real editor action. Preview uses GETs and memory.
export function editorMode(me: Identity, api: RequestTeam, preview: boolean) {
  check(me.user.role === 'admin','仅站长可切换编辑视角',403);
  const actor = preview ? 'preview' : me.user.id;
  const editor: Identity = { ...me, user: { ...me.user,id:actor,role:'contributor' } };
  const saved = new Map<string,Detail>();
  const uploads = new Map<string,string[]>();
  const files = new Map<string,FileRow>();
  const votes = new Map<number,Opinion>();
  const reader: RequestTeam = async <T>(path: string,body?: unknown) => {
    check(path === 'drafts' || path.startsWith('drafts?'),'此操作不可用',403);
    if (body === undefined) {
      const qs = new URLSearchParams(path.split('?')[1]);
      check(!qs.has('confirm'), '请返回站长视角查看确认记录。',403);
      const photo = qs.get('photo');
      const id = qs.get('id');
      if (preview && photo && files.has(photo)) return structuredClone(files.get(photo)) as T;
      if (preview && id && saved.has(id)) return structuredClone(saved.get(id)) as T;
      const v = structuredClone(await api<T>(path));
      if (!record(v)) return v;
      // A simulated queue must never be mistaken for a live inventory.
      if (preview) delete v.roundup;
      if (record(v.item)) {
        delete v.item.authorGeneration;
        delete v.item.independentlyAccepted;
        delete v.item.canRecord;
        delete v.item.peerReview;
        delete v.item.peerTakeover;
      }
      if (Array.isArray(v.items)) for (const row of v.items) if (record(row)) delete row.batch;
      if (qs.has('survey')) editorBoard(v as unknown as SurveyBoard, votes);
      if (v.surveys) editorBoard(v.surveys as SurveyBoard, votes);
      if (preview && Array.isArray(v.items)) {
        const filter = qs.get('filter');
        if (filter === 'mine') { v.items.length = 0; Reflect.set(v,'more',false); }
        if ((filter==='all' || filter==='mine') && Number(qs.get('offset'))===0)
          for (const d of saved.values()) v.items.unshift(structuredClone(d.item));
      }
      return v;
    }
    check(path==='drafts' && record(body),'编辑请求无效');
    check(!Object.hasOwn(body, 'confirmation'), '请返回站长视角查看确认记录。',403);
    if (!preview) {
      check(!body.survey, '站长请返回审核视角处理问卷。体验模式可演练初审。');
      return api<T>(path,{...body,ownerEdit:true});
    }
    if (record(body.upload)) {
      const u=body.upload;
      check(isId(u.photo) && isId(u.draft) && saved.has(u.draft) && typeof u.part==='number' &&
        typeof u.count==='number' && typeof u.chunk==='string','体验稿件未保存');
      const parts=uploads.get(u.photo) ?? [];
      parts[u.part]=u.chunk;
      uploads.set(u.photo,parts);
      if (u.part!==u.count-1) return {photo:u.photo,part:u.part} as T;
      const content=parts.join(''), bytes=fromBase64(content);
      const { width,height }=jpeg(bytes);
      const ready={photo:u.photo,sha:await imageHash(bytes),width,height};
      files.set(u.photo,{...ready,content});
      uploads.delete(u.photo);
      return {ready} as T;
    }
    if (record(body.survey)) {
      const s=body.survey;
      const board=await reader<SurveyBoard>('drafts?survey=board');
      const c=board.cases.find(row=>row.number===s.number);
      check(c && !c.final && !c.frozen && c.context===s.context && s.rev===c.rev &&
        (s.action==='suggest_yes' || s.action==='suggest_no') && validPicks(c.brief,s.picks),
        '资料已变化，请刷新问卷');
      const o: Opinion={ name:'我',rev:c.rev+1,action:s.action,picks:s.picks as Pick[],
        note:String(s.note),basedOn:0,updated:Math.floor(Date.now()/1000),stale:false };
      votes.set(c.number,o);
      return { ...editorBoard(board,votes), receipt:{ number:c.number,rev:o.rev,action:o.action,operation:s.operation } } as T;
    }
    const {id,rev,action}=body;
    check(isId(id) && typeof action==='string' && body.base===teamBase, '体验申请无效');
    const previous=saved.get(id);
    check(previous ? previous.item.rev===rev : rev===0 && action==='save','体验稿件有变化，请返回列表');
    const kind=previous?.item.kind ?? body.kind as Kind;
    const target=previous?.item.target ?? String(body.target);
    const status=previous ? nextStatus(previous.item.status,action as Action,true,false) : 'draft';
    const payload=validatePayload(kind,target,action==='save' ? body.payload : previous?.item.payload,status==='submitted');
    const row={ rev:Number(rev)+1,updated:Math.floor(Date.now()/1000),name:editor.user.name,reason:'' };
    const detail: Detail={
      item:{ ...row,id,base:teamBase,author:actor,authorActive:1,kind,target,status,title:payload.title,payload },
      history:[{...row,action:action as Action},...(previous?.history ?? [])].slice(0,80),
    };
    saved.set(id,detail);
    return structuredClone(detail) as T;
  };
  return { me:editor, api:reader };
}
