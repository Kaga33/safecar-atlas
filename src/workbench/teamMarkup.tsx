import { useEffect, useRef, useState, type PointerEvent as ReactPointer } from 'react';
import { check } from './teamSession';
import { maxBytes } from './teamGallery';
import { jpeg, toBase64, imageHash } from './teamImage';
import { photoButton } from './teamViewer';

type Box = { x:number;y:number;w:number;h:number };
type Rect = Box & { mask: boolean };
export type ReadyImage = { content:string; width:number; height:number; sha:string };
export const previewLimit = 16*1024*1024;

function canvas(w:number,h:number) {
  const c=document.createElement('canvas');
  c.width=w;c.height=h;
  return c;
}
async function sanitized(source:HTMLCanvasElement):Promise<ReadyImage> {
  for (const ratio of [1,0.85,0.65,0.5,0.35]) {
    const w=Math.max(16,Math.round(source.width*ratio)),h=Math.max(16,Math.round(source.height*ratio));
    const test=canvas(w,h);
    test.getContext('2d')!.drawImage(source,0,0,w,h);
    const blob = await new Promise<Blob|null>(resolve=>test.toBlob(resolve,'image/jpeg',0.90));
    if (!blob || blob.size > maxBytes) continue;
    const clean=jpeg(new Uint8Array(await blob.arrayBuffer()),true);
    const bytes=new Uint8Array(clean.bytes);
    return {content:toBase64(bytes),width:w,height:h,sha:await imageHash(bytes)};
  }
  throw Error('图片过大，请裁剪需要的区域');
}

