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
const {progress,RunPanel}=await vite.ssrLoadModule('/src/RunPanel.tsx')
const {defaults,exportConfig}=await vite.ssrLoadModule('/src/config.ts')
const {demoEnv}=await vite.ssrLoadModule('/src/data.ts')
const {Benchmark,remaining}=await vite.ssrLoadModule('/src/Benchmark.tsx')
const {Results}=await vite.ssrLoadModule('/src/Results.tsx')
const {Comparison}=await vite.ssrLoadModule('/src/Comparison.tsx')
const {ForecastAccuracy}=await vite.ssrLoadModule('/src/ForecastAccuracy.tsx')
const {Recovery}=await vite.ssrLoadModule('/src/Recovery.tsx')
await vite.close()

test('Recovery renders a separate post-load window and missing time without inventing zero',async()=>{
  const host=document.getElementById('root')
  const root=createRoot(host)
  const trace={load_start:100,load_end:140,seconds:60,step:5,points:[100,140,200].map(time=>({time,ready:2,desired:2,rps:0})),
    summary:{reason:'pending',ready_delay_s:15,recovery_delay_s:null,cost_usd:0.0003,pod_minutes:2,rise:110,fall:130,baseline:1}}
  try{
    await act(async()=>root.render(createElement(Recovery,{trace})))
    assert.match(host.textContent,/60 giây sau tải/)
    assert.match(host.textContent,/0,000300/)
    assert.equal(host.querySelectorAll('strong')[1].textContent,'—')
    assert.match(host.textContent,/Chưa quan sát/)
    const job={status:'running',step:'recovering',phase_at:new Date(0).toISOString(),current:0,rows:[{seconds:40,recovery:60}],batch:{cooldown:0}}
    assert.equal(remaining(job,15000),45)
    assert.equal(exportConfig(defaults).recoverySeconds,undefined)
    assert.equal(exportConfig({...defaults,recoverySeconds:120}).recoverySeconds,120)
  }finally{await act(async()=>root.unmount())}
})

test('Forecast chart uses target times and distinguishes missing measurements from zero',async()=>{
  const host=document.getElementById('root')
  const root=createRoot(host)
  try{
    await act(async()=>root.render(createElement(ForecastAccuracy,{trace:null})))
    assert.match(host.textContent,/chưa có dữ liệu/)
    const points=[{origin_ms:10000,target_ms:20000,predicted:3,actual:0},
                  {origin_ms:20000,target_ms:30000,predicted:4,actual:null}]
    await act(async()=>root.render(createElement(ForecastAccuracy,{trace:{points,horizon_s:10,count:1,mae:3,rmse:3}})))
    assert.match(host.textContent,/1 \/ 2/)
    assert.equal(host.querySelector('tbody tr td:nth-child(2)').textContent,new Date(20000).toLocaleTimeString('vi-VN',{hour12:false}))
    assert.equal(host.querySelector('tbody tr td:nth-child(4)').textContent,'0,000')
    assert.equal(host.querySelector('tbody tr:last-child td:nth-child(4)').textContent,'—')
  }finally{await act(async()=>root.unmount())}
})

