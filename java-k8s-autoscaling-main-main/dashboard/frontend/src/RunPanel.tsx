import {useEffect,useState} from 'react'
import {Activity,Square,TerminalSquare,CheckCircle,TriangleAlert} from 'lucide-react'
import {type Draft,exportConfig,policies,profiles} from './config'
import {api,get,type Job} from './data'
import {Logs} from './Cluster'
import {Charts} from './Overview'
import {Quality,useLive,Connection} from './Live'

type Plan=ReturnType<typeof exportConfig>
export type Trial=Job & {plan:Plan;load_started_at:string|null;load_ended_at?:string;stopping:boolean}
const labels:Record<string,string>={
  recovering:'Đang đo hồi phục sau tải',
  Starting:'Đang khởi tạo',checking:'Kiểm tra môi trường',resetting:'Đưa về 1 Pod và chờ tải ổn định',
  activating:'Kích hoạt chính sách',running:'Đang tạo tải',collecting:'Đang tổng hợp kết quả',
  restoring:'Khôi phục chính sách ban đầu',passed:'Đạt SLO',slo_failed:'Vi phạm SLO',
  cancelled:'Đã dừng',missing_data:'Thiếu dữ liệu',infrastructure_error:'Lỗi hạ tầng',failed:'Không thể chạy'
}

export function progress(plan:Plan,elapsed:number){
  const durations=plan.scenario.stages.map(s=>parseInt(s.duration))
  const total=durations.reduce((a,b)=>a+b,0)
  const second=Math.max(0,Math.min(total,Math.floor(elapsed)))
  let cursor=0
  const index=durations.findIndex(duration=>(cursor+=duration)>second)
  return {total,second,index,remaining:total-second,percent:100*second/total}
}

export function useTrial(demo:boolean){
  const [job,set]=useState<Trial>()
  const [busy,lock]=useState(false)
  const [status,check]=useState(demo?'demo':'waiting')
  const [error,fail]=useState('')
  const [revision,bump]=useState(0)
  useEffect(()=>{
    if(demo||busy)return
    let alive=true
    let timer:number
    async function sync(){
      try{
        const all=await get<(Job|Trial)[]>('/tasks')
        if(!alive)return
        set(all.find(j=>j.action==='experiment') as Trial|undefined)
        check(all.some(j=>j.action!=='experiment'&&j.status==='running')?'occupied':'ready')
      }catch{if(alive)check('offline')}
      finally{if(alive)timer=window.setTimeout(sync,2000)}
    }
    sync()
    return ()=>{alive=false;window.clearTimeout(timer)}
  },[demo,busy,revision])

  async function send(draft?:Draft){
    if(demo||busy||(!draft&&!job))return
    lock(true);fail('')
    try{
      const response=await fetch(api+'/tasks/'+(draft?'experiment':job!.id+'/stop'),{
        method:'POST',headers:{'X-Lab-Action':'confirm','Content-Type':'application/json'},
        body:draft?JSON.stringify(exportConfig(draft)):undefined,signal:AbortSignal.timeout(10000)
      })
      if(!response.ok)throw new Error(response.status===409?'Tác vụ đã đổi trạng thái hoặc cụm đang bận.':
        response.status===422?'Máy chủ từ chối cấu hình. Hãy kiểm tra thông số.':'Không thể gửi yêu cầu tới backend.')
      set(await response.json())
      check('ready')
    }catch(e){fail(String(e))}
    finally{lock(false);bump(x=>x+1)}
  }
  return {job,busy,status,error,send}
}