export function Markup({ file, change }: {file:File;change:(value?:ReadyImage)=>void}) {
  const ref=useRef<HTMLCanvasElement>(null);
  const original=useRef<HTMLCanvasElement | null>(null);
  const start=useRef<{x:number;y:number}|undefined>(undefined);
  const [mask,setMask]=useState(true);
  const [steps,setSteps]=useState<Rect[]>([]);
  const [active,setActive]=useState<Rect>();
  const [error,setError]=useState('');
  const [ready,setReady]=useState(false);
  const [busy,setBusy]=useState(false);
  const [result,setResult]=useState<ReadyImage>();
  const [view,setView]=useState('');
  const alive=useRef(false);
  useEffect(()=>{
    alive.current=true;
    let current=true;
    async function load() {
      check(file.size>0 && file.size<=previewLimit && ['image/jpeg','image/png','image/webp'].includes(file.type),
        '请选择 16 MB 内的 JPG、PNG 或 WebP 静态图片');
      const header=new Uint8Array(await file.slice(0,16).arrayBuffer());
      check((header[0]===255 && header[1]===216 && header[2]===255) ||
        (header[0]===137 && header[1]===80 && header[2]===78 && header[3]===71) ||
        (String.fromCharCode(...header.slice(0,4))==='RIFF' && String.fromCharCode(...header.slice(8,12))==='WEBP'),
        '不支持这种文件，请选择真实的静态图片');
      const image=new Image(),url=URL.createObjectURL(file);
      try {
        image.src=url;
        await image.decode();
        if (!current) return;
        const w=image.naturalWidth,h=image.naturalHeight;
        const ratio=Math.min(1,2048/Math.max(w,h));
        check(w*h<=48000000 && Math.min(w,h)*ratio>=16,'图片尺寸不合适，请先截取需要的区域');
        const c=canvas(Math.round(w*ratio),Math.round(h*ratio));
        const g=c.getContext('2d')!;
        g.fillStyle='white';
        g.fillRect(0,0,c.width,c.height);
        g.drawImage(image,0,0,c.width,c.height);
        original.current=c;
        setReady(true);
      } finally {URL.revokeObjectURL(url);}
    }
    load().catch(e=>{if(current)setError(e instanceof Error && e.name!=='EncodingError'?e.message:'图片读取失败，请换一张静态图');});
    return ()=>{ current=false;alive.current=false;original.current=null; };
  },[file]);
  useEffect(()=>{
    if(!result) return;
    const raw=atob(result.content), buffer=new Uint8Array(raw.length);
    for(let i=0;i<raw.length;i++) buffer[i]=raw.charCodeAt(i);
    const src=URL.createObjectURL(new Blob([buffer],{type:'image/jpeg'}));
    setView(src);
    return ()=>URL.revokeObjectURL(src);
  },[result]);
  useEffect(()=>{
    const target=ref.current;
    if(!ready || !target || !original.current) return;
    let current=original.current;
    for (const rect of steps) {
      const output=canvas(rect.mask?current.width:rect.w,rect.mask?current.height:rect.h);
      const ctx=output.getContext('2d')!;
      if(rect.mask){
        ctx.drawImage(current,0,0);
        ctx.fillStyle='#172536';
        ctx.fillRect(rect.x,rect.y,rect.w,rect.h);
      } else ctx.drawImage(current,rect.x,rect.y,rect.w,rect.h,0,0,rect.w,rect.h);
      current=output;
    }
    if(target.width!==current.width) target.width=current.width;
    if(target.height!==current.height) target.height=current.height;
    const g=target.getContext('2d')!;
    g.drawImage(current,0,0);
    if(active){
      g.lineWidth=Math.max(2,current.width/190);
      g.strokeStyle='#096aff';
      g.strokeRect(active.x,active.y,active.w,active.h);
      if(active.mask){g.fillStyle='#172536';g.fillRect(active.x,active.y,active.w,active.h);}
    }
  },[ready,steps,active,result]);
  function location(e:ReactPointer<HTMLCanvasElement>){
    const c=e.currentTarget, b=c.getBoundingClientRect();
    return {x:Math.max(0,Math.min(c.width,Math.round((e.clientX-b.left)*c.width/b.width))),
      y:Math.max(0,Math.min(c.height,Math.round((e.clientY-b.top)*c.height/b.height)))};
  }
  function rect(e:ReactPointer<HTMLCanvasElement>) {
    const a=start.current,b=location(e);
    if(!a)return;
    return {x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),w:Math.abs(a.x-b.x),h:Math.abs(a.y-b.y),mask};
  }
  function cancel(){start.current=undefined; setActive(undefined);}
  async function prepare(){
    setBusy(true);setError('');
    try {
      const output=await sanitized(ref.current!);
      if(alive.current){setResult(output); change(output);}
    }catch(e){if(alive.current)setError((e as Error).message);}
    finally{if(alive.current)setBusy(false);}
  }
  return <div className="space-y-2">
    {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
    {!error && !ready && <p>正在本机读取图片…</p>}
    {ready && !result && <>
      <p className="text-sm">在图上拖出矩形。遮住人脸、头像、车牌、联系方式等隐私，保留可核对的版本和出处。编辑在本机完成。</p>
      <div className="flex flex-wrap gap-2">
        <button className={photoButton+' aria-pressed:border-blue-700 aria-pressed:bg-blue-50'} disabled={busy}
          aria-pressed={mask} onClick={()=>setMask(true)}>实色遮挡</button>
        <button className={photoButton+' aria-pressed:border-blue-700 aria-pressed:bg-blue-50'} disabled={busy}
          aria-pressed={!mask} onClick={()=>setMask(false)}>裁剪保留</button>
        <button className={photoButton} disabled={busy || !steps.length} onClick={()=>setSteps(steps.slice(0,-1))}>撤销一步</button>
        <button className={photoButton} disabled={busy || !steps.length} onClick={()=>setSteps([])}>重置</button>
      </div>
      <canvas ref={ref} aria-label="在本机遮挡或裁剪图片"
        className="mx-auto block max-h-[55dvh] max-w-full touch-none cursor-crosshair"
        onPointerDown={e=>{
          if(!e.isPrimary || busy || steps.length>=20)return;
          e.currentTarget.setPointerCapture(e.pointerId);start.current=location(e);setError('');
        }}
        onPointerMove={e=>{if(e.isPrimary && start.current) setActive(rect(e));}}
        onPointerCancel={cancel} onPointerUp={e=>{
          if(!e.isPrimary || !start.current)return;
          const r=rect(e);
          if(r && r.w>=2 && r.h>=2 && (r.mask || Math.min(r.w,r.h)>=16))setSteps([...steps,r]);
          cancel();
        }}/>
      {steps.length>=20 && <p>已处理 20 处，若仍有隐私请改选图片。</p>}
      <button className={photoButton} disabled={busy || !!active} onClick={prepare}>
        {busy?'正在去除元数据…':'预览处理后的图片'}</button>
    </>}
    {result && <>
      {view && <img src={view} className="mx-auto max-h-[55dvh] max-w-full" alt="等待确认的图片预览" />}
      <p className="text-sm">将上传这一版 · {result.width} × {result.height} · 约 {Math.ceil(result.content.length*0.75/1024)} KB，已去除原始文件名和元数据。</p>
      <button className={photoButton} onClick={()=>{ setResult(undefined);setView('');change(); }}>继续裁剪或遮挡</button>
    </>}
  </div>;
}