test('Comparison charts, savings, ranking and insufficient data',async()=>{
  const host=document.getElementById('root')
  const root=createRoot(host)
  const groups=['cpu','requests'].map((policy,i)=>({policy,profile:'burst',group:policy,rank:2-i,
    valid:3,passed:3,estimated_resource_cost:i?0.0003:0.0004,saving_pct:i?25:0,resource_runs:0}))
  const set={id:'example',groups:['cpu','requests'],missing:[],required:3,status:'ready',
    slo:{latencyMs:500,errorRate:0.01,violationRate:0.05}}
  let selected
  async function render(status){
    await act(async()=>root.render(createElement(Comparison,{sets:[{...set,status}],groups,
      visible:groups,source:()=> 'Benchmark',inspect:id=>{selected=id}})))
  }
  try{
    await render('ready')
    for(const ext of ['csv','json','pdf'])assert.ok(host.querySelector('a[href$="/export/example/'+ext+'"]'))
    assert.match(host.textContent,/Hạng nhất · HPA RPS/)
    assert.equal(host.querySelectorAll('figure').length,10)
    assert.match(host.querySelectorAll('figure')[1].textContent,/25,00/)
    await act(async()=>host.querySelector('button').click())
    assert.equal(selected,'requests')
    for(const status of ['single','none','incomplete']){
      await render(status)
      assert.doesNotMatch(host.textContent,/Hạng nhất|#1/)
    }
  }finally{await act(async()=>root.unmount())}
})

test('Results drill down, logs, download and confirmed single run with original plan',async()=>{
  const host=document.getElementById('root')
  const root=createRoot(host)
  const plan=exportConfig(defaults)
  const run={id:'run123',source:'single',group:'g1',started:new Date().toISOString(),
    policy:'cpu',profile:'burst',status:'passed',files:['resources'],plan}
  const groups=[{...run,valid:2,passed:1,latency_p95_ms:42,http_error_rate:0,slo_violation_rate:0.01,pod_minutes:3,estimated_resource_cost:0.00045}]
  let posted
  globalThis.fetch=async(url,options)=>{
    if(options.method==='POST'){
      posted=JSON.parse(options.body)
      return Response.json({id:'new'})
    }
    if(url.endsWith('run123'))return Response.json({record:run,logs:[{at:run.started,message:'k6 finished'}]})
    return Response.json({groups,history:[run]})
  }
  async function click(text){
    const button=[...host.querySelectorAll('button')].find(b=>b.textContent.includes(text))
    assert.ok(button&&!button.disabled,text)
    await act(async()=>button.click())
  }
  try{
    await act(async()=>root.render(createElement(Results,{history:false,demo:false,online:true})))
    assert.match(host.textContent,/1 \/ 2/)
    assert.ok(host.querySelector('a[href$="/export/all/pdf"]'))
    await click('HPA CPU')
    await click('run123')
    assert.match(host.textContent,/k6 finished/)
    assert.ok(host.querySelector('a').href.endsWith('/run123/files/resources'))
    await click('Chạy lại')
    assert.equal(posted,undefined)
    await click('Xác nhận chạy')
    assert.deepEqual(posted,plan)
  }finally{await act(async()=>root.unmount())}
})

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
    const toggle=[...host.querySelectorAll('label')].find(l=>l.textContent.includes('Thực nghiệm mở rộng')).querySelector('input')
    assert.doesNotMatch(host.textContent,/12 lượt tuần tự/)
    await act(async()=>toggle.click())
    assert.match(host.textContent,/12 lượt tuần tự/)
    assert.match(host.textContent,/Fixed Replicas giữ 2 Pod/)
    assert.match(host.textContent,/Stress đạt đỉnh 12 RPS/)
    await act(async()=>toggle.click())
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

test('Benchmark controls target the same campaign and retry only the failed cell',async()=>{
  const host=document.getElementById('root')
  const root=createRoot(host)
  const plan=exportConfig(defaults)
  const rows=[1,2].map(repeat=>({policy:'cpu',profile:'burst',repeat,status:'pending',seconds:140}))
  rows[0].status='missing_data'
  const job={id:'batch1',action:'benchmark',batch:{plans:[plan],repeats:2,cooldown:60},
    rows,status:'missing_data',current:0,step:'missing_data',phase_at:new Date().toISOString()}
  const calls=[]
  globalThis.fetch=async(url,options)=>{
    if(options.method!=='POST')return Response.json([job])
    const action=url.split('/tasks/')[1]
    calls.push(action)
    if(action==='batch1/retry/0'){rows[0].status='passed';job.status='paused'}
    if(action==='batch1/resume'){job.current=1;job.status='running';job.step='cooldown'}
    if(action==='batch1/pause')job.status='paused'
    if(action==='batch1/stop')job.status='cancelled'
    return Response.json(job)
  }
  async function click(name){
    const button=[...host.querySelectorAll('button')].find(b=>b.textContent===name)
    assert.ok(button&&!button.disabled,name)
    await act(async()=>button.click())
  }
  try{
    await act(async()=>root.render(createElement(Benchmark,{demo:false,online:true})))
    await click('Chạy lại lượt 1')
    await click('Tiếp tục')
    await click('Tạm dừng')
    await click('Dừng đợt')
    assert.equal(calls.length,3)
    await click('Xác nhận dừng')
    assert.deepEqual(calls,['batch1/retry/0','batch1/resume','batch1/pause','batch1/stop'])
  }finally{await act(async()=>root.unmount())}
})

test('Failed trials show the cause and allow returning without another stop',async()=>{
  const host=document.getElementById('root')
  const root=createRoot(host)
  let closed=0
  try{
    for(const [status,error,label] of [
      ['missing_data','Prometheus cannot see the deployment','Thiếu dữ liệu'],
      ['infrastructure_error','ConfigException','Lỗi hạ tầng'],
      ['infrastructure_error','k6 exited with code 7','Lỗi hạ tầng']
    ]){
      const job={id:'failed-trial',plan:exportConfig(defaults),status,step:status,error}
      await act(async()=>root.render(createElement(RunPanel,{job,dismiss:()=>closed++})))
      assert.equal(host.querySelector('.run-step [role=status]').textContent,label)
      assert.equal(host.querySelector('[role=alert]').textContent,error)
      assert.doesNotMatch(host.textContent,/Dừng thực nghiệm|Đạt SLO/)
      await act(async()=>host.querySelector('button.primary').click())
    }
    assert.equal(closed,3)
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
