import test from 'node:test'
import assert from 'node:assert/strict'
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
  const render=(component, props)=>renderToStaticMarkup(createElement(component,props))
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
