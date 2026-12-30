import { act } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { GalleryDesk } from '../teamGalleryDesk';
import { pieceLength, type PendingUpload } from '../teamGallery';
import { prefixDigest } from '../teamImage';
import { teamBase, type Entry } from '../teamContract';
import type { ReadyImage } from '../teamMarkup';
import type { RequestTeam } from '../teamSession';
import { clickElement, installFakeDom, setFileInput, setInputValue } from './domTestHarness';

vi.hoisted(() => { vi.stubGlobal('__TEAM_BASE__', 'b'.repeat(64)); });
const preview = { width:32, height:16, content:'A'.repeat(pieceLength)+'YQ==', sha:'c'.repeat(64) };
// Keep rasterization out of the fake DOM. The upload loop and replies are real.
vi.mock('../teamMarkup', () => ({
  Markup: ({change}:{change:(image:ReadyImage)=>void}) =>
    <button type="button" onClick={()=>change(preview)}>模拟预览</button>,
}));

let close: (()=>Promise<void>) | undefined;
afterEach(async () => {
  await close?.();
  close=undefined;
  vi.unstubAllGlobals();
});

const draft=crypto.randomUUID();
const context={draft,rev:3,base:teamBase};
type Upload = { photo:string; part?:number; stamp?:string; discard?:{parts:number;updated:number;stamp:string} };
const savedPrefix=async(photo:string,stamp='42')=>({...context,photo,parts:1,stamp,
  digest:await prefixDigest(preview.content.slice(0,pieceLength))});
async function open(replies:unknown[], author='editor') {
  const {container,cleanup}=installFakeDom();
  const {createRoot}=await import('react-dom/client');
  const root=createRoot(container as unknown as HTMLElement);
  close=async()=>{await act(async()=>root.unmount());cleanup();};
  const item:Entry={
    id:draft, rev:3, base:teamBase, kind:'edit_car', target:'fixture', author, name:'本人',
    updated:1, status:'draft', title:'核对', authorActive:1, reason:'',
    payload:{title:'核对',note:'离线测试',fields:{}},
  };
  const writes:Upload[]=[];
  const reads:string[]=[];
  const change=vi.fn(),markBusy=vi.fn(),markDirty=vi.fn();
  const api:RequestTeam=async <T,>(path:string,body?:unknown)=>{
    if(path==='drafts?gallery=access')return {allowed:true} as T;
    if(path==='drafts')writes.push((body as {upload:Upload}).upload);
    else reads.push(path);
    const reply=replies.shift();
    if(reply instanceof Error) throw reply;
    return (typeof reply==='function'?reply(writes.at(-1)):reply) as T;
  };
  await act(async()=>root.render(<GalleryDesk item={item} originals={[]} changes={[]} edit
    admin={false} api={api} change={change} markBusy={markBusy} markDirty={markDirty}/>));
  const click=(label:string)=>act(async()=>{
    clickElement(container.querySelectorAll('button').find(b=>b.textContent===label)!);
    // A real Web Crypto digest can finish after the initial React update.
    if(markBusy.mock.lastCall?.[0])
      await vi.waitFor(()=>expect(markBusy).toHaveBeenLastCalledWith(false),{interval:5});
  });
  async function fill(){
    await click('添加图片');
    await act(async()=>setFileInput(container.querySelector('input[type="file"]')!,
      [new File(['test'],'local.jpg',{type:'image/jpeg'})]));
    await click('模拟预览');
    await act(async()=>{
      setInputValue(container.querySelector('textarea')!,'门框');
      setInputValue(container.querySelectorAll('input').find(el=>el.type==='text')!,'本人实拍');
      const checked=container.querySelector('input[type="checkbox"]')!;
      checked.checked=true;
      clickElement(checked);
    });
  }
  return {container,document:container.ownerDocument,click,fill,reads,writes,change,markBusy,markDirty};
}

it('断网保留本机预览与说明，原样重试复用传输编号，首段携带准确字节数',async()=>{
  const first=({photo}:Upload)=>({photo,part:0,marker:'42'});
  const {click,fill,container,writes,reads,change,markBusy,markDirty}=await open([
    first,new Error('连接中断'),({photo}:Upload)=>savedPrefix(photo),({photo}:Upload)=>({ready:{...preview,photo}}),
  ]);
  await fill();
  await click('上传并加入本页');
  expect(container.textContent).toContain('保留当前预览');
  expect(markDirty).toHaveBeenLastCalledWith(true);
  expect(change).not.toHaveBeenCalled();
  expect(writes[0]).toMatchObject({...context,part:0,count:2,bytes:23041});
  await click('上传并加入本页');
  expect(writes).toEqual([writes[0],writes[1],writes[1]]);
  expect(writes[1]).toMatchObject({photo:writes[0].photo,part:1,stamp:'42'});
  expect(reads).toEqual(['drafts?gallery=pending&draft='+draft+'&rev=3&base='+teamBase+'&resume='+writes[0].photo]);
  expect(change).toHaveBeenCalledWith([expect.objectContaining({photo:writes[0].photo,caption:'门框',source:'本人实拍'})]);
  expect(markBusy).toHaveBeenLastCalledWith(false);
  expect(markDirty).toHaveBeenLastCalledWith(false);
});

