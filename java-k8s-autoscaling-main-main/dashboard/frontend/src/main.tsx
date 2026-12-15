import {useState,useEffect,lazy,Suspense} from 'react'
import {createRoot} from 'react-dom/client'
import {LayoutDashboard,Boxes,SquareTerminal,ArrowUpRight,Flame,ChartNoAxesCombined,RefreshCw,Sun,Moon,Menu,X,Clock3,ChevronDown,ChevronRight,Layers3,Box,TriangleAlert,PanelLeft,Database} from 'lucide-react'
import '@fontsource-variable/inter'
import {get,demoEnv,sample,unavailable,type Environment,type Job,type Point} from './data'
import {Stats,Charts,Pods} from './Overview'
import {Manage,Jobs,Logs} from './Cluster'
import {Connection,Quality,useLive} from './Live'
import {FlaskConical,SlidersHorizontal} from 'lucide-react'
import {History} from 'lucide-react'
import './style.css'

const Setup=lazy(()=>import('./Setup').then(m=>({default:m.Setup})))
const Benchmark=lazy(()=>import('./Benchmark').then(m=>({default:m.Benchmark})))
const Results=lazy(()=>import('./Results').then(m=>({default:m.Results})))

const pages=[
  ['overview','Tổng quan',LayoutDashboard],['cluster','Quản lý cụm',Boxes],
  ['policies','Chính sách',SlidersHorizontal],['experiment','Thiết kế tải',FlaskConical],
  ['benchmark','Benchmark',Layers3],
  ['results','Kết quả',ChartNoAxesCombined],['history','Lịch sử',History],
  ['tasks','Nhật ký tác vụ',SquareTerminal]
] as const
const reason:Record<string,string>={backend:'Không kết nối được API tại 127.0.0.1:8000.',missing_context:'Chưa có context kind-autoscale-demo.',wrong_cluster:'Cấu hình không trỏ tới cụm thử nghiệm.',connection_failed:'Không kết nối được Kubernetes.'}
function App(){
  const [route,go]=useState(location.hash)
  const page=pages.find(p=>'#'+p[0]===route)??pages[0]
  const overview=page[0]==='overview'
  const [dark,theme]=useState(localStorage.theme==='dark')
  const [menu,toggle]=useState(false)
  const [collapsed,collapse]=useState(false)
  const [demo,switchMode]=useState(new URLSearchParams(location.search).get('demo')==='1')
  const [range,period]=useState(30)
  const [tick,refresh]=useState(0)
  const [env,update]=useState<Environment>()
  const [points,plot]=useState<Point[]>([])
  const [jobs,list]=useState<Job[]>([])
  const [job,open]=useState<Job>()
  const [loading,wait]=useState(true)
  const [stamp,stampAt]=useState('')
  const [offline,setOffline]=useState(false)
  const {frame,state}=useLive(overview&&!demo,range,tick)
  const live=overview&&!demo
  const cluster=(live?frame?.cluster:env?.cluster)??unavailable
  const series=live?frame?.points??[]:points
  const waiting=live?state==='waiting':loading
  const online=cluster.status==='connected'
  useEffect(()=>{
    const onNav=()=>{go(location.hash);toggle(false);window.scrollTo(0,0)}
    window.addEventListener('hashchange',onNav)
    return ()=>window.removeEventListener('hashchange',onNav)
  },[])
  useEffect(()=>{
    if(live)return
    let alive=true
    wait(true)
    const data=demo?Promise.resolve([demoEnv,sample(range),[]] as const):
      Promise.all([get<Environment>('/environment').catch(()=>undefined),Promise.resolve([]),get<Job[]>('/tasks').catch(()=>[])])
    data.then(([result,series,history])=>{
      if(!alive)return
      update(result);plot(result?.cluster.status==='connected'?[...series]:[]);list([...history])
      setOffline(!result);wait(false);stampAt(new Date().toLocaleTimeString('vi-VN'))
    })
    return ()=>{alive=false}
  },[range,tick,demo,route,live])
  function changeMode(){
    const url=new URL(location.href)
    if(demo)url.searchParams.delete('demo');else url.searchParams.set('demo','1')
    window.history.replaceState(null,'',url)
    update(undefined);plot([]);list([]);open(undefined);wait(true);switchMode(!demo)
  }
  return <div className={'app '+(dark?'dark ':'')+(collapsed?'small ':'')+(menu?'shown':'')}>
    <a className="skip-link" href={location.hash||'#overview'} onClick={e=>{e.preventDefault();document.getElementById('main-content')?.focus()}}>Đến nội dung chính</a>
    {menu&&<div className="shade" onClick={()=>toggle(false)}/>}
    <aside>
      <div className="brand row"><span><Layers3 size={26} strokeWidth={2.3}/></span><b>Scale<em>Lab</em></b><button className="mobile ml-auto" onClick={()=>toggle(false)} aria-label="Đóng menu"><X/></button></div>
      <nav>
        <label>Không gian làm việc</label>
        {pages.map(([id,name,Icon])=><a aria-current={page[0]===id?'page':undefined} className={page[0]===id?'selected':''} onClick={()=>toggle(false)} key={id} href={'#'+id} title={name}><Icon size={19}/><span>{name}</span></a>)}
        <label>Giám sát</label>
        <a href="http://127.0.0.1:3000" title="Grafana" target="_blank" rel="noreferrer"><ChartNoAxesCombined size={19}/><span>Grafana</span><ArrowUpRight className="ml-auto" size={15}/></a>
        <a href="http://127.0.0.1:9090" title="Prometheus" target="_blank" rel="noreferrer"><Flame size={19}/><span>Prometheus</span><ArrowUpRight className="ml-auto" size={15}/></a>
      </nav>
      <div className="bottom">
        <button className="row mode" title={demo?'Chuyển sang dữ liệu thật':'Xem dữ liệu mẫu'} onClick={changeMode}><Database size={18}/><span>Dữ liệu mẫu</span><i className={demo?'on':''}/></button>
        <div className="row ns"><Box size={21}/><div><b>autoscale-demo</b><small>Namespace · default</small></div></div>
      </div>
    </aside>
    <main>
      <header className="row">
        <button className="desktop" aria-label="Thu gọn menu" onClick={()=>collapse(!collapsed)}><PanelLeft size={19}/></button>
        <button className="mobile" aria-label="Menu" aria-expanded={menu} onClick={()=>toggle(true)}><Menu size={20}/></button>
        <span className="crumb">Dashboard</span><ChevronRight className="crumb" size={14}/><b>{page[1]}</b>
        <div className="ml-auto row">
          <button className={'badge '+(demo?'sample':'')} onClick={changeMode}><Database size={13}/>{demo?'Dữ liệu mẫu':'Dữ liệu thật'}</button>
          <button className="theme" aria-label="Đổi giao diện" onClick={()=>{localStorage.theme=dark?'light':'dark';theme(!dark)}}>{dark?<Sun size={19}/>:<Moon size={18}/>}</button>
        </div>
      </header>
      <div className="content" id="main-content" tabIndex={-1}>
        <div className="row between wrap heading">
          <div><h1>{overview?'Tổng quan hệ thống':page[1]}</h1>
          <div className="row meta wrap">{live&&<Connection state={state} at={frame?.at}/>}<span>{cluster.context}</span>
          <span>{demo?'Minh họa':waiting?'Đang kiểm tra':live&&state!=='live'?'Chưa xác minh':online?'Đã kết nối':'Chưa kết nối'}</span></div></div>
          <div className="row controls">
            {overview&&<label className="btn"><Clock3 size={16}/><select aria-label="Khoảng thời gian" value={range} onChange={e=>period(+e.target.value)}>{[15,30,60].map(n=><option key={n} value={n}>{n===60?'1 giờ':n+' phút'} qua</option>)}</select><ChevronDown size={15}/></label>}
            <button disabled={waiting} className="btn primary" onClick={()=>refresh(tick+1)}><RefreshCw className={waiting?'animate-spin':''} size={16}/>{page[0]==='cluster'?'Kiểm tra môi trường':'Làm mới'}</button>
          </div>
        </div>
        {!waiting&&!online&&<div className="notice row wrap"><TriangleAlert size={17}/>{reason[cluster.reason??'']??'Cụm không khả dụng. '+cluster.reason}<button onClick={changeMode}>Xem dữ liệu mẫu</button></div>}
        {live&&frame&&state!=='live'&&<div className="notice row"><TriangleAlert size={17}/>Đang hiển thị bản ghi gần nhất. Dashboard sẽ tự kết nối lại.</div>}
        {overview&&<><Stats cluster={cluster} points={series}/><Charts points={series} cluster={cluster}/>
          <Quality demo={demo} run={frame?.run}/></>}
        {page[0]==='cluster'&&<>{demo&&<div className="notice row wrap">Thao tác triển khai bị khóa trong chế độ mẫu.<button onClick={changeMode}>Dùng dữ liệu thật</button></div>}<Manage key={String(demo)} demo={demo} env={env} open={open}/></>}
        {(overview||page[0]==='cluster')&&<Pods cluster={cluster}/>}
        <Suspense fallback={<div className="notice" role="status">Đang tải trang…</div>}>
        {(page[0]==='policies'||page[0]==='experiment')&&<Setup key={page[0]+String(demo)} experiment={page[0]==='experiment'} demo={demo} cluster={cluster}/>}
        {page[0]==='benchmark'&&<Benchmark key={String(demo)} demo={demo} online={online} open={open}/>}
        {(page[0]==='results'||page[0]==='history')&&<Results key={page[0]+String(demo)+tick} history={page[0]==='history'} demo={demo} online={online}/>}
        {page[0]==='tasks'&&<Jobs jobs={jobs} open={open} demo={demo}/>}
        </Suspense>
        <footer>{live?<>Kubernetes · Prometheus · {range} phút · {series.length?'Mốc đo cuối '+new Date(series[series.length-1].time*1000).toLocaleTimeString('vi-VN'):'Chưa có chuỗi đo'}</>:
        <>{demo?'Dữ liệu minh họa · Không tác động đến cụm':offline?'Backend chưa kết nối':'Kubernetes · Prometheus'} · {loading?'Đang tải…':'Kiểm tra lúc '+stamp}</>}</footer>
      </div>
    </main>
    {job&&<Logs job={job} close={()=>{open(undefined);refresh(tick+1)}}/>}
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
