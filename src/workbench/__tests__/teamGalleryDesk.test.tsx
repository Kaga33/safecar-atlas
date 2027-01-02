import { act } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { GalleryDesk } from '../teamGalleryDesk';
import { galleryPackage, imageSource, pieceLength, readImageSource, sourceChoices,
  type GalleryProposal, type PendingUpload } from '../teamGallery';
import { prefixDigest } from '../teamImage';
import { teamBase, type Entry } from '../teamContract';
import type { ReadyImage } from '../teamMarkup';
import type { RequestTeam } from '../teamSession';
import { clickElement, installFakeDom, setFileInput, setInputValue, setSelectValue } from './domTestHarness';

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
async function open(replies:unknown[], author='editor', changes:GalleryProposal[]=[]) {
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
    if(path.startsWith('drafts?photo='))throw new Error('未载入模拟缩略图');
    if(path==='drafts')writes.push((body as {upload:Upload}).upload);
    else reads.push(path);
    const reply=replies.shift();
    if(reply instanceof Error) throw reply;
    return (typeof reply==='function'?reply(writes.at(-1)):reply) as T;
  };
  await act(async()=>root.render(<GalleryDesk item={item} originals={[]} changes={changes} edit
    admin={false} api={api} change={change} markBusy={markBusy} markDirty={markDirty}/>));
  const click=(label:string)=>act(async()=>{
    clickElement(container.querySelectorAll('button').find(b=>b.textContent===label)!);
    // A real Web Crypto digest can finish after the initial React update.
    if(markBusy.mock.lastCall?.[0])
      await vi.waitFor(()=>expect(markBusy).toHaveBeenLastCalledWith(false),{interval:5});
  });
  const select=(label:string,id:string)=>act(async()=>setSelectValue(
    container.querySelectorAll('select').find(s=>s.getAttribute('aria-label')===label)!,id));
  const confirmBox=(index=0)=>act(async()=>{
    const box=container.querySelectorAll('input[type="checkbox"]')[index];
    box.checked=true;
    clickElement(box);
  });
  async function fill(){
    await click('添加图片');
    await act(async()=>setFileInput(container.querySelector('input[type="file"]')!,
      [new File(['test'],'local.jpg',{type:'image/jpeg'})]));
    await click('模拟预览');
    await select('图片来源和授权','own');
    await act(async()=>{
      setInputValue(container.querySelector('textarea')!,'门框');
      setInputValue(container.querySelectorAll('input').find(el=>el.type==='text')!,'本人实拍');
    });
    await confirmBox();
  }
  return {container,document:container.ownerDocument,click,select,confirmBox,fill,reads,writes,change,markBusy,markDirty};
}

it('五种来源可回读，核对用途与展示许可分开。复核包不能靠更改用途升级',()=>{
  const img={...preview,photo:crypto.randomUUID()};
  for(const choice of sourceChoices){
    const source=imageSource(choice,'说明','proof');
    expect(readImageSource(source)).toEqual({choice,detail:'说明'});
    const proposal={usage:'gallery' as const,photo:img.photo,source,caption:'车身结构',category:'other' as const};
    expect(()=>galleryPackage('edit_car','fixture',[proposal],[],[img],true)).toThrow();
    if(choice.display){
      expect(readImageSource(imageSource(choice,'说明','gallery'))).toEqual({choice,detail:'说明'});
    }else{
      expect(()=>imageSource(choice,'说明','gallery')).toThrow();
    }
  }
  expect(()=>imageSource(sourceChoices[0],'','gallery')).not.toThrow();
  for(const choice of sourceChoices.slice(1,3))
    expect(()=>imageSource(choice,'','gallery')).toThrow();
  for(const detail of ['https://example.com','12345678901','@说明','图'.repeat(90)])
    expect(()=>imageSource(sourceChoices[0],detail,'proof')).toThrow();
});

it('上传前指出图注问题，修正后保留分行、预览和来源，重新确认后才发图',async()=>{
  const {click,fill,container,select,confirmBox,change,writes}=await open([
    ({photo}:Upload)=>({ready:{...preview,photo}}),
  ]);
  await fill();
  await select('图片来源和授权','reprint');
  await select('图片用途','gallery');
  await act(async()=>{
    setSelectValue(container.querySelectorAll('select').find(el=>!el.getAttribute('aria-label'))!,'body-structure');
    setInputValue(container.querySelectorAll('input').find(el=>el.type==='text')!,'合成手册');
  });
  const caption=container.querySelector('textarea')!;
  for(const [value,reason] of [[' \n ','请填写图注'],['第一行\n12345\n678901','连续数字'],['ht\ntps:','网址']]){
    await act(async()=>setInputValue(caption,value));
    await confirmBox();
    await confirmBox(1);
    await click('上传并加入本页');
    const error=container.querySelector('[role="alert"]')?.textContent;
    expect(error).toContain('图注');
    expect(error).toContain(reason);
    expect(writes).toHaveLength(0);
    expect(change).not.toHaveBeenCalled();
  }
  const text='合成示意图\n部位甲 1000+1200+1400 MPa\n部位乙 1200 MPa';
  await act(async()=>setInputValue(caption,text));
  expect(container.querySelectorAll('input[type="checkbox"]').every(box=>!box.checked)).toBe(true);
  await confirmBox();
  await confirmBox(1);
  await click('上传并加入本页');
  expect(writes).toHaveLength(1);
  expect(change).toHaveBeenCalledWith([{usage:'gallery',category:'body-structure',photo:writes[0].photo,
    source:'来自允许转载的公开资料 · 合成手册',caption:text}]);
});

