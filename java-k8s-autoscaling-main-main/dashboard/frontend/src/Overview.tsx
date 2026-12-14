import { useState } from 'react'
import { AreaChart,Area,CartesianGrid,Line,ComposedChart,ResponsiveContainer,Tooltip,XAxis,YAxis } from 'recharts'
import { Boxes, Cpu, MemoryStick, Activity, Network, AudioLines, BrainCircuit, SlidersHorizontal, ChevronRight, CircleCheck, Search, Server, RadioTower } from 'lucide-react'
import { clock,num,type Cluster,type Metric,type Point } from './data'

const cards = [
  ['pods','Pod sẵn sàng',Boxes,'#07997c','',0],
  ['cpu','CPU sử dụng',Cpu,'#537fe7','core',2],
  ['ram','RAM sử dụng',MemoryStick,'#9170e5','GiB',2],
  ['rps','Lưu lượng',Activity,'#ed9136','req/s',1],
] as const
const policies=[
  ['cpu','HPA CPU','Theo mức sử dụng CPU',Cpu],
  ['requests','HPA RPS','Theo số yêu cầu mỗi giây',AudioLines],
  ['forecast','Forecast','Dự báo tải',BrainCircuit]
] as const
const statusText:Record<string,string>={active:'Đang chạy',ready:'Sẵn sàng',absent:'Chưa bật',inactive:'Chờ metric',not_ready:'Chưa sẵn sàng'}

export function Stats({cluster,points}:{cluster:Cluster;points:Point[]}){
  const app=cluster.application
  const last=points.at(-1)
  return <div className="metrics">{cards.map(([key,title,Icon,color,unit,digits])=>{
    const value=key==='pods'?app?.ready:last?.[key]
    return <article className="panel stat" key={key}>
      <div className="row"><span className="icon" style={{color}}><Icon size={18}/></span>{title}</div>
      <div className="row between">
        <strong>{num(value,digits)}<small>{key==='pods'? ' / '+num(app?.desired):' '+unit}</small></strong>
        {points.some(p=>p[key]!=null)&&<div className="spark"><ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points.slice(-28)} margin={{left:1,right:1,top:4,bottom:0}}>
            <defs><linearGradient id={key} x1="0" y1="0" x2="0" y2="1"><stop stopColor={color} stopOpacity=".23"/><stop offset="1" stopColor={color} stopOpacity="0"/></linearGradient></defs>
            <YAxis hide domain={['dataMin - 0.1','dataMax']}/><Area dataKey={key} type={key==='pods'?'stepAfter':'monotone'} stroke={color} strokeWidth={2} fill={'url(#'+key+')'} isAnimationActive={false}/>
          </AreaChart></ResponsiveContainer></div>}
      </div>
      <div className="note">{key==='pods'?'Hiện tại '+num(app?.current)+' · Mong muốn '+num(app?.desired):value==null?'Chưa có dữ liệu':key==='rps'?'Trung bình 30 giây':key==='cpu'?'Tổng CPU · 1 phút':'Bộ nhớ đang dùng'}</div>
    </article>
  })}</div>
}

