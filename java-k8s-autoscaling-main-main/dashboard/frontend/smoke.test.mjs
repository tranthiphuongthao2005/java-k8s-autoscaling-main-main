import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createServer} from 'vite'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'

const vite = await createServer({
  configFile:false, server:{middlewareMode:true,hmr:false,watch:null},
  optimizeDeps:{noDiscovery:true,include:[]}, cacheDir:'node_modules/.vite-test',
  esbuild:{jsx:'automatic'}
})
try {
  const {demoEnv,sample,unavailable}=await vite.ssrLoadModule('/src/data.ts')
  const {Stats,Pods,Charts}=await vite.ssrLoadModule('/src/Overview.tsx')
  const {Manage}=await vite.ssrLoadModule('/src/Cluster.tsx')
  const {Quality,Connection}=await vite.ssrLoadModule('/src/Live.tsx')
  const {Setup}=await vite.ssrLoadModule('/src/Setup.tsx')
  const {defaults,validate,preview,restore,exportConfig}=await vite.ssrLoadModule('/src/config.ts')
  const render=(component, props)=>renderToStaticMarkup(createElement(component,props))
  test('Both editors render without cluster writes',()=>{
    const policy=render(Setup,{experiment:false,demo:true,cluster:demoEnv.cluster})
    for (const label of ['HPA CPU','HPA RPS','Forecast','Đang chạy','Số Pod tối thiểu']) assert.ok(policy.includes(label))
    const load=render(Setup,{experiment:true,demo:false,cluster:unavailable})
    for(const label of ['Burst','Periodic','Ramp','Custom','Xem trước tải','560','Tải cấu hình JSON']) assert.ok(load.includes(label))
  })
  test('Fixed and Stress limits, stages and draft migration',()=>{
    const old=structuredClone(defaults)
    delete old.settings.fixed
    delete old.load.stress
    old.settings.cpu.target=55
    const d=restore(JSON.stringify(old))
    assert.equal(d.settings.cpu.target,55)
    d.policy='fixed'
    d.profile='stress'
    const plan=exportConfig(d)
    assert.deepEqual(plan.settings,{min:2,max:2})
    assert.deepEqual(plan.scenario.stages.map(s=>s.target),[2,7,12,12,2])
    assert.equal(preview(d).duration,100)
    d.settings.fixed={min:6,max:6}
    d.load.stress={base:2,peak:21,duration:121}
    d.cpuMillis=201
    assert.deepEqual(Object.keys(validate(d)).sort(),['cpuMillis','fixed.min','stress.duration','stress.peak'])
    assert.throws(()=>exportConfig(d))
  })
  test('All three presets match the stages in load-tests/test.js',()=>{
    const source=readFileSync(new URL('../../load-tests/test.js',import.meta.url),'utf8')
    for(const profile of ['burst','periodic','ramp']){
      const section=source.split(profile+': {')[1].split('preAllocatedVUs')[0]
      const original=Array.from(section.matchAll(/duration: '([0-9]+s)', target: ([0-9]+)/g),
        ([,duration,target])=>({duration,target:Number(target)}))
      const draft={...defaults,profile}
      assert.deepEqual(exportConfig(draft).scenario.stages,original)
      assert.equal(preview(draft).duration,140)
      for(const duration of [20,39,71,137,180]){
        const scaled=structuredClone(draft)
        scaled.load[profile].duration=duration
        assert.equal(preview(scaled).duration,duration)
        assert.ok(exportConfig(scaled).scenario.stages.every(s=>parseInt(s.duration)>0))
      }
    }
  })
  test('Policy validation rejects inverted replica limits, invalid thresholds and forecast windows',()=>{
    const d=structuredClone(defaults)
    d.settings.cpu.min=7
    d.settings.cpu.up=-1
    d.settings.requests.target=0
    d.settings.forecast.samples=1
    d.settings.forecast.horizon=0
    assert.deepEqual(Object.keys(validate(d)).sort(),['cpu.max','cpu.up','forecast.horizon','forecast.samples','requests.target'])
    assert.throws(()=>exportConfig(d))
  })
  test('Reject empty inputs, excessive work, invalid SLOs and invalid stage durations',()=>{
    const d=structuredClone(defaults)
    d.load.burst.peak=d.load.burst.base
    d.load.periodic.duration=181
    d.cpuMillis=2001
    d.latencyMs=NaN
    d.errorPct=0
    d.violationPct=101
    d.custom.stages=[{seconds:0,target:-1}]
    const errors=validate(d)
    for(const field of ['burst.peak','periodic.duration','cpuMillis','latencyMs','errorPct','violationPct','stages','seconds0','target0'])
      assert.ok(errors[field],field)
    d.custom.stages=Array(13).fill({target:3,seconds:10})
    assert.ok(validate(d).stages)
  })
  test('Custom draft round-trips and exports selected settings with SLO fractions',()=>{
    const d=structuredClone(defaults)
    d.policy='forecast'
    d.settings.forecast.samples=9
    d.profile='custom'
    d.custom={base:2,stages:[{seconds:30,target:6},{seconds:20,target:0}]}
    d.errorPct=0.5
    assert.deepEqual(restore(JSON.stringify(d)),d)
    assert.equal(restore('{'),defaults)
    assert.equal(restore('{"policy":"other"}'),defaults)
    const out=exportConfig(d)
    assert.equal(out.settings.samples,9)
    assert.equal(out.slo.errorRate,0.005)
    assert.equal(out.slo.violationRate,0.05)
    assert.equal(preview(d).requests,180)
    assert.equal(preview(d).duration,50)
  })
  test('SLO distinguishes missing measurements, zero and demo',()=>{
    assert.match(render(Quality,{demo:false}),/Chưa có lượt/)
    assert.match(render(Quality,{demo:true}),/Minh họa/)
    const run={policy:'cpu',profile:'burst',status:'passed',start:1,end:141,rate:0,cost:null,p95:115}
    const html=render(Quality,{demo:false,run})
    assert.match(html,/0,000 /)
    assert.match(html,/— /)
    assert.match(html,/140 giây/)
    assert.match(render(Connection,{state:'stale',at:1}),/Dữ liệu cũ/)
  })
  test('Sample data renders policy and four pods',()=>{
    const props={cluster:demoEnv.cluster,points:sample(30)}
    assert.match(render(Stats,props),/GiB/)
    assert.match(render(Charts,props),/HPA RPS/)
    assert.equal(render(Pods,props).match(/Running/g).length,4)
  })
  test('Sample mode disables all three management actions',()=>{
    assert.equal(render(Manage,{env:demoEnv,demo:true}).match(/disabled=/g).length,3)
  })
  test('Missing cluster never renders sample metrics',()=>{
    const props={cluster:unavailable,points:[]}
    assert.match(render(Stats,props),/—/)
    assert.doesNotMatch(render(Pods,props),/Running/)
    assert.match(render(Charts,props),/Chưa có dữ liệu/)
  })
} finally {
  await vite.close()
}
