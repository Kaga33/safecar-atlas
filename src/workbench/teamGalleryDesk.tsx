import { useEffect, useRef, useState } from 'react';
import { EVIDENCE_CATEGORY_LABELS, type EvidenceImage, type EvidenceImageCategory } from '../types/car';
import { check, type RequestTeam } from './teamSession';
import { teamBase, type Entry } from './teamContract';
import { reviewCommand } from './teamTransfer';
import { galleryPackage, galleryTitle, isPhotoId, maxPhotos, pieceLength, validateImages,
  categoryOptions, type FileRow, type GalleryProposal } from './teamGallery';
import { fetchPhoto } from './teamImage';
import { Markup, type ReadyImage } from './teamMarkup';
import { Lightbox, Picture, photoButton as btn, type Frame } from './teamViewer';

const field='mt-1 block min-h-11 w-full min-w-0 rounded-sm border border-slate-400 bg-white p-2 text-base';
const primary='min-h-11 rounded-sm bg-[var(--accent)] px-3 py-2 text-sm font-semibold text-white disabled:opacity-50';
const box='space-y-3 rounded-sm border border-slate-300 bg-white p-4 text-sm';
type Props={
  item:Entry; originals:EvidenceImage[]; api:RequestTeam; edit:boolean; admin:boolean;
  changes:GalleryProposal[]; change:(next:GalleryProposal[])=>void;
  markBusy:(state:boolean)=>void; markDirty:(state:boolean)=>void;
};
const baseFrame=(img:EvidenceImage): Frame=>({
  source:{url:img.url},title:img.category?EVIDENCE_CATEGORY_LABELS[img.category]:'车型资料图',
  caption:img.caption+(img.source?' · '+img.source:''),
});
const proposedFrame=(img:GalleryProposal,originals:EvidenceImage[],draft:string):Frame=>({
  source:img.index!==undefined?{url:originals[img.index].url}:{photo:img.photo!,draft},
  title:galleryTitle(img),caption:img.caption+' · '+img.source,
});
function Thumb({frames,i,api,show}:{frames:Frame[];i:number;api:RequestTeam;show:(i:number)=>void}){
  const f=frames[i];
  return <button type="button" className="block w-full space-y-2 rounded-sm border border-slate-200 p-2 text-left hover:border-blue-700"
    onClick={()=>show(i)} aria-label={'放大第 '+(i+1)+' 张 · '+f.title}>
    <span className="flex aspect-[16/10] w-full items-center justify-center overflow-hidden bg-slate-50">
      <Picture frame={f} api={api}/>
    </span>
    <span className="block text-xs font-semibold text-blue-800">{i+1} · {f.title}</span>
    <span className="block break-all">{f.caption}</span>
  </button>;
}

