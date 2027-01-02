import { useEffect, useRef, useState } from 'react';
import { check, type RequestTeam } from './teamSession';
import { validHash, type SurveyImage } from './teamGallery';
import { fetchPhoto, fromBase64, imageHash } from './teamImage';

export const photoButton = 'min-h-11 rounded-sm border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50';
type Source = { url:string } | { photo:string;draft:string } | { number:number; image:SurveyImage };
export type Frame = { source: Source; title:string; caption:string };

function previewBlob(data:string,type:string) {
  check(data.length>0 && data.length<100000,'预览图不可用');
  return URL.createObjectURL(new Blob([fromBase64(data)],{type}));
}
async function readFrame(api:RequestTeam, source: Source, large:boolean) {
  if ('url' in source) {
    check(/^\/images\/evidence\/[a-z0-9_-]+\/[a-z0-9_-]+\.webp$/.test(source.url),'原图路径异常');
    return 'https://www.safecar.dpdns.org' + source.url;
  }
  if ('photo' in source) {
    const { bytes }=await fetchPhoto(api,source.draft,source.photo);
    return URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'}));
  }
  const {number,image}=source;
  if (!large) return previewBlob(image.preview,'image/webp');
  type Page = {number:number;position:number;sha:string;bytes:number;content:string;start:number;next:number|null};
  let start:number|null=0, content='', total=0;
  while(start!==null) {
    const raw:Page=await api<Page>('drafts?views='+number+'&position='+image.position+'&from='+start);
    check(raw.number===number && raw.position===image.position && raw.sha===image.sha &&
      raw.start===start && (raw.next===null || (raw.next===start+7 && raw.next<80)) &&
      raw.content.length>0 && raw.content.length<=560000 && (!start || total===raw.bytes) &&
      content.length+raw.content.length<=6_000_000,'核对图不匹配');
    total=raw.bytes; content+=raw.content; start=raw.next;
  }
  const bytes=fromBase64(content);
  check(total===bytes.length && image.sha===await imageHash(bytes),'图片未完整加载');
  return URL.createObjectURL(new Blob([bytes],{type:'image/webp'}));
}

function dispose(url:string) { if (url.startsWith('blob:')) URL.revokeObjectURL(url); }

export function Picture({frame,api,large=false,zoom=false}:{
  frame:Frame;api:RequestTeam;large?:boolean;zoom?:boolean;
}) {
  const [url,setUrl]=useState('');
  const [failed,setFailed]=useState(false);
  const key=JSON.stringify(frame.source);
  useEffect(()=>{
    let current=true, address='';
    setUrl('');setFailed(false);
    readFrame(api,frame.source,large).then(src=>{
      if(current){ address=src; setUrl(src); }
      else dispose(src);
    }).catch(()=>{ if (current) setFailed(true); });
    return ()=>{ current=false; dispose(address); };
  },[api,key,large]);
  if(failed) return <span role="status" className="p-2 text-xs text-red-800">未能载入，请关闭重试</span>;
  if(!url) return <span role="status" className="p-2 text-xs text-slate-600">正在读取图片…</span>;
  return <img alt={frame.caption} src={url} referrerPolicy="no-referrer" onError={()=>setFailed(true)}
    className={zoom ? 'max-w-none' : large ? 'mx-auto max-h-[68dvh] max-w-full object-contain' : 'size-full object-contain'} />;
}

export function Lightbox({frames,index,api,show,close}:{
  frames: Frame[]; index:number; api:RequestTeam; show:(i:number)=>void; close:()=>void;
}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [zoom,setZoom]=useState(false);
  const viewport=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const el=dialog.current!;
    el.showModal();
    return ()=>el.close();
  },[]);
  const move=(n:number)=>{
    setZoom(false);
    show((index+n+frames.length)%frames.length);
    viewport.current?.scrollTo(0,0);
  };
  const frame=frames[index];
  return <dialog ref={dialog} aria-label="查看资料图" className="m-auto max-h-[96dvh] w-[96vw] max-w-5xl overflow-auto rounded-sm bg-white text-slate-900 backdrop:bg-slate-950/75"
    onCancel={e=>{e.preventDefault();close();}}
    onKeyDown={e=>{ if(e.key==='ArrowLeft') move(-1); if(e.key==='ArrowRight') move(1); }}>
    <div className="sticky top-0 flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white p-2">
      <strong>{index+1} / {frames.length} · {frame.title}</strong>
      <div className="flex flex-wrap gap-1">
        <button className={photoButton} onClick={()=>setZoom(!zoom)}>{zoom?'适应屏幕':'原始大小'}</button>
        <button className={photoButton} onClick={close}>关闭大图</button>
      </div>
    </div>
    <div className="max-h-[68dvh] min-h-24 overflow-auto bg-slate-100" ref={viewport}>
      <Picture key={index} large zoom={zoom} frame={frame} api={api}/>
    </div>
    <div className="space-y-2 p-3">
      <p className="whitespace-pre-wrap break-all text-sm">{frame.caption}</p>
      {frames.length>1 && <div className="flex justify-between gap-2">
        <button className={photoButton} onClick={()=>move(-1)}>← 上一张</button>
        <button className={photoButton} onClick={()=>move(1)}>下一张 →</button>
      </div>}
    </div>
  </dialog>;
}

export function SurveyViews({number,api}:{number:number;api:RequestTeam}) {
  const [frames,setFrames]=useState<Frame[]>();
  const [index,setIndex]=useState<number>();
  const [attempt,setAttempt]=useState(0);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let active=true;
    setFailed(false);
    api<{number:number;images:SurveyImage[]}>('drafts?views='+number).then(v=>{
      check(v.number===number && Array.isArray(v.images) && v.images.length<=20,'读取核对图失败');
      const rows=v.images.map((image,i):Frame=>{
        check(Number.isSafeInteger(image.position) && image.position>0 && validHash(image.sha) &&
          typeof image.preview==='string' && typeof image.caption==='string','核对图信息不完整');
        return {title:'核对图 '+(i+1),caption:image.caption,source:{number,image}};
      });
      if(active) setFrames(rows);
    }).catch(()=>{if(active) setFailed(true);});
    return ()=>{active=false;};
  },[number,api,attempt]);
  if(failed)return <button className={photoButton} onClick={()=>setAttempt(n=>n+1)}>核对图加载失败，点此重试</button>;
  if(!frames)return <p className="text-slate-600">正在检查核对图…</p>;
  if(!frames.length)return null;
  return <div className="space-y-2 border-t border-slate-200 pt-3">
    <strong>问卷核对图（{frames.length} 张）</strong>
    <p>已裁剪或遮挡个人信息。仅供团队核对，勿转发或上传到主站。</p>
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {frames.map((f,i)=><button className="space-y-1 rounded-sm border border-slate-200 p-1 text-left text-xs hover:border-blue-600"
        key={i} onClick={()=>setIndex(i)} aria-label={'放大核对图 '+(i+1)}>
        <span className="flex aspect-[16/10] w-full items-center justify-center overflow-hidden bg-slate-100">
          <Picture frame={f} api={api}/>
        </span>
        <span className="block p-1">{i+1} · {f.caption}</span>
      </button>)}
    </div>
    {index!==undefined && <Lightbox frames={frames} index={index} api={api} show={setIndex} close={()=>setIndex(undefined)}/>}
  </div>;
}
