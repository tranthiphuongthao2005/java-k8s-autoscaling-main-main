import {test} from 'node:test'
import assert from 'node:assert/strict'
import {setTimeout as sleep} from 'node:timers/promises'
import {JSDOM} from 'jsdom'
import {createServer} from 'vite'
import {createElement} from 'react'

const origin='http://127.0.0.1:5173'
const api='http://127.0.0.1:8000/api'
const request=globalThis.fetch
async function read(path){
  const res=await request(api+path,{signal:AbortSignal.timeout(15000)})
  assert.ok(res.ok,path+' '+res.status)
  return res.json()
}
async function ready(){
  let cluster=await read('/cluster')
  // Re-applying the previous HPA resets ScalingActive until the next sync.
  const deadline=Date.now()+90000
  while(cluster.policies?.cpu?.status==='inactive'&&Date.now()<deadline){
    await sleep(3000)
    cluster=await read('/cluster')
  }
  assert.equal(cluster.context,'kind-autoscale-demo')
  assert.equal(cluster.namespace,'default')
  assert.equal(cluster.status,'connected')
  assert.equal(cluster.application.ready,1)
  assert.equal(cluster.policies.cpu.status,'active')
  assert.ok(!(await read('/tasks')).some(j=>j.status==='running'))
  return cluster
}

// This test sends real load. Ordinary npm test and node --test must stay offline.
test('CPU trial on kind: cancel during load, recover and inspect a complete run',
  {skip:process.env.SCALELAB_CLUSTER_TEST!=='1'},async()=>{
  const cluster=await ready()
  const {window}=new JSDOM('<div id="root"></div>',{url:origin+'/#experiment'})
  const host=window.document.getElementById('root')
  window.HTMLElement.prototype.getBoundingClientRect=()=>new window.DOMRect(0,0,480,210)
  Object.defineProperties(window.HTMLElement.prototype,{
    clientWidth:{value:480},clientHeight:{value:210},offsetWidth:{value:480},offsetHeight:{value:210}
  })
  Object.assign(globalThis,{window,document:window.document,localStorage:window.localStorage,
    ResizeObserver:class{observe(){} disconnect(){}}})
  const {createRoot}=await import('react-dom/client')
  const vite=await createServer({configFile:false,server:{middlewareMode:true,hmr:false,watch:null},
    optimizeDeps:{noDiscovery:true,include:[]},cacheDir:'node_modules/.vite-integration',esbuild:{jsx:'automatic'}})
  let root,owned
  const headers={Origin:origin,'X-Lab-Action':'confirm'}
  globalThis.fetch=async(url,options={})=>{
    assert.ok(url.startsWith(api+'/'))
    const res=await request(url,{...options,headers:{Origin:origin,...options.headers}})
    if(url===api+'/tasks/experiment'&&res.ok)owned=(await res.clone().json()).id
    return res
  }
  async function wait(label,check,seconds=20){
    const end=Date.now()+seconds*1000
    do{
      const value=await check()
      if(value)return value
      await sleep(250)
    }while(Date.now()<end)
    assert.fail(label+' '+host.textContent.slice(0,350))
  }
  function mount(component,props){
    root?.unmount()
    root=createRoot(host)
    root.render(createElement(component,props))
  }
  async function click(label){
    const button=await wait(label,()=>[...host.querySelectorAll('button')].find(
      el=>el.textContent.includes(label)&&!el.disabled))
    button.click()
  }
  const has=label=>host.textContent.includes(label)
  try{
    const {Setup}=await vite.ssrLoadModule('/src/Setup.tsx')
    const {Results}=await vite.ssrLoadModule('/src/Results.tsx')
    const {defaults}=await vite.ssrLoadModule('/src/config.ts')
    localStorage.setItem('scalelab.draft.v1.local',JSON.stringify({...defaults,policy:'cpu',
      profile:'custom',custom:{base:2,stages:[{seconds:30,target:2}]},cpuMillis:30}))
    for(const cancel of [true,false]){
      mount(Setup,{cluster,demo:false,experiment:true})
      await click('Bắt đầu thực nghiệm')
      await click('Xác nhận chạy')
      await wait('POST',()=>owned)
      console.log('Started',owned)
      await wait('load',()=>{
        assert.ok(!has('Về cấu hình'),host.textContent.slice(0,250))
        return has('Đang tạo tải')&&has('Trực tuyến')
      },180)
      if(cancel){
        mount(Setup,{cluster,demo:false,experiment:false})
        await wait('locked',()=>has('Chính sách đang khóa'))
        mount(Setup,{cluster,demo:false,experiment:true})
        await sleep(3500)
        await click('Dừng thực nghiệm')
        await click('Xác nhận dừng')
      }
      await wait('finished',()=>has('Về cấu hình'),120)
      const task=(await read('/tasks')).find(t=>t.id===owned)
      console.log(owned,task.status,task.step,task.error)
      assert.ok((cancel?['cancelled']:['passed','slo_failed']).includes(task.step))
      assert.ok(has(cancel?'Đã dừng':task.step==='passed'?'Đạt SLO':'Vi phạm SLO'))
      await click('Về cấu hình')
      await ready()
      if(!cancel){
        mount(Results,{history:true,demo:false,online:true})
        await click(owned.slice(0,8))
        await wait('details',()=>has('Số đo và đơn giá'))
        const result=JSON.parse(host.querySelector('details pre').textContent)
        assert.equal(result.run_id,owned)
        assert.ok(result.requests>0&&result.estimated_resource_cost>0)
        console.log(result.requests,result.latency_p95_ms,result.slo_violation_rate,result.estimated_resource_cost)
      }
      owned=undefined
    }
  }finally{
    root?.unmount()
    window.close()
    globalThis.fetch=request
    await vite.close()
    if(owned&&(await read('/tasks')).some(t=>t.id===owned&&t.status==='running')){
      await request(api+'/tasks/'+owned+'/stop',{method:'POST',headers})
    }
  }
})
