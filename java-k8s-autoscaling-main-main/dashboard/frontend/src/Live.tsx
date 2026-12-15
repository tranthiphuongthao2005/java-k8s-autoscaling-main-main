import {useEffect,useState} from 'react'
import {Timer,ShieldCheck,Coins} from 'lucide-react'
import {api,num,type Cluster,type Point} from './data'

type Run = {
  id?:string; slo?:{latencyMs:number;errorRate:number;violationRate:number}|null
  status:string; profile:string; policy:string; start:number; end:number
  p95:number|null; rate:number|null; cost:number|null
}
type Frame = {cluster:Cluster;points:Point[];run:Run|null;at:number}
type State = 'waiting'|'live'|'reconnecting'|'stale'
const labels={waiting:'Đang kết nối',live:'Trực tuyến',reconnecting:'Đang kết nối lại',stale:'Dữ liệu cũ'}
const states:Record<string,string>={passed:'Đạt SLO',slo_failed:'Vi phạm SLO',running:'Tạm tính',collecting:'Đang tổng hợp',
  recovering:'Đo hồi phục',
  missing_data:'Thiếu dữ liệu',infrastructure_error:'Lỗi hạ tầng',cancelled:'Đã hủy',stale:'Dữ liệu cũ'}
const time=(value:number)=>new Date(value*1000).toLocaleTimeString('vi-VN')
const date=(value:number)=>new Date(value*1000).toLocaleDateString('vi-VN')

export function useLive(enabled:boolean,minutes:number,tick:number){
  const [frame,setFrame]=useState<Frame>()
  const [state,setState]=useState<State>('waiting')
  useEffect(()=>{
    setFrame(undefined)
    setState('waiting')
    if(!enabled)return
    let source:EventSource
    let retry:number|undefined
    let last=Date.now(), attempt=last
    function connect(){
      attempt=Date.now()
      source=new EventSource(api+'/live/'+minutes)
      source.addEventListener('snapshot',event=>{
        const next:Frame=JSON.parse(event.data)
        last=Date.now()
        setFrame(next)
        setState(last-next.at*1000>25000?'stale':'live')
      })
      source.onerror=()=>{
        setState(Date.now()-last>25000?'stale':'reconnecting')
        if(source.readyState===EventSource.CLOSED)retry=window.setTimeout(connect,3000)
      }
    }
    connect()
    const watchdog=window.setInterval(()=>{
      if(Date.now()-last>25000){
        setState('stale')
        if(Date.now()-attempt>30000&&source.readyState!==EventSource.CLOSED){
          source.close()
          connect()
        }
      }
    },5000)
    return ()=>{window.clearInterval(watchdog);window.clearTimeout(retry);source.close()}
  },[enabled,minutes,tick])
  return {frame,state}
}

export function Connection({state,at}:{state:State;at?:number}){
  return <span role="status" className={'badge '+(state==='live'?'good':'warn')}>
    <i/>{labels[state]}{at?' · '+time(at):''}
  </span>
}

export function Quality({run,demo}:{run?:Run|null;demo:boolean}){
  const [example]=useState<Run>(()=>{
    const end=Math.floor(Date.now()/1000)
    return {status:'passed',profile:'burst',policy:'requests',start:end-140,end,p95:119.98,rate:0,cost:0.000675}
  })
  const data=demo?example:run
  const policy=data?.policy==='requests'?'HPA RPS':data?.policy==='cpu'?'HPA CPU':data?.policy==='fixed'?'Fixed Replicas':'Forecast'
  const pending=data?.status==='running'||data?.status==='collecting'
  return <section className="panel quality">
    <div className="row between wrap">
      <h2>Chất lượng dịch vụ và chi phí</h2>
      {data&&<div className="row wrap"><span className="note">{policy} · {data.profile}</span>
        <span className={'badge '+(data.status==='passed'?'good':pending?'':'warn')}>{states[data.status]??data.status}</span></div>}
    </div>
    <div className="quality-grid">
      <div><div className="row"><Timer size={17}/>Độ trễ P95</div><strong>{num(data?.p95,2)} <small>ms</small></strong><div className="note">k6 · Mục tiêu &lt; {data?.slo?.latencyMs??500} ms</div></div>
      <div><div className="row"><ShieldCheck size={17}/>Vi phạm SLO</div><strong>{num(data?.rate==null?null:data.rate*100,3)} <small>%</small></strong><div className="note">k6 · Mục tiêu &lt; {((data?.slo?.violationRate??0.05)*100).toLocaleString('vi-VN')}%</div></div>
      <div title="0,009 USD cho mỗi giờ replica mong muốn"><div className="row"><Coins size={17}/>Chi phí tích lũy</div><strong>{num(data?.cost,6)} <small>USD</small></strong><div className="note">Prometheus · 0,009 USD/replica-giờ</div></div>
    </div>
    <div className="note quality-source">{data?
      (demo?'Minh họa':pending?'Lượt hiện tại':'Lượt gần nhất')+' · '+date(data.start)+' · '+time(data.start)+' – '+time(data.end)+' · '+Math.round(data.end-data.start)+' giây'+(pending?' · Cập nhật tạm tính':''):
      'Chưa có lượt k6 local để tính SLO và chi phí. Các chỉ số này được tính riêng cho từng lượt chạy.'}</div>
  </section>
}
