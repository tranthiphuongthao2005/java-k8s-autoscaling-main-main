import { createElement, useEffect, useState } from 'react'
import { Hammer, Rocket, Settings2, X, ChevronRight, TerminalSquare } from 'lucide-react'
import {get,api,type Environment,type Job} from './data'

const actions=[
  ['setup','Thiết lập môi trường','Cài hệ thống giám sát, k6 Operator và triển khai ứng dụng lên kind.',Settings2],
  ['deploy','Triển khai ứng dụng','Áp dụng cấu hình Kubernetes với image có sẵn trên cụm.',Rocket],
  ['rebuild','Build và triển khai lại','Build lại image Spring Boot, nạp vào kind và khởi động lại ứng dụng.',Hammer]
] as const
const states:Record<string,string>={missing:'Chưa cài',installed:'Đã cài',unavailable:'Không khả dụng',ready:'Sẵn sàng',missing_data:'Thiếu dữ liệu',timeout:'Quá thời gian',unreachable:'Mất kết nối',not_found:'Không tìm thấy',running:'Đang chạy',failed:'Thất bại',succeeded:'Thành công'}
Object.assign(states,{passed:'Đạt SLO',slo_failed:'Vi phạm SLO',cancelled:'Đã dừng',missing_data:'Thiếu dữ liệu',infrastructure_error:'Lỗi hạ tầng'})
Object.assign(states,{paused:'Tạm dừng',interrupted:'Gián đoạn'})
export function Manage({env,demo,open}:{env?:Environment;demo:boolean;open:(job:Job)=>void}){
  const [action,select]=useState<typeof actions[number]>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function start(){
    if(!action||demo||busy)return
    setBusy(true)
    try{open(await get<Job>('/tasks/'+action[0],true));select(undefined)}
    catch(e){setError(String(e))}
    finally{setBusy(false)}
  }
  const services:Record<string,string|undefined>={
    'Docker Engine':env?.docker_engine,'Metrics Server':env?.cluster.metrics_server,'Prometheus Adapter':env?.cluster.adapter,
    'Spring Boot · 8080':env?.services.spring_boot.status,'Prometheus · 9090':env?.services.prometheus.status,'Grafana · 3000':env?.services.grafana.status
  }
  return <>
    <div className="actions">{actions.map(a=><section key={a[0]} className="panel">
      <span className="icon">{createElement(a[3],{size:20})}</span>
      <p>{a[2]}</p><button disabled={demo||!env} className="btn" onClick={()=>{setError('');select(a)}}>{a[1]}<ChevronRight size={16}/></button>
    </section>)}</div>
    <div className="checks">{[services,env?.tools??{}].map((list,i)=><section className="panel" key={i}>
      <h2>{i?'Công cụ trên máy':'Dịch vụ'}</h2>
      {Object.entries(list).map(([key,status])=><div className="row between" key={key}>{key}<span className={'badge '+(!status?'':status==='ready'||status==='installed'?'good':'warn')}>{status?states[status]||status:'Chưa kiểm tra'}</span></div>)}
      {!Object.keys(list).length&&<p>Chưa có dữ liệu từ backend.</p>}
    </section>)}</div>
    {action&&!demo&&<div className="overlay"><div role="dialog" aria-modal="true" className="panel dialog">
      <h2>{action[1]}?</h2><p>{action[2]} Thao tác này sẽ thay đổi cụm <b>kind-autoscale-demo</b> và có thể làm gián đoạn dịch vụ.</p>
      {error&&<p role="alert">{error}</p>}<div className="row justify-end"><button disabled={busy} className="btn" onClick={()=>select(undefined)}>Hủy</button><button disabled={busy} className="btn primary" onClick={start}>Xác nhận</button></div>
    </div></div>}
  </>
}
export function Logs({job,close}:{job:Job;close:()=>void}){
  const [lines,set]=useState<string[]>([])
  const [status,finish]=useState(job.status)
  useEffect(()=>{
    const stream=new EventSource(api+'/tasks/'+job.id+'/logs')
    stream.addEventListener('log', e=>set(old=>[...old.slice(-499),JSON.parse(e.data).message]))
    stream.addEventListener('done', e=>{finish(JSON.parse(e.data).status);stream.close()})
    stream.onopen=()=>finish('running')
    stream.onerror=()=>finish(stream.readyState===EventSource.CLOSED?'Mất kết nối nhật ký':'Đang kết nối lại')
    return ()=>stream.close()
  },[job.id])
  return <div className="overlay"><div role="dialog" aria-modal="true" className="panel dialog wide">
    <div className="row between"><h2>{job.action==='experiment'?'Thực nghiệm':job.action} · {states[status]||status}</h2><button aria-label="Đóng" onClick={close}><X/></button></div>
    <pre ref={node=>{if(node)node.scrollTop=node.scrollHeight}}>{lines.join('\n')||'Đang đọc nhật ký…'}</pre>
  </div></div>
}
export function Jobs({jobs,open,demo}:{jobs:Job[];open:(job:Job)=>void;demo:boolean}){
  return <section className="panel jobs">{jobs.length?jobs.map(j=><button className="row" key={j.id} onClick={()=>open(j)}>
    <TerminalSquare size={18}/>{j.action==='experiment'?'Thực nghiệm':j.action==='benchmark'?'Benchmark':actions.find(a=>a[0]===j.action)?.[1]} · {new Date(j.started_at).toLocaleString('vi-VN')}<span className="ml-auto">{states[j.status]??j.status}</span><ChevronRight size={16}/></button>):
    <div className="empty"><TerminalSquare/>{demo?'Chế độ mẫu không chạy tác vụ':'Chưa có tác vụ trong phiên này'}</div>}</section>
}
