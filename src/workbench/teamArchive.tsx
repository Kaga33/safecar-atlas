import { useState, type ReactNode } from 'react';
import { galleryTitle } from './teamGallery';
import type { RequestTeam } from './teamSession';
import { Lightbox, Picture, type Frame } from './teamViewer';
import { labels, type Entry, type Revision, type Action } from './teamContract';
import { matchesRelease, releaseCar, releaseText } from './teamPublication';
import { formatBeijingTime, formatFieldPathZh, formatDiffValueZh } from './zhLabels';

export function Archive({item,history,kind,actions,back,api,receipt}:{receipt?:ReactNode;api:RequestTeam;item:Entry;history:Revision[];kind:string;actions:Record<Action,{label:string}>;back:()=>void}) {
  const [index,setIndex]=useState<number>();
  // Public-image indices refer to the old catalog. Never dereference them against a new version.
  const frames:Frame[]=(item.payload.images??[]).flatMap(row=>row.photo ? [{
    source:{photo:row.photo,draft:item.id},title:galleryTitle(row),caption:row.caption+' · '+row.source,
  }] : []);
  const release=matchesRelease(item) ? item.release : undefined;
  const car=releaseCar(release);
  return <section className="min-w-0 space-y-4 break-words text-sm">
    <button className="min-h-11 rounded-sm border border-slate-400 px-3" onClick={back}>← 协作列表</button>
    <div className="space-y-2 rounded-sm border border-slate-300 bg-white p-4">
      <p className="text-slate-600">{kind} · 历史申请 · 只读</p>
      <h2 className="break-all text-lg font-bold">{item.title}</h2>
      {car && release ? <>
        <p className={'border-l-4 p-3 font-semibold '+(release.outcome==='listed' ?
          'border-green-700 bg-green-50 text-green-900':'border-amber-600 bg-amber-50 text-amber-950')}>
          {releaseText(release)}
        </p>
        <p>{release.outcome==='listed' ? '原稿可能只收录了一部分。核验状态和署名请以官网为准。' :
          release.outcome==='year' ? '不同年款的报告须独立对照，保留现有成绩。' :
          '登记时未更改原档。请核对官网现状及适用配置，再决定是否需要更正。'}</p>
        <a className="inline-flex min-h-11 items-center font-semibold text-blue-800 underline"
          target="_blank" rel="noopener noreferrer" href={'https://www.safecar.dpdns.org/?car='+encodeURIComponent(car.id)}>
          查看官网 · {car.brand} {car.model} ↗</a>
      </> : item.status === 'accepted' && item.canRecord !== true
        ? <p>已采纳 · 未匹配当前目录的回执。是否已上线，请核对官网。</p> : item.status !== 'accepted' && <p>{labels[item.status]}</p>}
      <p className="text-slate-600">车辆目录已更新。以下为当时的申请内容，不能根据现有目录重建修改前的值。需要补充时请从当前车型另开申请。</p>
      <p className="whitespace-pre-wrap break-all">{item.name} · {item.payload.note}</p>
    </div>
    <div className="divide-y divide-slate-200 rounded-sm border border-slate-300 bg-white px-4">
      <h3 className="py-3 font-bold">原稿内容</h3>
      {Object.entries(item.payload.fields).map(([key,value])=><div key={key} className="py-3">
        <strong>{formatFieldPathZh(key)}</strong>
        <p className="whitespace-pre-wrap break-all">{formatDiffValueZh(value,key,{side:'after'})}</p>
      </div>)}
      {item.imagesRestricted && <p className="py-3">查看历史附图需要团队图片权限。</p>}
      {item.payload.images?.map((image,i)=>image.index!==undefined && <p key={i} className="whitespace-pre-wrap break-all py-3">
        历史原图 {image.index+1} · {galleryTitle(image)} · {image.caption} · {image.source || '原图未标注'}
      </p>)}
      {!!frames.length && <div className="grid gap-3 py-3 sm:grid-cols-2 md:grid-cols-3">
        {frames.map((f,i)=><button key={i} className="min-w-0 space-y-2 text-left" onClick={()=>setIndex(i)}>
          <span className="flex aspect-[16/10] items-center justify-center bg-slate-50"><Picture frame={f} api={api}/></span>
          <span className="block whitespace-pre-wrap break-all">{f.title} · {f.caption}</span>
        </button>)}
      </div>}
      {index!==undefined && <Lightbox frames={frames} api={api} index={index} show={setIndex} close={()=>setIndex(undefined)}/>}
    </div>
    {receipt}
    <div className="space-y-2 rounded-sm border border-slate-300 bg-white p-4">
      <h3 className="font-bold">办理记录</h3>
      {history.map(h=><p key={h.rev} className="break-all">第 {h.rev} 版 · {formatBeijingTime(new Date(h.updated * 1000).toISOString())} · {actions[h.action].label} · {h.name}{h.reason && ' · '+h.reason}</p>)}
    </div>
  </section>;
}