export function GalleryDesk({item,originals,api,edit,admin,changes,change,markBusy,markDirty}:Props){
  const carEdit=item.kind==='edit_car'||item.kind==='new_car';
  const [allowed,setAllowed]=useState<boolean>();
  const [expanded,setExpanded]=useState(changes.length>0);
  const [pending,setPending]=useState<GalleryProposal>();
  const [revising,setRevising]=useState<number>();
  const [file,setFile]=useState<File>();
  const [ready,setReady]=useState<ReadyImage>();
  const [confirmed,setConfirmed]=useState(false);
  const [error,setError]=useState('');
  const [progress,setProgress]=useState('');
  const [index,setIndex]=useState<number>();
  const [message,setMessage]=useState('');
  const [busy,setBusy]=useState(false);
  const alive=useRef(false);
  const uploadId=useRef('');
  const pane=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    alive.current=true;
    let current=true;
    if (edit || changes.length) api<{allowed:boolean}>('drafts?gallery=access')
      .then(v=>{if(current)setAllowed(v.allowed===true);})
      .catch(()=>{if(current)setAllowed(false);});
    return ()=>{current=false;alive.current=false;};
  },[api,edit]);
  useEffect(()=>{
    if (pending) pane.current?.scrollIntoView?.({block:'start'});
  },[!!pending]);
  function dialog(next?:GalleryProposal,position?:number){
    setError('');setMessage('');setPending(next);setRevising(position);
    setFile(undefined);setReady(undefined);setConfirmed(false);setProgress('');
    markDirty(!!next);uploadId.current='';
  }
  async function add(){
    if(!pending||busy)return;
    setBusy(true);markBusy(true);setError('');
    try {
      const row={...pending,caption:pending.caption.trim(),source:pending.index===undefined?pending.source.trim():pending.source};
      const upload=!row.photo && row.index===undefined;
      if(row.photo && row.usage==='gallery') check(confirmed,'请确认有权按当前说明申请公开展示');
      const proposed=changes.slice();
      if(upload) {
        check(item.rev>0 && ready && confirmed,'请先选择图片，处理隐私，预览后勾选确认');
        if(!uploadId.current)uploadId.current=crypto.randomUUID();
        row.photo=uploadId.current;
      }
      if(revising===undefined)proposed.push(row);
      else proposed[revising]=row;
      validateImages(proposed,originals,carEdit);
      if(upload && ready) {
        const count=Math.ceil(ready.content.length/pieceLength);
        for(let part=0;part<count;part++){
          if(!alive.current)return;
          setProgress('上传第 '+(part+1)+' / '+count+' 段');
          const res=await api<{ready?:Omit<FileRow,'content'>;part?:number;photo?:string}>('drafts',{upload:{
            draft:item.id,rev:item.rev,base:teamBase,photo:row.photo,sha:ready.sha,part,count,checked:true,
            chunk:ready.content.slice(part*pieceLength,(part+1)*pieceLength),
          }});
          if (res.ready) {
            check(isPhotoId(res.ready.photo) && res.ready.sha===ready.sha &&
              res.ready.width===ready.width && res.ready.height===ready.height,'未能核对图片，请重试');
            row.photo=res.ready.photo;
            break;
          }
          check(res.part===part && res.photo===row.photo && part<count-1,'图片未上传完整，请重试');
        }
      }
      if(!alive.current)return;
      const result=validateImages(proposed,originals,carEdit)!;
      change(result);dialog();setExpanded(true);
      setMessage('已加入本页，请保存草稿。保存后团队成员才能核对本次修改。');
    }catch(e){if(alive.current)setError((e as Error).message);}
    finally{if(alive.current){setBusy(false);setProgress('');markBusy(false);}}
  }

  async function handoff(){
    if(busy || !admin || !confirm('请确认已逐张核对隐私、公开展示授权与原署名。下载只供本机复核，不会发布。'))return;
    setBusy(true);setError('');setMessage('');markBusy(true);
    try{
      const fresh=await api<{item:Entry}>('drafts?id='+item.id);
      check(fresh.item?.status==='accepted' && fresh.item.independentlyAccepted===true &&
        fresh.item.id===item.id && fresh.item.rev===item.rev &&
        fresh.item.base===teamBase && fresh.item.target===item.target &&
        JSON.stringify(fresh.item.payload.images)===JSON.stringify(changes),'记录已变化，请刷新');
      const files:FileRow[]=[];
      for(const img of changes) if(img.usage==='gallery' && img.photo) {
        if(!alive.current)return;
        files.push((await fetchPhoto(api,item.id,img.photo)).file);
      }
      if(!alive.current)return;
      const output=galleryPackage(item.kind,item.target,changes,originals,files);
      const url=URL.createObjectURL(new Blob([JSON.stringify(output)],{type:'application/json'}));
      const link=document.createElement('a');
      link.download='gallery-review-'+teamBase.slice(0,8)+'.json';
      link.href=url;link.click();window.setTimeout(()=>URL.revokeObjectURL(url),30000);
      setMessage('请核对来源、署名和授权。' + reviewCommand(item.kind, 'gallery'));
    }catch(e){if(alive.current)setError((e as Error).message);}
    finally{if(alive.current){setBusy(false);markBusy(false);}}
  }

  if (!edit && !changes.length && !originals.length)return null;
  const frames=[...originals.map(baseFrame),...changes.map(c=>proposedFrame(c,originals,item.id))];
  const meta= pending && pending.index!==undefined;
  const fresh=pending && !meta && !pending.photo;
  const permit=edit && allowed;
  const exporting=admin && item.status==='accepted' && item.independentlyAccepted===true &&
    changes.some(c=>c.usage==='gallery');
  const changeField=(v:Partial<GalleryProposal>)=>{if(pending)setPending({...pending,...v});setConfirmed(false);setError('');};
  return <section className={box}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-base font-bold">车型资料图（{originals.length} 张）</h3>
      {!!originals.length && <button type="button" className={btn} aria-expanded={expanded}
        onClick={()=>setExpanded(!expanded)}>{expanded?'收起官网原图':'查看官网原图'}</button>}
    </div>
    {expanded && !!originals.length && <>
      <p>点击放大。已有图保留来源和原文件，图注和分类的修改先提交审核。</p>
      <div className="grid min-w-0 grid-cols-1 gap-3 min-[420px]:grid-cols-2 md:grid-cols-3">
        {originals.map((img,i)=><div key={img.url} className="min-w-0 space-y-2">
          <Thumb frames={frames} api={api} i={i} show={setIndex} />
          {permit && carEdit && !pending && (changes.some(c=>c.index===i) ?
            <p className="font-semibold text-blue-800">已有图文修改建议</p> :
            <button className={btn} disabled={changes.length>=maxPhotos} onClick={()=>dialog({
              usage:'gallery', index:i, category:img.category ?? 'other', caption:img.caption, source:img.source ?? '',
            })}>修改第 {i+1} 张图文</button>)}
        </div>)}
      </div>
    </>}
    {!originals.length && <p className="text-slate-600">官网当前没有该车的资料图。</p>}
    {allowed===false && <p className="bg-amber-50 p-2">暂时无法使用团队图片功能，请刷新或联系站长核对权限。</p>}
    {!!changes.length && <>
      <h4 className="border-t border-slate-300 pt-3 font-bold">本次图片（{changes.length} 张）</h4>
      <div className="grid min-w-0 grid-cols-1 gap-3 min-[420px]:grid-cols-2 md:grid-cols-3">
        {changes.map((row,i)=><div className="min-w-0 space-y-2" key={row.photo??'original'+row.index}>
          {row.index!==undefined && <p className="break-all bg-slate-50 p-2 text-xs">原图 {row.index+1} · {frames[row.index].title} · {originals[row.index].caption}</p>}
          {(row.photo && !allowed) ? <p>团队图片尚未载入</p> : <Thumb frames={frames} i={originals.length+i} api={api} show={setIndex}/>}
          {permit && !pending && <div className="flex flex-wrap gap-1">
            <button type="button" className={btn} onClick={()=>dialog(row,i)}>编辑第 {i+1} 项</button>
            <button type="button" className={btn} onClick={()=>{
              if(confirm('从本页移除此项建议？官网原图及历史记录会保留。')){
                change(changes.filter((_,n)=>n!==i));setMessage('已从本页移除，请保存草稿。');
              }
            }}>{row.index!==undefined?'恢复原图文':'移出本稿'}</button>
          </div>}
        </div>)}
      </div>
    </>}
    {permit && !pending && <>
      {!item.rev && <p className="text-slate-700">请先保存为草稿，再上传图片。只补图片时也可以先保存车型修订。</p>}
      <button className={btn} disabled={!item.rev || changes.length>=maxPhotos}
        onClick={()=>dialog({usage:'proof',category:'other',caption:'',source:''})}>添加图片</button>
      <p className="text-xs text-slate-600">每单最多 {maxPhotos} 张。当前团队可以核对保存的图片。{carEdit?'只有选「建议主站展示」的图片才可进入资料图复核包。':'此类资料只可附核对图。'}</p>
    </>}
    {pending && <div ref={pane} className="space-y-3 border-t border-slate-300 pt-3">
      <strong>{meta?'修改已有图片的说明':fresh?'上传前处理图片':'编辑本次图片'}</strong>
      {fresh && <>
        <label className={btn+' inline-flex w-full cursor-pointer items-center justify-center focus-within:ring-2 focus-within:ring-blue-700'}>
          {file ? '重新选择图片' : '选择手机或电脑上的图片'}
          <input type="file" className="sr-only" accept="image/jpeg,image/png,image/webp"
            onChange={e=>{
              setFile(e.target.files?.[0]);setReady(undefined);setConfirmed(false);setError('');uploadId.current='';
              e.target.value='';
            }}/>
        </label>
        {file && <p role="status" className="text-slate-700">已选图片。请在下方检查和遮挡隐私，原文件留在本机。</p>}
        {file && <Markup key={file.name+file.lastModified+file.size} file={file}
          change={v=>{setReady(v);setConfirmed(false);uploadId.current='';}}/>}
      </>}
      <div className="grid min-w-0 gap-2 sm:grid-cols-2">
        <label>图片分类
          <select className={field} value={pending.category}
            onChange={e=>changeField({category:e.target.value as EvidenceImageCategory})}>
            {categoryOptions.map(([key,value])=><option key={key} value={key}>{value}</option>)}
          </select>
        </label>
        <label>图片用途
          <select className={field} disabled={!!meta || !carEdit} value={pending.usage}
            onChange={e=>changeField({usage:e.target.value as 'gallery'|'proof'})}>
            <option value="proof">仅供核对</option>{carEdit && <option value="gallery">建议主站展示</option>}
          </select>
        </label>
      </div>
      <label className="block">图注
        <textarea className={field} rows={3} maxLength={180} value={pending.caption}
          placeholder="写明年款、版本、部位及图片能说明的内容" onChange={e=>changeField({caption:e.target.value})}/>
      </label>
      {meta ? <p>保留原来源和署名 · {pending.source || '原图未标注'}</p> :
        <label className="block">公开来源说明
          <input className={field} maxLength={90} value={pending.source} placeholder="如本人实拍或机构报告名称，不填联系方式"
            onChange={e=>changeField({source:e.target.value})}/>
        </label>}
      {(fresh || (pending.photo && pending.usage==='gallery')) && <label className="flex min-h-11 items-center gap-2">
        <input type="checkbox" className="size-5 shrink-0" checked={confirmed} disabled={!!fresh && !ready}
          onChange={e=>setConfirmed(e.target.checked)}/>
        已核对预览，隐私已遮挡且有权交给团队查看{pending.usage==='gallery'?'，允许按本次说明申请公开展示':''}
      </label>}
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy} className={primary} onClick={add}>
          {progress || (fresh?'上传并加入本页':'应用图文修改')}</button>
        <button type="button" className={btn} disabled={busy} onClick={()=>dialog()}>取消图片编辑</button>
      </div>
    </div>}
    {exporting && <div className="space-y-2 border-t border-slate-300 pt-2">
      <p>仅包含建议展示的图片和图文修改。请核对原授权、版本和署名，需单独审查后发布。核对图不会随包下载。</p>
      <button className={btn} disabled={busy} onClick={handoff}>下载资料图复核包</button>
    </div>}
    {error && <p role="alert" className="bg-red-50 p-2 text-red-800">{error}</p>}
    {message && <p role="status" className="break-all bg-green-50 p-2 text-green-900">{message}</p>}
    {index!==undefined && <Lightbox frames={frames} api={api} index={index} show={setIndex} close={()=>setIndex(undefined)}/>}
  </section>;
}