it('重开稿件后只读查找，取消确认不处理，按选中项释放并保留其余上传',async()=>{
  const a:PendingUpload={photo:crypto.randomUUID(),parts:12,updated:1700000000,stamp:'1,2,3,4,5,6,7,8,9,10,11,12'};
  const b={...a,photo:crypto.randomUUID(),parts:5,stamp:'13,14,15,16,17'};
  const ask=vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
  vi.stubGlobal('confirm',ask);
  const {reads,writes,container,document,click,change}=await open([
    {...context,uploads:[a,b]}, {...context,photo:b.photo,removed:5},
    new Error('中断'),{...context,uploads:[]},
  ]);
  await click('查看未完成上传');
  expect(reads).toEqual(['drafts?gallery=pending&draft='+draft+'&rev=3&base='+teamBase]);
  await click('释放第 2 项暂存');
  expect(writes).toEqual([]);
  await click('释放第 2 项暂存');
  expect(writes).toEqual([{...context,photo:b.photo,checked:true,discard:{parts:5,updated:b.updated,stamp:b.stamp}}]);
  expect(container.textContent).toContain('已释放 5 个暂存分段');
  expect(document?.activeElement?.textContent).toBe('刷新未完成上传');
  expect(container.textContent).toContain('12 段');
  await click('释放第 1 项暂存');
  expect(container.textContent).toContain('未能确认释放结果');
  await click('查看未完成上传');
  expect(writes).toHaveLength(2);
  expect(container.textContent).toContain('本稿没有你的未完成上传');
  expect(change).not.toHaveBeenCalled();
});

it.each(['匹配','内容变化','进度变化','已过期'] as const)('刷新后重选预览并确认，已传分段%s',async state=>{
  const photo=crypto.randomUUID();
  const chosen={photo,parts:1,updated:1700000000,stamp:'42'};
  const progress=await savedPrefix(photo);
  if(state==='内容变化')progress.digest='e'.repeat(64);
  if(state==='进度变化')progress.stamp='43';
  if(state==='已过期')Object.assign(progress,{parts:0,stamp:'',digest:await prefixDigest('')});
  const {click,fill,container,writes,reads,change}=await open([
    {...context,uploads:[chosen]},progress,{ready:{...preview,photo}},
  ]);
  await click('查看未完成上传');
  expect(container.textContent).not.toContain('续传并加入本页');
  await fill();
  await click('从第 1 项续传并加入本页');
  expect(reads.at(-1)).toContain('resume='+photo);
  if(state==='匹配'){
    expect(writes).toEqual([expect.objectContaining({photo,part:1,stamp:'42',checked:true})]);
    expect(change).toHaveBeenCalledWith([expect.objectContaining({photo,caption:'门框'})]);
  }else{
    expect(writes).toEqual([]);
    expect(change).not.toHaveBeenCalled();
    expect(container.textContent).toMatch(/不一致|进度已变化/);
  }
});

it('已缺段的暂存只允许核对释放，即使已确认预览也不显示续传',async()=>{
  const row={photo:crypto.randomUUID(),parts:1,updated:1700000000,stamp:'43',hasGap:true};
  const {click,fill,container,writes}=await open([{...context,uploads:[row]}]);
  await click('查看未完成上传');
  await fill();
  expect(container.textContent).toContain('分段不连续');
  expect(container.textContent).not.toContain('续传并加入本页');
  expect(container.textContent).toContain('释放第 1 项暂存');
  expect(writes).toHaveLength(0);
});

it('明确释放当前预览后可保留图注，用新编号重新上传',async()=>{
  vi.stubGlobal('confirm',()=>true);
  const first=({photo}:Upload)=>({photo,part:0,marker:'42'});
  const {click,fill,container,writes,change}=await open([
    first,new Error('连接中断'),
    ({photo}:Upload)=>({...context,uploads:[{photo,parts:1,updated:1700000000,stamp:'42'}]}),
    ({photo}:Upload)=>({...context,photo,removed:1}),
    first,({photo}:Upload)=>({ready:{...preview,photo}}),
  ]);
  await fill();
  await click('上传并加入本页');
  await click('查看未完成上传');
  expect(container.textContent).toContain('当前预览');
  await click('释放第 1 项暂存');
  expect(writes[2]).toMatchObject({photo:writes[0].photo,discard:{parts:1}});
  await click('上传并加入本页');
  expect(writes[3].photo).not.toBe(writes[0].photo);
  expect(change).toHaveBeenCalledWith([expect.objectContaining({photo:writes[3].photo,caption:'门框'})]);
});

it('体验稿不接入真实上传管理',async()=>{
  const {container,reads,writes}=await open([],'preview');
  expect(container.textContent).not.toContain('未完成上传');
  expect([...reads,...writes]).toEqual([]);
});
