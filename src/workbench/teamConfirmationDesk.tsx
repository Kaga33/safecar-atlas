import { useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from 'react';
import { check, Problem, visibleText, type Entry } from './teamContract';
import type { RequestTeam } from './teamSession';
import { formatBeijingTime, formatDiffValueZh, formatFieldPathZh } from './zhLabels';
import { answers, checkInbox, checkPrompt, decisions, origins, type Inbox, type Prompt } from './teamConfirmation';
import { pieceLength } from './teamGallery';
import { fromBase64, imageHash, jpeg } from './teamImage';
import { Markup, type ReadyImage } from './teamMarkup';

const btn='min-h-11 cursor-pointer rounded-sm border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50';
const primary='min-h-11 cursor-pointer rounded-sm bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50';
const field='mt-1 block min-h-11 w-full min-w-0 rounded-sm border border-slate-400 bg-white px-3 py-2 text-base font-normal';
const panel='min-w-0 space-y-3 rounded-sm border border-slate-300 bg-white p-4 [overflow-wrap:anywhere]';
const note='text-sm leading-relaxed text-slate-600';
const time=(n:number)=>formatBeijingTime(new Date(n*1000).toISOString(),{includeLabel:false});
const label=(t:string)=>t==='@draft'?'整份稿件':t==='@images'?'图片来源与使用范围':formatFieldPathZh(t);
const outcome=(p:Prompt,owner:boolean)=>p.decision ? decisions[p.decision] :
  p.answer ? (owner?'待处理':'已回应') : !p.available ? '原账号已变化' :
  p.deferred ? '稍后确认' : owner ? '等待编辑' : '待我确认';

type View = { api:RequestTeam; admin:boolean; busy:boolean };
export function ConfirmationList({api,admin,busy,open}:View & {open:(p:Prompt)=>void}) {
  const [inbox,setInbox]=useState<Inbox>();
  const [offset,setOffset]=useState(0);
  const [error,setError]=useState(false);
  const [refresh,setRefresh]=useState(0);
  const [expand,setExpand]=useState<boolean>();
  useEffect(()=>{
    let live=true;
    setError(false);
    setInbox(undefined);
    void api<Inbox>('drafts?confirm=inbox&offset='+offset).then(v=>{
      checkInbox(v);
      if (live) setInbox(v);
    }).catch(()=>{if (live) setError(true);});
    return ()=>{live=false;};
  },[api,offset,refresh]);
  const title=admin?'编辑确认记录':'待我确认';
  const count=inbox && (admin?inbox.returned:inbox.waiting);
  // Only actionable questions expand on entry. Reading a past decision is opt-in.
  const actionable=inbox?.items.filter(p=>admin?!!p.answer&&!p.decision:!p.answer&&!p.deferred&&!!p.available) ?? [];
  const compact=expand===undefined && !!count && (inbox?.more || actionable.length>3 || actionable.length!==inbox?.items.length);
  const expanded=expand ?? !!count;
  const rows=compact?actionable.slice(0,3):inbox?.items??[];
  return <section className={panel} aria-label={title}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-bold">{title}{inbox && !admin && ' · '+inbox.waiting}</h2>
      <div className="flex flex-wrap gap-2">
        {inbox && (inbox.items.length>0 || offset>0) && <button className={btn} aria-expanded={expanded}
          onClick={()=>setExpand(!!compact||!expanded)}>{compact?'查看全部':expanded?'收起':'查看记录'}</button>}
        <button className={btn} disabled={busy||(!inbox&&!error)} onClick={()=>{setOffset(0);setRefresh(n=>n+1);}}>刷新确认</button>
      </div>
    </div>
    {error?<p role="alert" className="text-sm text-amber-900">暂时读不到确认记录，请刷新核对。协作列表可继续使用。</p>
      : !inbox?<p className={note}>正在读取确认记录…</p> :
      <>{!(offset||inbox.items.length) ? <p className={note}>{admin
        ? '需要补充依据时，在已采纳的车型稿件中选择「请原编辑确认」。' : '当前没有需要你确认的资料。'}</p> :
        <p className={note}>{admin
          ? '待你处理 '+inbox.returned+' 项 · 等待编辑 '+inbox.waiting+' 项 · 稍后确认 '+inbox.deferred+' 项'
          : '仅你和站长可见。确认不会撤下原稿。'+(inbox.deferred?'还有 '+inbox.deferred+' 项可稍后确认。':'')}</p>}
        {expanded && <>
          {rows.map(p=><button className="block min-h-12 w-full cursor-pointer rounded-sm border border-slate-200 bg-slate-50 p-3 text-left hover:border-blue-500"
            key={p.id} disabled={busy} onClick={()=>open(p)}>
            <span className="flex flex-wrap justify-between gap-1"><strong>{p.title}</strong>
              <span className="text-sm font-semibold text-blue-800">{outcome(p,admin)} ›</span></span>
            <span className={note}>{admin && p.name+' · '}{label(p.topic)}　<span className="inline-block">{time(p.asked)}</span></span>
            <span className="mt-1 block text-sm">{p.question}</span>
          </button>)}
          {!compact&&(offset>0||inbox.more)&&<div className="flex items-center justify-between gap-2">
            <button className={btn} disabled={busy||!offset} onClick={()=>setOffset(offset-20)}>上一页</button>
            <span>第 {1+offset/20} 页</span>
            <button className={btn} disabled={busy||!inbox.more} onClick={()=>setOffset(offset+20)}>下一页</button>
          </div>}
        </>}
      </>}
  </section>;
}

function PrivatePhoto({api,p}:{api:RequestTeam;p:Prompt}) {
  const [show,setShow]=useState(false);
  const [url,setUrl]=useState('');
  const [error,setError]=useState(false);
  useEffect(()=>{
    let live=true,blob='';
    if (show) {
      setError(false);
      void api<{id:string;content:string;sha:string}>('drafts?confirm=image&id='+p.id).then(async v=>{
        check(v.id===p.id && v.sha===p.sha && typeof v.content==='string' && v.content.length<=491520,'核对图不符');
        const bytes=fromBase64(v.content);
        jpeg(bytes);
        check(await imageHash(bytes)===v.sha,'核对图不完整');
        if (live) { blob=URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'}));setUrl(blob); }
      }).catch(()=>{if(live)setError(true);});
    }
    return ()=>{live=false;if(blob)URL.revokeObjectURL(blob);};
  },[show,api,p]);
  return <div className="space-y-2">
    <button className={btn} onClick={()=>{setUrl('');setShow(!show);}}>{show?'收起核对图':'查看随回复补充的核对图'}</button>
    {show && (error?<p role="alert">核对图不可用，请核对图片权限和网络。</p>:
      url?<img src={url} className="max-h-[70vh] max-w-full object-contain" alt="原编辑补充的私有核对图" />:' 正在核对图片…')}
  </div>;
}

export type ConfirmationPage = {source:Entry} | {prompt:Prompt};
type Attempt = {id:string; body:Record<string,unknown>; matches:(p:Prompt)=>boolean; success:string};
export function ConfirmationDesk({api,admin,busy,dirty,back,original,page}:View & {
  dirty:MutableRefObject<boolean>;back:()=>void;original:(id:string)=>void;page:ConfirmationPage;
}) {
  const source='source' in page?page.source:undefined;
  const [p,setPrompt]=useState('prompt' in page?page.prompt:undefined);
  const [question,setQuestion]=useState('');
  const [topic,setTopic]=useState('@draft');
  const [origin,setOrigin]=useState('owner');
  const [evidence,setEvidence]=useState('');
  const [choice,setChoice]=useState<keyof typeof answers>();
  const [memo,setMemo]=useState('');
  const [file,setFile]=useState<{image:File;key:string}>();
  const [picture,setPicture]=useState<ReadyImage>();
  const [checked,setChecked]=useState(false);
  const [images,setImages]=useState(false);
  const [decision,setDecision]=useState('');
  const [waiting,setWaiting]=useState<Attempt>();
  const [saving,setSaving]=useState(false);
  const locked=useRef(false);
  const [error,setError]=useState('');
  const [success,setSuccess]=useState('');
  const sending=busy||saving;
  const canAnswer=!!p && !admin && !p.answer && !!p.available;
  useEffect(()=>{
    let live=true;
    if(canAnswer) void api<{allowed:boolean}>('drafts?gallery=access')
      .then(r=>{if(live)setImages(r?.allowed===true);}).catch(()=>{});
    return ()=>{live=false;};
  },[api,canAnswer]);
  useLayoutEffect(()=>{
    dirty.current=!!(waiting||saving||(!p&&(question||evidence||topic!=='@draft'||origin!=='owner'))||
      (canAnswer&&(choice||memo||file))||decision);
    return ()=>{dirty.current=false;};
  },[waiting,saving,question,evidence,origin,topic,p,canAnswer,choice,memo,file,decision,dirty]);

  async function attempt(a:Attempt,readOnly=false) {
    if (locked.current || busy) return;
    locked.current=true;setSaving(true);setError('');setSuccess('');
    let mayHaveWritten=readOnly;
    try {
      if (!readOnly && picture && a.body.sha) {
        for(let pos=0;pos<picture.content.length;pos+=pieceLength) {
          const part=pos/pieceLength;
          const reply=await api<{id:string;sha:string;part:number}>('drafts',{confirmation:{
            id:a.id,action:'part',checked:true,sha:picture.sha,part,chunk:picture.content.slice(pos,pos+pieceLength)}});
          check(reply?.id===a.id && reply.sha===picture.sha && reply.part===part,'图片分段未确认，请重试。',0);
        }
      }
      mayHaveWritten=true;
      const result=readOnly?await api<Prompt>('drafts?confirm=one&id='+a.id):
        await api<Prompt>('drafts',{confirmation:a.body});
      checkPrompt(result,a.id);
      if(!a.matches(result)) {
        if(readOnly) {
          setWaiting(undefined);
          setError('当前记录与本次操作不一致。请对照原稿和确认记录，未重发。');
          return;
        }
        throw new Problem('未收到匹配的确认记录。',0);
      }
      setPrompt(result);setDecision('');setChoice(undefined);setMemo('');setPicture(undefined);
      setFile(undefined);setChecked(false);setWaiting(undefined);setSuccess(a.success);
    } catch(e) {
      if (readOnly && e instanceof Problem && e.status===404 && a.body.action==='ask') {
        setWaiting(undefined);setError('未查到这项确认，请先核对收件记录。没有重发。');
      } else if(mayHaveWritten && (readOnly||!(e instanceof Problem)||!e.status||e.status===408||e.status>=500)) {
        setWaiting(a);setError('尚未确认操作结果。核对时只读取记录，不会重发。');
      } else setError(e instanceof Error?e.message:'操作未完成，请稍后重试。');
    } finally {locked.current=false;setSaving(false);}
  }

  function ask() {
    if(!source)return;
    const {id:draft,rev,base}=source;
    const id=crypto.randomUUID();
    const body={id,draft,rev,base,generation:source.authorGeneration,topic,origin,action:'ask',question:visibleText(question),evidence:visibleText(evidence)};
    void attempt({id,body,matches:r=>r.draft===draft && r.rev===rev && r.title===source.title &&
      r.origin===origin && r.topic===topic && r.question===body.question && r.evidence===body.evidence,
      success:'已送到原编辑的「待我确认」。'});
  }
  function respond(action:keyof typeof answers) {
    if(!p)return;
    const {id}=p;
    const note=action==='keep'||action==='later'?'':memo.trim();
    const sha=action==='add'?picture?.sha:undefined;
    const body=action==='later'?{id,action}:{id,action,note,...(sha?{sha,checked}:{})};
    void attempt({id,body,matches:r=>same(r,p) && (action==='later' ? !!r.deferred && !r.answer :
        r.answer===action && r.note===note && r.sha===(sha??null)),
      success:action==='keep'?'已保留你的原意见。':action==='later'?'已放到稍后确认。':'答复已交给站长，原稿保持不变。'});
  }
  function settle() {
    if(!p||!decision)return;
    const {id,answered}=p;
    void attempt({id,body:{id,action:'close',decision,answered},matches:r=>same(r,p) &&
      r.answered===answered && r.answer===p.answer && r.note===p.note && r.sha===p.sha && r.decision===decision,
      success:'已记录处理结果，未改动正式车档。'});
  }
  const feedback=<>
    {error&&<p role="alert" className="bg-amber-50 p-3 text-sm text-amber-900">{error}</p>}
    {waiting&&<button className={btn} disabled={sending} onClick={()=>void attempt(waiting,true)}>核对确认结果</button>}
  </>;
  return <section className={panel} aria-busy={sending}>
    <div className="flex flex-wrap justify-between gap-2">
      <button className={btn} disabled={sending} onClick={back}>← 返回工作台</button>
      {p && <button className={btn} disabled={sending} onClick={()=>original(p.draft)}>查看已采纳原稿</button>}
    </div>
    {success && <p role="status" className="bg-blue-50 p-3 text-blue-900">{success}</p>}
    {!p && source && admin && <>
      <h2 className="text-xl font-bold">请原编辑确认</h2>
      <p>{source.title} · 第 {source.rev} 次修订</p>
      <p className={note}>仅发给原编辑「{source.name}」。有具体疑点再询问。缺少官网说明时，优先尊重实车记录。</p>
      <fieldset disabled={sending||!!waiting} className="min-w-0 space-y-4">
        <label className="block font-semibold">需要确认的内容
          <select className={field} value={topic} onChange={e=>setTopic(e.target.value)}>
            <option value="@draft">整份稿件</option>
            {Object.keys(source.payload.fields).map(k=><option key={k} value={k}>{label(k)}</option>)}
            {!!source.payload.images?.length&&<option value="@images">图片来源与使用范围</option>}
          </select>
        </label>
        {!topic.startsWith('@')&&<p className="whitespace-pre-wrap rounded bg-slate-50 p-3 text-sm">
          原稿填写　{formatDiffValueZh(source.payload.fields[topic],topic)}</p>}
        <label className="block font-semibold">意见来源
          <select className={field} value={origin} onChange={e=>setOrigin(e.target.value)}>
            <option value="owner">站长提问</option><option value="ai">AI 复核建议</option>
          </select>
        </label>
        <label className="block font-semibold">想和编辑核对什么？
          <textarea className={field} value={question} maxLength={600} rows={4}
            placeholder="写清疑点、对应的年款和配置。可以把同一批图片合并询问。" onChange={e=>setQuestion(e.target.value)} />
        </label>
        <label className="block font-semibold">新依据或出处（选填）
          <textarea className={field} value={evidence} maxLength={360} rows={2}
            placeholder="同一问题结案后，只有找到新依据才再次联系。" onChange={e=>setEvidence(e.target.value)} />
        </label>
        <button disabled={!question.trim()} className={primary} onClick={ask}>发送给原编辑</button>
      </fieldset>
    </>}
    {p && <>
      <div><h2 className="text-xl font-bold">{p.title}</h2>
        <p className={note}>{p.name} · 第 {p.rev} 次修订 · {label(p.topic)}</p></div>
      <div className="space-y-2 rounded-sm bg-blue-50 p-3">
        <div className="flex flex-wrap items-center justify-between gap-1 text-sm text-blue-900">
          <strong>{origins[p.origin]}</strong><span>{time(p.asked)}</span>
        </div>
        <p className="whitespace-pre-wrap">{p.question}</p>
        {p.evidence && <p className="whitespace-pre-wrap text-sm">补充依据　{p.evidence}</p>}
      </div>
      <p className={note}>仅原编辑和站长可见。原稿已采纳，任何答复都不会自动更改官网。</p>
      {p.deferred && <p className={note}>编辑于 {time(p.deferred)} 选择稍后确认。</p>}
      {!p.available && !p.answer && <p role="status">原账号状态已变化，本次待答已失效。需要再问时，请先核对原作者身份并在原稿中填写新依据。</p>}
      {p.answered && p.answer && <div className="space-y-2 rounded-sm bg-slate-50 p-3">
        <strong>{answers[p.answer]}</strong>
        <p className={note}>{time(p.answered)}</p>
        {p.note&&<p className="whitespace-pre-wrap">{p.note}</p>}
        {p.sha && <PrivatePhoto api={api} p={p}/>}
      </div>}
      {p.decision&&p.closed?<p className="font-semibold">{decisions[p.decision]} · {time(p.closed)}</p>:
        !canAnswer&&<p className="font-semibold">{outcome(p,admin)}</p>}
      {canAnswer && <fieldset className="min-w-0 space-y-3" disabled={sending||!!waiting}>
        <legend className="mb-2 font-bold">你的意见</legend>
        {!choice?<div className="flex flex-wrap gap-2">
          <button className={primary} onClick={()=>respond('keep')}>{answers.keep}</button>
          {(['add','revise','comment'] as const).map(k=><button className={btn} key={k} onClick={()=>setChoice(k)}>{answers[k]}</button>)}
          {!p.deferred&&<button className={btn} onClick={()=>respond('later')}>{answers.later}</button>}
        </div>:<>
          <label className="block font-semibold">{answers[choice]}
            <textarea className={field} rows={4} maxLength={800} placeholder={choice==='revise'?'写下你建议采用的新内容和适用版本。':
              choice==='add'?'补充依据、原始链接或一张核对图。':'说说你对这条资料的判断。'}
              value={memo} onChange={e=>setMemo(e.target.value)}/>
          </label>
          {choice==='add' && (images?<>
            <label className="block text-sm font-semibold">仅供站长核对的图片（可选）
              <input type="file" accept="image/png,image/jpeg,image/webp" className="mt-1 block w-full min-w-0 text-sm"
                onChange={e=>{
                  const image=e.target.files?.[0];
                  setFile(image?{image,key:crypto.randomUUID()}:undefined);
                  setPicture(undefined);setChecked(false);setError('');e.target.value='';
                }}/>
            </label>
            {file && <>
              <button className={btn} onClick={()=>{setFile(undefined);setPicture(undefined);setChecked(false);}}>移除图片</button>
              <Markup key={file.key} file={file.image} change={v=>{setPicture(v);setChecked(false);}}/>
              {picture&&<label className="flex items-start gap-2 text-sm">
                <input type="checkbox" checked={checked} onChange={e=>setChecked(e.target.checked)}/>
                已核对预览并遮挡隐私，有权提供给站长核对。图片不会加入公开图库。提交新图时替换本题未完成的暂存。
              </label>}</>}
          </>:<p className={note}>图片权限不可用，仍可补充文字或来源链接。</p>)}
          <div className="flex flex-wrap gap-2">
            <button className={primary} disabled={(!memo.trim()&&!picture)||!!(file&&(!picture||!checked))}
              onClick={()=>respond(choice)}>提交答复</button>
            <button className={btn} onClick={()=>{
              if((memo||file)&&!confirm('放弃这次填写的答复？'))return;
              setChoice(undefined);setMemo('');setPicture(undefined);setFile(undefined);setChecked(false);setError('');
            }}>取消填写</button>
          </div>
        </>}
      </fieldset>}
      {admin && p.answer&&!p.decision && <fieldset disabled={sending||!!waiting} className="min-w-0 space-y-3">
        <label className="block font-semibold">记录处理结果
          <select className={field} value={decision} onChange={e=>setDecision(e.target.value)}>
            <option value="">请选择</option>
            {Object.entries(decisions).map(([k,name])=><option key={k} value={k}>{name}</option>)}
          </select>
        </label>
        <p className={note}>如需更正，按原流程另行核对和发布，完成后再登记。</p>
        <button className={primary} disabled={!decision} onClick={settle}>登记结果</button>
      </fieldset>}
    </>}
    {feedback}
  </section>;
}

function same(a:Prompt,b:Prompt) {
  return a.draft===b.draft && a.rev===b.rev && a.topic===b.topic && a.origin===b.origin &&
    a.asked===b.asked && a.question===b.question && a.evidence===b.evidence && a.title===b.title;
}
