import {useEffect,useState} from 'react'
import {Play,SquareTerminal} from 'lucide-react'
import {api,get,type Job} from './data'
import {basePolicies,baseProfiles,defaults,exportConfig,policies,profiles,restore,preview,type Policy,type Profile} from './config'
import './benchmark.css'

type Batch={plans:ReturnType<typeof exportConfig>[]; repeats:number; cooldown:number}
type Row={policy:Policy;profile:Profile;repeat:number;seconds:number;recovery?:number;status:string;run_id?:string}
type Campaign=Job & {batch:Batch;rows:Row[];current:number;phase_at:string;pausing?:boolean;stopping?:boolean;retry?:number|null}
const retryable=['infrastructure_error','missing_data','interrupted','cancelled']
const labels:Record<string,string>={Starting:'Chuẩn bị',checking:'Kiểm tra',resetting:'Chờ ổn định',activating:'Bật chính sách',
  recovering:'Đo hồi phục',
  paused:'Tạm dừng',interrupted:'Gián đoạn',running:'Đang tạo tải',collecting:'Thu thập',cooldown:'Nghỉ',restoring:'Khôi phục',passed:'Đạt',slo_failed:'Trượt SLO',
  infrastructure_error:'Lỗi hạ tầng',missing_data:'Thiếu dữ liệu',cancelled:'Đã dừng',failed:'Lỗi',pending:'Chờ'}
function duration(s:number){
  return Math.floor(s/60)+' phút '+String(s%60).padStart(2,'0')+' giây'
}
export function remaining(job:Campaign,now:number){
  if(job.status!=='running')return 0
  const {current,rows,batch,phase_at,step}=job
  const elapsed=Math.max(0,Math.floor((now-Date.parse(phase_at))/1000))
  const rest=job.retry!=null||job.pausing?0:rows.slice(current+1).reduce((sum,row)=>sum+row.seconds+(row.recovery??0)+batch.cooldown,0)
  const recovery=rows[current].recovery??0
  const load=rows[current].seconds+recovery
  if(step==='recovering')return rest+Math.max(0,recovery-elapsed)
  if(step==='collecting')return rest+recovery
  if(step==='cooldown')return rest+load+Math.max(0,batch.cooldown-elapsed)
  if(step==='running')return rest+Math.max(0,load-elapsed)
  return rest+(['Starting','checking','resetting','activating'].includes(step)?load:0)
}

function Choices<T extends string>({title,options,selected,set}:{title:string;options:Partial<Record<T,string>>;selected:T[];set:(v:T[])=>void}){
  const keys=Object.keys(options) as T[]
  return <div><h3>{title}</h3><div className="row wrap">{keys.map(k=>
    <label key={k} className="btn"><input type="checkbox" checked={selected.includes(k)}
      onChange={()=>set(keys.filter(v=>v===k?!selected.includes(k):selected.includes(v)))}/>{options[k]}</label>)}</div></div>
}

