import test from 'node:test'
import assert from 'node:assert/strict'
import {JSDOM} from 'jsdom'
import {createServer} from 'vite'

test('App loads every lazy page in sample mode and keyboard skip keeps the route',async()=>{
  const {window}=new JSDOM('<div id="root"></div>',{url:'http://127.0.0.1:5173/?demo=1#overview'})
  window.scrollTo=()=>{}
  // jsdom has no layout. Match the chart sizes used by the component tests.
  window.HTMLElement.prototype.getBoundingClientRect=()=>new window.DOMRect(0,0,480,210)
  Object.defineProperties(window.HTMLElement.prototype,{
    clientWidth:{value:480},clientHeight:{value:210},offsetWidth:{value:480},offsetHeight:{value:210}
  })
  Object.assign(globalThis,{window,document:window.document,location:window.location,
    localStorage:window.localStorage,ResizeObserver:class{observe(){} disconnect(){}},
    EventSource:class{addEventListener(){} close(){}}})
  globalThis.fetch=()=>{throw new Error('Sample navigation must not call API')}
  const vite=await createServer({configFile:false,server:{middlewareMode:true,hmr:false,watch:null},
    optimizeDeps:{noDiscovery:true,include:[]},cacheDir:'node_modules/.vite-navigation',esbuild:{jsx:'automatic'}})
  async function wait(check){
    const end=Date.now()+10000
    while(Date.now()<end){
      if(check())return
      await new Promise(resolve=>setTimeout(resolve,20))
    }
    assert.fail(window.document.body.textContent.slice(-500))
  }
  try{
    await vite.ssrLoadModule('/src/main.tsx')
    for(const [route,title] of [['policies','Chính sách'],['experiment','Thiết kế tải'],
      ['benchmark','Benchmark'],['results','Kết quả'],['history','Lịch sử']]){
      window.location.hash=route
      await wait(()=>document.querySelector('h1')?.textContent===title&&
        !document.querySelector('.content')?.textContent.includes('Đang tải trang'))
      assert.equal(document.querySelector('nav [aria-current=page]')?.getAttribute('href'),'#'+route)
      document.querySelector('.skip-link').click()
      assert.equal(window.location.hash,'#'+route)
      assert.equal(document.activeElement.id,'main-content')
    }
  }finally{await vite.close();window.close()}
})