export function Charts({points,cluster}:{points:Point[];cluster:Cluster}){
  const [hidden,setHidden]=useState<Metric|null>(null)
  const online=cluster.status==='connected'
  return <div className="charts">
    <section className="panel chart">
      <div className="row between wrap"><h2>Lưu lượng và số Pod</h2><div className="row legend">
        {(['rps','pods'] as const).map(k=><button key={k} className={hidden===k?'dim':''} aria-pressed={hidden!==k} onClick={()=>setHidden(hidden===k?null:k)}><i style={{background:k==='rps'?'var(--green)':'#9273eb'}}/>{k==='rps'?'RPS':'Pod Ready'}</button>)}
      </div></div>
      {points.some(p=>p.rps!=null||p.pods!=null)?<div className="plot"><ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={points} margin={{left:-28,right:-26,top:12,bottom:0}}>
          <defs><linearGradient id="flow" x1="0" x2="0" y1="0" y2="1"><stop stopColor="var(--green)" stopOpacity=".24"/><stop offset="1" stopColor="var(--green)" stopOpacity=".015"/></linearGradient></defs>
          <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="4 4"/>
          <XAxis dataKey="time" tickFormatter={t=>clock(t*1000)} interval="preserveStartEnd" minTickGap={36} tickMargin={10} axisLine={false} tickLine={false}/>
          <YAxis yAxisId="left" axisLine={false} tickLine={false} tickMargin={9}/>
          <YAxis yAxisId="right" orientation="right" allowDecimals={false} domain={[0,(max:number)=>Math.max(5,max)]} axisLine={false} tickLine={false} tickMargin={9}/>
          <Tooltip labelFormatter={t=>clock(Number(t)*1000)} formatter={(v,n)=>[num(Number(v),n==='RPS'?2:0),n]} contentStyle={{background:'var(--panel)',border:'1px solid var(--border)',borderRadius:10}}/>
          <Area hide={hidden==='rps'} yAxisId="left" dataKey="rps" name="RPS" stroke="var(--green)" fill="url(#flow)" type="monotone" strokeWidth={2.6} isAnimationActive={false}/>
          <Line hide={hidden==='pods'} yAxisId="right" dataKey="pods" name="Pod Ready" type="stepAfter" stroke="#9273eb" strokeWidth={2.2} strokeDasharray="6 4" dot={false} isAnimationActive={false}/>
        </ComposedChart></ResponsiveContainer></div>:<div className="empty"><RadioTower/><b>Chưa có dữ liệu Prometheus</b><a href="#cluster">Kiểm tra kết nối <ChevronRight size={15}/></a></div>}
    </section>
    <section className="panel policy">
      <h2>Chính sách co giãn</h2>
      {policies.map(([key,label,sub,Icon])=>{
        const status=cluster.policies?.[key]?.status
        const active=status==='active'||status==='ready'
        return <div key={key} title={status?statusText[status]:'Chưa kết nối'} className={'row policyrow '+(active?'active':'')}>
          <span className="icon"><Icon size={19}/></span><div><b>{label}</b><div className="note">{sub}</div></div>
          {active?<CircleCheck size={18} className="ml-auto"/>:<span className="ml-auto note">{online?statusText[status??'']:'—'}</span>}
        </div>
      })}
      <a className="footlink row" href="#policies"><SlidersHorizontal size={16}/> Cấu hình chính sách <ChevronRight className="ml-auto" size={17}/></a>
    </section>
  </div>
}

export function Pods({cluster}:{cluster:Cluster}){
  const [search,setSearch]=useState('')
  const pods=cluster.pods?.filter(p=>p.name.includes(search.trim().toLowerCase()))
  return <section className="panel pods">
    <div className="row between wrap"><h2 className="row">Danh sách Pod <span className="count">{cluster.pods?.length??'—'}</span></h2>
      <label className="row input"><Search size={16}/><input type="search" placeholder="Tìm Pod..." aria-label="Tìm Pod" value={search} onChange={e=>setSearch(e.target.value)}/></label></div>
    {pods?.length?<div className="overflow-x-auto"><table><thead><tr><th>Tên Pod</th><th>Trạng thái</th><th>Sẵn sàng</th><th>Khởi động lại</th><th>Namespace</th></tr></thead>
      <tbody>{pods.map(p=><tr key={p.name}><td><div className="row"><Server size={16}/>{p.name}</div></td><td><span className={'badge '+(p.phase==='Running'?'good':'warn')}><i/>{p.phase}</span></td><td>{p.ready?'Có':'Chưa'}</td><td>{p.restarts}</td><td>{cluster.namespace}</td></tr>)}</tbody></table></div>:
      <div className="empty"><Network/>{cluster.pods?.length?'Không tìm thấy Pod phù hợp':cluster.pods?'Chưa có Pod':'Chưa kết nối với cụm Kubernetes'}</div>}
  </section>
}