export function RunPanel({job,stop,busy,offline,dismiss}:{job:Trial;stop:()=>void;busy:boolean;offline:boolean;dismiss:()=>void}){
  const [logs,showLogs]=useState(false)
  const [confirm,ask]=useState(false)
  const [now,tick]=useState(Date.now)
  const active=job.status==='running'
  const {frame,state}=useLive(true,15,0)
  const {plan}=job
  const elapsed=job.load_started_at?(now-Date.parse(job.load_started_at))/1000:0
  const recovering=job.step==='recovering'
  const observed=job.load_ended_at?(now-Date.parse(job.load_ended_at))/1000:elapsed
  const done=['collecting','recovering','restoring','passed','slo_failed'].includes(job.step)
  const bar=progress(plan,done?Infinity:elapsed)
  const canStop=active&&!job.stopping&&['Starting','checking','resetting','activating','running'].includes(job.step)
  const current=frame?.run?.id===job.id?frame.run:null
  const target=plan.scenario.stages[bar.index]
  useEffect(()=>{
    if(!active)return
    const timer=window.setInterval(()=>tick(Date.now()),1000)
    return ()=>window.clearInterval(timer)
  },[active])
  return <>
    <section className="panel run-panel">
      <div className="row between wrap"><h2 className="row"><Activity size={20}/>{policies[plan.policy]} · {profiles[plan.profile]}</h2>
        <Connection state={state} at={frame?.at}/></div>
      <div className="row between wrap run-step">
        <b role="status">{job.stopping&&active?'Đang dừng và dọn dẹp':labels[job.step]||labels[job.status]||job.step}</b>
        {active&&<span>{bar.second} / {bar.total} giây tải</span>}
      </div>
      {active&&<><progress max="100" value={bar.percent} aria-label="Tiến độ tạo tải"/>
      <div className="row between wrap note">
        <span>{job.step==='running'&&target?'Giai đoạn '+(bar.index+1)+'/'+plan.scenario.stages.length+' · Mục tiêu cuối đoạn '+target.target+' RPS':
          job.step==='running'?'Đang chờ các request hoàn tất':'Thời gian chuẩn bị và tổng hợp tính riêng'}</span>
        <span>{recovering?'Còn '+Math.max(0,Math.ceil((plan.recoverySeconds??0)-observed))+' giây quan sát':'Còn '+bar.remaining+' giây tải'}</span>
      </div></>}
      <div className="row wrap run-config"><span>{plan.policy==='fixed'?plan.settings.min+' Pod cố định':plan.settings.min+'–'+plan.settings.max+' Pod'}</span>
        <span>{plan.cpuMillis} ms CPU/request</span><span>P95 &lt; {plan.slo.latencyMs} ms</span>
        <span>Lỗi HTTP &lt; {Number((plan.slo.errorRate*100).toFixed(2))}%</span>
        <span>Vi phạm &lt; {Number((plan.slo.violationRate*100).toFixed(2))}%</span></div>
      {offline&&<p role="alert">Mất kết nối với tác vụ. Đang thử kết nối lại…</p>}
      {job.error&&<p role="alert">{job.error}</p>}
      <div className="row between wrap">
        <button className="btn" onClick={()=>showLogs(true)}><TerminalSquare size={16}/>Xem nhật ký</button>
        {canStop&&<button className="btn stop" disabled={busy} onClick={()=>ask(true)}><Square size={15}/>Dừng thực nghiệm</button>}
        {recovering&&active&&<button className="btn stop" disabled={busy||job.stopping} onClick={stop}>Bỏ qua hồi phục, giữ kết quả tải</button>}
        {!active&&<button className="btn primary" onClick={dismiss}><CheckCircle size={16}/>Về cấu hình</button>}
      </div>
    </section>
    {current&&<Quality demo={false} run={current}/>}
    {frame&&<Charts points={frame.points} cluster={frame.cluster}/>}
    {logs&&<Logs job={job} close={()=>showLogs(false)}/>}
    {canStop&&confirm&&<div className="overlay"><section className="panel dialog" role="dialog" aria-modal="true">
      <h2 className="row"><TriangleAlert size={18}/>Dừng lượt này?</h2>
      <p>Hệ thống sẽ dừng k6, khôi phục cấu hình co giãn ban đầu rồi mở khóa cụm. Lượt bị hủy không tính vào kết quả so sánh.</p>
      <div className="row justify-end"><button className="btn" onClick={()=>ask(false)}>Tiếp tục chạy</button>
      <button className="btn stop" onClick={()=>{ask(false);stop()}}>Xác nhận dừng</button></div>
    </section></div>}
  </>
}
