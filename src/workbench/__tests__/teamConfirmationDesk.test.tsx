import { act } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { ConfirmationDesk, ConfirmationList } from '../teamConfirmationDesk';
import { answers, type Prompt } from '../teamConfirmation';
import { editorMode } from '../teamEditorMode';
import type { RequestTeam } from '../teamSession';
import { clickElement, installFakeDom } from './domTestHarness';

vi.hoisted(() => { vi.stubGlobal('__TEAM_BASE__','b'.repeat(64)); });
const p: Prompt = {
  id:crypto.randomUUID(),draft:crypto.randomUUID(),rev:3,title:'甲车',name:'原编辑',available:1,
  origin:'ai',topic:'@draft',question:'这是哪个年款的实拍？',evidence:'',asked:100,
  deferred:null,answer:null,note:'',answered:null,sha:null,decision:null,closed:null,
};
const retained: Prompt = {...p, answer:'keep',answered:101,decision:'retain',closed:101};
let close: (()=>Promise<void>) | undefined;
afterEach(async()=>{ await close?.();close=undefined; });

async function mount(replies:unknown[], prompt?:Prompt) {
  const {container,cleanup}=installFakeDom();
  const {createRoot}=await import('react-dom/client');
  const root=createRoot(container as unknown as HTMLElement);
  close=async()=>{await act(async()=>root.unmount());cleanup();};
  const reads:string[]=[], writes:unknown[]=[];
  const api:RequestTeam=async<T,>(path:string,body?:unknown)=>{
    if (path==='drafts?gallery=access') return {allowed:false} as T;
    if (body) writes.push(body);
    else reads.push(path);
    return replies.shift() as T;
  };
  const dirty={current:false},open=vi.fn();
  await act(async()=>root.render(prompt
    ? <ConfirmationDesk api={api} page={{prompt}} admin={false} busy={false} dirty={dirty} back={vi.fn()} original={vi.fn()}/>
    : <ConfirmationList api={api} admin={false} busy={false} open={open}/>));
  const click=(label:string)=>act(async()=>clickElement(
    container.querySelectorAll('button').find(b=>b.textContent.includes(label))!));
  return {container,reads,writes,dirty,open,click};
}

it('无需另填依据即可保留原判断，回执不完整时只读核对，未核实前保留离开提醒',async()=>{
  const ui=await mount([{id:p.id},retained],p);
  await ui.click(answers.keep);
  expect(ui.dirty.current).toBe(true);
  expect(ui.container.textContent).toContain('不会重发');
  await ui.click('核对确认结果');
  expect(ui.dirty.current).toBe(false);
  expect(ui.container.textContent).toContain('已保留你的原意见');
  expect(ui.container.textContent).not.toContain('你的意见');
  expect(ui.writes).toEqual([{confirmation:{id:p.id,action:'keep',note:''}}]);
  expect(ui.reads).toEqual(['drafts?confirm=one&id='+p.id]);
});

it('稍后确认可重新打开并直接答复，不会再次要求延期',async()=>{
  const deferred=102;
  const ui=await mount([{...retained,deferred,answered:103,closed:103}],{...p,deferred});
  expect(ui.container.textContent).not.toContain(answers.later);
  await ui.click(answers.keep);
  expect(ui.container.textContent).toContain('已保留你的原意见');
});

it('仅展开当前待确认的前三项，历史和已延期问题可主动展开',async()=>{
  const items=Array.from({length:4},(_,i)=>({...p,id:crypto.randomUUID(),question:'待答'+i}));
  const ui=await mount([{items:[...items,{...p,deferred:101,question:'已延期'},
    {...retained,id:crypto.randomUUID(),question:'已结案'}],more:false,waiting:4,returned:0,deferred:1}]);
  expect(ui.container.textContent).toContain('待我确认 · 4');
  expect(ui.container.textContent).toContain('待答2');
  expect(ui.container.textContent).not.toMatch(/待答3|已延期|已结案/);
  await ui.click('查看全部');
  expect(ui.container.textContent).toContain('已结案');
  await ui.click('已延期');
  expect(ui.open.mock.calls[0][0]).toMatchObject({id:p.id,deferred:101});
  expect(ui.writes).toEqual([]);
});

it('拒绝含重复条目的收件箱，刷新后能正常读取',async()=>{
  const empty={items:[],more:false,waiting:0,returned:0,deferred:0};
  const ui=await mount([{...empty,items:[p,p],waiting:2},empty]);
  expect(ui.container.textContent).toContain('暂时读不到确认记录');
  expect(ui.container.textContent).not.toContain(p.question);
  await ui.click('刷新确认');
  expect(ui.container.textContent).toContain('当前没有需要你确认的资料');
});

it.each([true,false])('站长切换编辑视角时无法读写私人确认，体验模式 %s',async preview=>{
  const call=vi.fn();
  const {api}=editorMode({user:{id:'owner',name:'站长',role:'admin',active:1,generation:1},
    csrf:'test',expires:900,base:'b'.repeat(64)}, call, preview);
  await expect(api('drafts?confirm=inbox&offset=0')).rejects.toMatchObject({status:403});
  await expect(api('drafts?confirm=image&id='+p.id)).rejects.toMatchObject({status:403});
  await expect(api('drafts',{confirmation:{action:'keep',id:p.id,note:''}})).rejects.toMatchObject({status:403});
  expect(call).not.toHaveBeenCalled();
});