it('同稿复用来源不会带入展示用途、确认框或上一张图注，单张可改为核对',async()=>{
  const first={photo:crypto.randomUUID(),source:imageSource(sourceChoices[2],'合成手册','gallery'),
    caption:'旧图注',usage:'gallery' as const,category:'other' as const};
  const {click,container,select,confirmBox,change,writes}=await open([
    ({photo}:Upload)=>({ready:{...preview,photo}}),
  ],'editor',[first]);
  await click('添加图片');
  expect(container.querySelector('textarea')?.value).toBe('');
  expect(container.querySelectorAll('input[type="checkbox"]')).toHaveLength(1);
  await click('沿用上一张来源');
  expect(container.querySelectorAll('input').find(el=>el.type==='text')?.value).toBe('合成手册');
  expect(container.querySelector('input[type="checkbox"]')?.checked).toBe(false);
  await act(async()=>setFileInput(container.querySelector('input[type="file"]')!,
    [new File(['test'],'local.jpg',{type:'image/jpeg'})]));
  await click('模拟预览');
  await act(async()=>setInputValue(container.querySelector('textarea')!,'新图注'));
  await select('图片用途','gallery');
  await confirmBox();
  await click('上传并加入本页');
  expect(writes).toHaveLength(0);
  expect(container.textContent).toContain('展示许可');
  await confirmBox(1);
  await select('图片来源和授权','uncertain');
  expect(container.querySelectorAll('input[type="checkbox"]')).toHaveLength(1);
  expect(container.querySelector('input[type="checkbox"]')?.checked).toBe(false);
  await click('上传并加入本页');
  expect(writes).toHaveLength(0);
  await confirmBox();
  await click('上传并加入本页');
  expect(change).toHaveBeenCalledWith([first,expect.objectContaining({usage:'proof',caption:'新图注',
    source:'网络资料，授权情况不确定 · 合成手册'})]);
});

it('已保存核对图申请展示须重新核对来源、隐私和许可',async()=>{
  const previous={photo:crypto.randomUUID(),source:'仅供内部核对 · 合成报告',caption:'门框',
    usage:'proof' as const,category:'other' as const};
  const {click,container,select,confirmBox,change,writes}=await open([],'editor',[previous]);
  await click('编辑第 1 项');
  expect(container.textContent).toContain('只能用于核对');
  await select('图片来源和授权','licensed');
  await select('图片用途','gallery');
  await confirmBox();
  await click('应用图文修改');
  expect(change).not.toHaveBeenCalled();
  await confirmBox(1);
  await click('应用图文修改');
  expect(change).toHaveBeenCalledWith([{...previous,source:'已获得权利人授权 · 合成报告',usage:'gallery'}]);
  expect(writes).toHaveLength(0);
});

it('更换图片或图注后须逐张重新确认，未选来源和未确认时不发送分段',async()=>{
  const {click,container,select,confirmBox,change,writes}=await open([
    ({photo}:Upload)=>({ready:{...preview,photo}}),
  ]);
  const choose=()=>act(async()=>setFileInput(container.querySelector('input[type="file"]')!,
    [new File(['test'],'same.jpg',{type:'image/jpeg',lastModified:1})]));
  await click('添加图片');
  await choose();
  await click('模拟预览');
  await act(async()=>setInputValue(container.querySelector('textarea')!,'前排'));
  await confirmBox();
  await click('上传并加入本页');
  expect(container.textContent).toContain('请先选择这张图片的来源');
  await select('图片来源和授权','own');
  await select('图片用途','gallery');
  await confirmBox();
  await confirmBox(1);
  await choose();
  expect(container.querySelectorAll('input[type="checkbox"]').every(c=>c.disabled&&!c.checked)).toBe(true);
  await click('模拟预览');
  await click('上传并加入本页');
  expect(writes).toHaveLength(0);
  await confirmBox();
  await confirmBox(1);
  await act(async()=>setInputValue(container.querySelector('textarea')!,'后排'));
  await click('上传并加入本页');
  expect(writes).toHaveLength(0);
  await confirmBox();
  await confirmBox(1);
  await click('上传并加入本页');
  expect(change).toHaveBeenCalledWith([expect.objectContaining({
    usage:'gallery',caption:'后排',source:'本人拍摄或制作，同意本站免费展示',
  })]);
});

it('旧稿自由来源不猜测许可，原图仍可保留来源转为仅供核对',async()=>{
  const old={photo:crypto.randomUUID(),source:'合成原署名',caption:'门框',
    usage:'gallery' as const,category:'other' as const};
  const {click,container,select,change}=await open([],'editor',[old]);
  await click('编辑第 1 项');
  expect(container.textContent).toContain('原来源 · 合成原署名');
  await select('图片用途','proof');
  await click('应用图文修改');
  expect(change).toHaveBeenCalledWith([{...old,usage:'proof'}]);
});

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
  expect(change).toHaveBeenCalledWith([expect.objectContaining({photo:writes[0].photo,caption:'门框',
    source:'仅供核对 · 本人拍摄或制作，同意本站免费展示 · 本人实拍'})]);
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
