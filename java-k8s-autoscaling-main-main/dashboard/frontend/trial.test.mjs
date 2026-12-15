import {JSDOM} from 'jsdom'
import {createServer} from 'vite'
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {act,createElement} from 'react'

const dom=new JSDOM('<div id="root"></div>',{url:'http://127.0.0.1:5173/#experiment'})
const {window}=dom
// jsdom does not perform layout. Give chart containers a deterministic test size.
window.HTMLElement.prototype.getBoundingClientRect=()=>new window.DOMRect(0,0,480,210)
Object.defineProperties(window.HTMLElement.prototype,{
  clientWidth:{value:480},clientHeight:{value:210},offsetWidth:{value:480},offsetHeight:{value:210}
})
Object.assign(globalThis,{window,document:window.document,localStorage:window.localStorage,
  IS_REACT_ACT_ENVIRONMENT:true,ResizeObserver:class{observe(){} disconnect(){}},
  EventSource:class{addEventListener(){} close(){}}})
const {createRoot}=await import('react-dom/client')
const vite=await createServer({configFile:false,server:{middlewareMode:true,hmr:false,watch:null},
  optimizeDeps:{noDiscovery:true,include:[]},cacheDir:'node_modules/.vite-trial',esbuild:{jsx:'automatic'}})
const {Setup}=await vite.ssrLoadModule('/src/Setup.tsx')
const {progress}=await vite.ssrLoadModule('/src/RunPanel.tsx')
const {defaults,exportConfig}=await vite.ssrLoadModule('/src/config.ts')
const {demoEnv}=await vite.ssrLoadModule('/src/data.ts')
const {Benchmark,remaining}=await vite.ssrLoadModule('/src/Benchmark.tsx')
await vite.close()

test('Benchmark defaults, confirmation, progress matrix and cooldown estimate',async()=>{
  const host=document.getElementById('root')
  let root=createRoot(host),job
  globalThis.fetch=async(url,options)=>{
    if(options.method==='POST'){
      assert.ok(url.endsWith('/tasks/benchmark'))
      const batch=JSON.parse(options.body)
      const rows=Array.from({length:batch.repeats},(_,i)=>batch.plans.map(p=>({
        policy:p.policy,profile:p.profile,repeat:i+1,status:'pending',seconds:140
      }))).flat()
      rows[0].status='passed'
      job={action:'benchmark',batch,rows,status:'running',current:1,step:'cooldown',phase_at:new Date().toISOString()}
      return Response.json(job)
    }
    return Response.json(job?[job]:[])
  }
  const render=async demo=>act(async()=>root.render(createElement(Benchmark,{demo,online:true})))
  try{
    await render(true)
    assert.ok(host.querySelector('.primary').disabled)
    await render(false)
    assert.match(host.textContent,/27 lượt tuần tự · 89 phút/)
    await act(async()=>host.querySelector('.primary').click())
    assert.equal(job,undefined)
    await act(async()=>host.querySelector('.dialog .primary').click())
    assert.equal(job.rows.length,27)
    assert.equal(remaining(job,Date.parse(job.phase_at)+30000),5170)
    await act(async()=>root.unmount())
    root=createRoot(host)
    await render(false)
    assert.equal(host.querySelectorAll('.cell').length,27)
    assert.match(host.textContent,/Sắp chạy 2/)
  }finally{await act(async()=>root.unmount())}
})

test('Elapsed time follows stage boundaries and stops at the total',()=>{
  const plan=exportConfig(defaults)
  assert.equal(progress(plan,29).index,0)
  assert.equal(progress(plan,30).index,1)
  assert.equal(progress(plan,40).remaining,100)
  assert.equal(progress(plan,200).percent,100)
})

test('React confirms each policy, reconnects after remount and cancels only the selected job',async()=>{
  const host=document.getElementById('root')
  let root,job
  const post=[]
  globalThis.fetch=async(url,options)=>{
    if(options.method==='POST'){
      post.push(url)
      if(url.endsWith('/experiment')){
        job={id:'test1',action:'experiment',status:'running',step:'running',plan:JSON.parse(options.body),
             load_started_at:new Date().toISOString()}
      }else job={...job,step:'cancelled',status:'cancelled'}
      return Response.json(job,{status:202})
    }
    return Response.json(job?[job]:[])
  }
  async function mount(experiment,demo=false){
    if(root)await act(async()=>root.unmount())
    root=createRoot(host)
    await act(async()=>root.render(createElement(Setup,{demo,experiment,cluster:demoEnv.cluster})))
  }
  function button(text){
    const target=[...host.querySelectorAll('button')].find(b=>b.textContent.includes(text))
    assert.ok(target,'Missing '+text)
    return target
  }
  async function click(text){
    const element=button(text)
    assert.ok(!element.disabled)
    await act(async()=>element.click())
  }
  try{
    await mount(true,true)
    assert.ok(button('Bắt đầu thực nghiệm').disabled)
    for(const policy of ['cpu','requests','forecast']){
      job=undefined
      localStorage.setItem('scalelab.draft.v1.local',JSON.stringify({...defaults,policy}))
      await mount(true)
      await click('Bắt đầu thực nghiệm')
      assert.equal(job,undefined)
      await click('Xác nhận chạy')
      assert.equal(job.plan.policy,policy)
      await mount(false)
      assert.match(host.textContent,/Chính sách đang khóa/)
      await mount(true)
      assert.ok(host.querySelector('progress'))
      await click('Dừng thực nghiệm')
      await click('Xác nhận dừng')
      assert.equal(post.at(-1),'http://127.0.0.1:8000/api/tasks/test1/stop')
      await click('Về cấu hình')
      assert.ok(!button('Bắt đầu thực nghiệm').disabled)
    }
    assert.equal(post.length,6)
  }finally{
    await act(async()=>root.unmount())
    window.close()
  }
})