export function Benchmark({demo,online,open}:{demo:boolean;online:boolean;open:(j:Job)=>void}){
  const [saved]=useState(()=>{try{return restore(localStorage.getItem('scalelab.draft.v1.'+(demo?'sample':'local')))}catch{return defaults}})
  const [custom,useSaved]=useState(false)
  const draft=custom?saved:defaults
  const [ps,setPs]=useState<Policy[]>(['cpu','requests','forecast'])
  const [loads,setLoads]=useState<Profile[]>(['burst','periodic','ramp'])
  const [extended,extend]=useState(false)
  function switchSet(next:boolean){
    extend(next)
    setPs(next?['cpu','requests','forecast','fixed']:['cpu','requests','forecast'])
    setLoads(next?['stress']:['burst','periodic','ramp'])
  }
  const [count,repeats]=useState('3')
  const [delay,cooldown]=useState('60')
  const [confirm,show]=useState(false)
  const [sending,send]=useState(false)
  const [error,fail]=useState('')
  const [jobs,update]=useState<Job[]>()
  const [offline,lost]=useState(false)
  const [now,tick]=useState(Date.now)
  useEffect(()=>{
    if(demo||sending)return
    let active=true,timer:number
    async function poll(){
      try{
        const list=await get<Job[]>('/tasks')
        if(active){update(list);lost(false)}
      }catch{if(active)lost(true)}
      if(active)timer=window.setTimeout(poll,2000)
    }
    void poll()
    const clock=window.setInterval(()=>tick(Date.now()),1000)
    return ()=>{active=false;window.clearTimeout(timer);window.clearInterval(clock)}
  },[demo,sending])
  const [selected,select]=useState('')
  const [stopId,askStop]=useState('')
  const campaigns=(jobs??[]).filter(j=>j.action==='benchmark') as Campaign[]
  const job=campaigns.find(j=>j.status==='running')??campaigns.find(j=>j.id===selected)??campaigns[0]
  async function control(action:string){
    if(!job||sending||offline||demo)return
    askStop('');send(true);fail('')
    try{
      const next=await get<Campaign>('/tasks/'+job.id+'/'+action,true)
      update(list=>list?.map(j=>j.id===next.id?next:j))
      select(next.id)
    }catch{fail('Không thực hiện được thao tác. Kiểm tra lại trạng thái đợt chạy.')}
    finally{send(false)}
  }
  const busy=jobs?.some(j=>j.status==='running')
  const valid=ps.length&&loads.length&&Number.isInteger(+count)&&+count>=1&&+count<=10&&delay!==''&&Number.isInteger(+delay)&&+delay>=0&&+delay<=600
  const stressError=loads.includes('stress')&&draft.cpuMillis>200
  const needsExtension=extended&&!ps.includes('fixed')&&!loads.includes('stress')
  const blocked=!valid||stressError||needsExtension||demo||!online||!jobs||offline||busy||sending
  const plans=stressError?[]:ps.flatMap(policy=>loads.map(profile=>exportConfig({...draft,profile,policy})))
  const total=ps.length*loads.length*Number(count)
  const seconds=ps.length*Number(count)*loads.reduce((n,profile)=>n+preview({...draft,profile}).duration,0)+(total-1)*Number(delay)+total*(draft.recoverySeconds??0)
  async function start(){
    if(blocked)return
    show(false);send(true);fail('')
    try{
      const response=await fetch(api+'/tasks/benchmark',{method:'POST',headers:{'Content-Type':'application/json','X-Lab-Action':'confirm'},
        body:JSON.stringify({plans,repeats:+count,cooldown:+delay}),signal:AbortSignal.timeout(15000)})
      if(!response.ok)throw new Error(response.status===409?'Đang có tác vụ khác.':'API từ chối cấu hình ('+response.status+').')
      select('');update([await response.json()])
    }catch(e){fail(e instanceof Error?e.message:'Không gửi được yêu cầu.');update(undefined)}
    finally{send(false)}
  }
  const active=job?.status==='running'
  const failed=job?.rows.some(r=>retryable.includes(r.status))
  const locked=offline||sending||demo
  const current=job?.rows[job.current]
  const done=job?.rows.filter(r=>['passed','slo_failed'].includes(r.status)).length
  return <div className="bench">
    {offline&&<div className="notice">Mất kết nối API. Dữ liệu gần nhất có thể đã cũ.</div>}
    {error&&<div role="alert" className="notice">{error}</div>}
    {job&&current&&<section className="panel">
      <div className="row between wrap"><h2>{active?'Đang chạy':'Benchmark'} · {done}/{job.rows.length} lượt có kết quả</h2>
        {!active&&campaigns.length>1&&<label className="btn">Đợt
          <select aria-label="Chọn đợt" value={job.id} onChange={e=>select(e.target.value)}>
            {campaigns.map(c=><option key={c.id} value={c.id}>{new Date(c.started_at).toLocaleString('vi-VN')} · {labels[c.status]}</option>)}
          </select></label>}
        <button className="btn" onClick={()=>open(job)}><SquareTerminal size={16}/>Nhật ký</button></div>
      <progress value={done} max={job.rows.length}/>
      <div className="row between wrap"><b>{job.step==='cooldown'&&active?'Sắp chạy':'Lượt'} {job.current+1} · {policies[current.policy]} / {profiles[current.profile]} · Lần {current.repeat}</b>
        <span>{labels[active?job.step:job.status]??job.step}{active&&!offline?' · Còn khoảng '+duration(remaining(job,now)):''}</span></div>
      {job.error&&<div role="alert" className="notice">{job.error}</div>}
      <div className="row wrap">
        {active&&!job.stopping&&job.retry==null&&(job.current<job.rows.length-1||job.step==='cooldown')&&
          <button className="btn" disabled={locked||job.pausing} onClick={()=>control('pause')}>{job.pausing?'Đang chờ tạm dừng…':job.step==='cooldown'?'Tạm dừng':'Tạm dừng sau lượt'}</button>}
        {!failed&&['paused','interrupted','failed'].includes(job.status)&&
          <button className="btn primary" disabled={locked||busy||!online} onClick={()=>control('resume')}>Tiếp tục</button>}
        {['running','paused','interrupted','failed','missing_data','infrastructure_error'].includes(job.status)&&
          <button className="btn" disabled={locked||job.stopping} onClick={()=>askStop(job.id)}>{job.stopping?'Đang dừng…':'Dừng đợt'}</button>}
        {!active&&failed&&<p>Chạy lại riêng ô lỗi theo cấu hình gốc. Các lượt còn lại sẽ chờ bạn tiếp tục.</p>}
      </div>
      <div className="matrix"><table><thead><tr><th>Chính sách</th><th>Mẫu tải</th>
        {Array.from({length:job.batch.repeats},(_,i)=><th key={i}>Lần {i+1}</th>)}</tr></thead>
        <tbody>{job.batch.plans.map((p,i)=><tr key={i}><td>{policies[p.policy]}</td><td>{profiles[p.profile]}</td>
          {job.rows.filter(r=>r.policy===p.policy&&r.profile===p.profile).map(r=>
            <td key={r.repeat} title={r.run_id}><span className={'cell '+r.status}>{r.status==='pending'&&!active?'Chưa chạy':labels[r.status]??r.status}</span>
              {!active&&retryable.includes(r.status)&&<button className="btn" disabled={locked||busy||!online}
                onClick={()=>control('retry/'+job.rows.indexOf(r))}>Chạy lại lượt {job.rows.indexOf(r)+1}</button>}
            </td>)}</tr>)}</tbody></table></div>
      <p>Ước tính gồm tải, quan sát hồi phục và nghỉ giữa lượt. Mỗi lượt chờ 1 Pod Ready và 3 mẫu liên tiếp ≤ 0,1 RPS.</p>
    </section>}
    {!active&&<section className="panel">
      <div className="row between wrap"><h2>Cấu hình benchmark</h2><label className="row"><input type="checkbox" checked={custom} onChange={()=>useSaved(!custom)}/>Dùng cấu hình đã lưu</label></div>
      <label className="row"><input type="checkbox" checked={extended} onChange={e=>switchSet(e.target.checked)}/>Thực nghiệm mở rộng · Fixed Replicas và Stress</label>
      <Choices<Policy> title="Chính sách" options={extended?policies:basePolicies} selected={ps} set={setPs}/>
      <Choices<Profile> title="Mẫu tải" options={extended?profiles:baseProfiles} selected={loads} set={setLoads}/>
      <p>Đo hồi phục sau tải · {draft.recoverySeconds?draft.recoverySeconds+' giây mỗi lượt, trước thời gian nghỉ':'Tắt'}. Chỉnh tại <a className="underline" href="#experiment">Thiết kế tải</a> rồi bật Dùng cấu hình đã lưu.</p>
      {extended&&<p>Đợt riêng ngoài bộ 27 lượt. {ps.includes('fixed')&&`Fixed Replicas giữ ${draft.settings.fixed.min} Pod. `}{loads.includes('stress')&&`Stress đạt đỉnh ${draft.load.stress.peak} RPS. `}Dùng cấu hình đã lưu để áp dụng thông số từ trang Chính sách và Thiết kế tải.</p>}
      {needsExtension&&<div role="alert" className="notice">Chọn Fixed Replicas hoặc Stress cho đợt mở rộng.</div>}
      {stressError&&<div role="alert" className="notice">Stress giới hạn 200 ms CPU mỗi yêu cầu. Sửa bản nháp hoặc dùng cấu hình mặc định.</div>}
      <div className="row wrap">
        <label>Số lần lặp<input className="input" type="number" min={1} max={10} value={count} onChange={e=>repeats(e.target.value)}/></label>
        <label>Nghỉ giữa lượt (giây)<input className="input" type="number" min={0} max={600} value={delay} onChange={e=>cooldown(e.target.value)}/></label>
      </div>
      <p>{loads.map(profile=>profiles[profile]+' '+preview({...draft,profile}).duration+'s').join(' · ')} · CPU {draft.cpuMillis} ms · P95 &lt; {draft.latencyMs} ms · Lỗi &lt; {draft.errorPct}% · Vi phạm &lt; {draft.violationPct}%</p>
      <div className="row between wrap"><b>{valid?total+' lượt tuần tự · '+duration(seconds):'Chọn chính sách, mẫu tải, 1–10 lần lặp và nghỉ 0–600 giây.'}</b>
        <button className="btn primary" disabled={blocked} onClick={()=>show(true)}><Play size={16}/>Chạy benchmark</button></div>
      <p>{demo?'Chế độ mẫu đã khóa thao tác chạy.':busy?'Đang có tác vụ khác.':'Thời gian trên chưa tính lúc chuẩn bị và chờ cụm ổn định.'}</p>
    </section>}
    {stopId&&stopId===job?.id&&<div className="overlay"><div className="panel dialog" role="dialog" aria-modal="true">
      <h2>Dừng đợt benchmark?</h2><p>Backend sẽ dọn dẹp lượt đang chạy và giữ các kết quả đã thu được.</p>
      <div className="row"><button className="btn" onClick={()=>askStop('')}>Hủy</button>
        <button className="btn primary" disabled={locked} onClick={()=>control('stop')}>Xác nhận dừng</button></div>
    </div></div>}
    {confirm&&<div className="overlay"><div className="panel dialog" role="dialog" aria-modal="true">
      <h2>Chạy {total} lượt trên kind-autoscale-demo?</h2>
      {!!draft.recoverySeconds&&<p>Đo hồi phục thêm {draft.recoverySeconds} giây mỗi lượt.</p>}
      {extended&&<p>Đợt mở rộng · {ps.includes('fixed')&&`Fixed ${draft.settings.fixed.min} Pod · `}{loads.includes('stress')&&`Stress tối đa ${draft.load.stress.peak} RPS · `}CPU {draft.cpuMillis} ms</p>}
      <p>{ps.map(k=>policies[k]).join(', ')} · {loads.map(k=>profiles[k]).join(', ')} · {count} lần · nghỉ {delay}s giữa lượt.</p>
      <p>Đợt chạy thay đổi chính sách trên cụm và tiếp tục khi đóng trang. Có thể tạm dừng sau lượt hoặc dừng cả đợt. Khi lỗi hạ tầng hoặc thiếu dữ liệu, hàng đợi sẽ chờ bạn xử lý.</p>
      <div className="row"><button className="btn" onClick={()=>show(false)}>Hủy</button><button className="btn primary" disabled={blocked} onClick={start}>Xác nhận chạy</button></div>
    </div></div>}
  </div>
}
