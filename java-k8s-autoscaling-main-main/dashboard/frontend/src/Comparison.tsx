import {useState} from 'react'
import {ExportLinks} from './ExportLinks'
import {ChartNoAxesColumn,Medal} from 'lucide-react'
import {policies,profiles,type Policy} from './config'
import {num} from './data'
import type {ResultGroup} from './Results'

export type Measures={rank:number|null;saving_pct:number|null;resource_runs:number;cpu_m:number|null;ram_mib:number|null;replicas_avg:number|null;replicas_peak:number|null}
export type ComparisonSet={id:string;groups:string[];required:number;status:string;missing:Policy[];cpu_ms:number|null;seconds:number|null;
  slo:{latencyMs:number;errorRate:number;violationRate:number}}
const labels:Record<string,string>={
  incomplete:'Chưa đủ lượt hợp lệ để kết luận.',
  none:'Không có nhóm đạt SLO ở tất cả các lượt.',
  single:'Chỉ có một chính sách đủ dữ liệu. Cần thêm chính sách để so sánh.',
  unknown:'JSON thiếu cấu hình tải để xếp hạng.'
}
const metrics=[
  ['estimated_resource_cost','Chi phí','USD',6,1],['saving_pct','Tiết kiệm so với HPA CPU','%',2,1],
  ['latency_p95_ms','P95','ms',2,1],['slo_violation_rate','Vi phạm SLO','%',2,100],
  ['http_error_rate','Lỗi HTTP','%',2,100],['pod_minutes','Tổng thời gian Pod','Pod-phút',3,1],
  ['cpu_m','CPU trung bình','mCPU',1,1],['ram_mib','RAM trung bình','MiB',1,1],
  ['replicas_avg','Replica trung bình','Pod',2,1],['replicas_peak','Replica đỉnh','Pod',1,1]
] as const

function chartLabel(g:ResultGroup,rows:ResultGroup[]){
  return policies[g.policy]+(rows.filter(r=>r.policy===g.policy).length>1?' · '+g.group?.slice(0,5):'')
}

function Chart({metric,rows}:{metric:typeof metrics[number];rows:ResultGroup[]}){
  const [field,title,unit,digits,factor]=metric
  const values=rows.map(r=>r[field])
  const max=Math.max(...values.map(v=>Math.abs(v??0)))
  const signed=values.some(v=>v!=null&&v<0)
  return <figure><figcaption className="row between"><b>{title}</b><small>{unit}</small></figcaption>
    {rows.map((g,i)=>{
      const v=values[i]
      const width=v==null||!max?0:Math.abs(v)/max*(signed?50:100)
      return <div key={g.group} className="measure">
        <span title={g.group}>{chartLabel(g,rows)}</span>
        <div aria-hidden="true" className={'track'+(signed?' signed':'')}>
          {v!=null&&<i className={v<0?'negative':g.policy} style={{width:width+'%',left:((signed?50:0)-(v<0?width:0))+'%'}}/>}
        </div>
        <strong>{v==null?'—':num(v*factor,digits)}</strong>
      </div>
    })}
  </figure>
}

type Props={sets:ComparisonSet[];groups:ResultGroup[];visible:ResultGroup[];source:(g:ResultGroup)=>string;inspect:(id:string)=>void}
export function Comparison({sets,groups,visible,source,inspect}:Props){
  const [choice,select]=useState('')
  const available=sets.filter(s=>visible.some(g=>s.groups.includes(g.group!)))
  const current=available.find(s=>s.id===choice)??available[0]
  if(!current)return null
  const rows=groups.filter(g=>current.groups.includes(g.group!))
    .sort((a,b)=>(a.rank??Infinity)-(b.rank??Infinity)||a.policy.localeCompare(b.policy))
  const winners=rows.filter(r=>r.rank===1)
  const {slo,required,status}=current
  return <section className="panel compare">
    <div className="row between wrap"><h2 className="row"><ChartNoAxesColumn size={19}/>So sánh và xếp hạng</h2>
      <select className="btn" aria-label="Nhóm so sánh" value={current.id} onChange={e=>select(e.target.value)}>
        {available.map(s=>{
          const g=groups.find(r=>r.group===s.groups[0])!
          return <option key={s.id} value={s.id}>{profiles[g.profile]} · {source(g)} · {s.seconds?s.seconds+'s':'Mặc định'} · {s.id.slice(0,6)}</option>
        })}
      </select></div>
    <p>Tối thiểu {required} lượt mỗi nhóm · {current.cpu_ms!=null&&'CPU work '+current.cpu_ms+' ms · '}P95 &lt; {slo.latencyMs} ms · Lỗi &lt; {num(slo.errorRate*100,2)}% · Vi phạm &lt; {num(slo.violationRate*100,2)}%</p>
    <ExportLinks scope={current.id}/>
    <div className="verdict row"><Medal size={21}/>
      <b>{status==='ready'?(winners.length>1?'Đồng hạng nhất · ':'Hạng nhất · ')+winners.map(g=>chartLabel(g,rows)).join(', '):labels[status]}
      {current.missing.length>0&&' Thiếu '+current.missing.map(k=>policies[k]).join(', ')+'.'}</b>
    </div>
    <div className="row wrap">{rows.map(g=><button key={g.group} className="btn" title={g.group} onClick={()=>inspect(g.group!)}>
      {status==='ready'&&g.rank&&<b>#{g.rank}</b>}{chartLabel(g,rows)} · {g.passed}/{g.valid} đạt
      {g.valid<required?' · thiếu lượt':g.passed<g.valid?' · loại do SLO':''}
    </button>)}</div>
    <p>So sánh mọi chính sách cùng điều kiện tải trong đợt đã chọn. Chỉ xếp hạng nhóm đạt cả ba tiêu chí ở mọi lượt, ưu tiên chi phí trung vị thấp nhất, sau đó P95 trung vị thấp nhất.</p>
    <div className="measures">{metrics.map(m=><Chart key={m[0]} metric={m} rows={rows}/>)}</div>
    <p>CPU, RAM và replica mong muốn lấy từ CSV Prometheus. Mỗi lượt tính trung bình theo thời gian và đỉnh replica, sau đó lấy trung vị giữa các lượt. Tiết kiệm âm nghĩa là chi phí cao hơn HPA CPU.</p>
    {rows.some(g=>g.saving_pct==null||g.resource_runs<g.valid)&&<p>“—” khi thiếu CSV hợp lệ hoặc không có duy nhất một mốc HPA CPU đủ lượt với chi phí dương.</p>}
  </section>
}
