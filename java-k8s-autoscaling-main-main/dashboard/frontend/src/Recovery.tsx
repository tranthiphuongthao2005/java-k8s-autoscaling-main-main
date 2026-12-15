import {CartesianGrid,ComposedChart,Line,ReferenceArea,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis,Legend} from 'recharts'
import {num} from './data'

type Point={time:number;ready:number|null;desired:number|null;rps:number|null}
type Summary={rise:number|null;fall:number;baseline:number|null;up_at:number|null;down_at:number|null;
  reason:string|null;ready_delay_s:number|null;recovery_delay_s:number|null;pod_minutes:number|null;cost_usd:number|null}
export type RecoveryData={load_start:number;load_end:number;seconds:number;step:number;points:Point[];summary:Summary}
const reasons:Record<string,string>={
  fixed:'Fixed Replicas giữ nguyên số Pod. Không tính độ trễ co giãn.',
  no_rise:'Kịch bản không có đoạn tăng tải.',
  missing:'Thiếu mẫu Prometheus để xác định thời gian chuyển trạng thái.',
  no_scale:'Chưa quan sát thấy số Pod Ready vượt mức nền.',
  pending:'Chưa quan sát thấy cả hai số replica trở về mức nền trong cửa sổ này.'
}
const time=(t:number)=>new Date(t*1000).toLocaleTimeString('vi-VN',{hour12:false})
export function Recovery({trace}:{trace:RecoveryData}){
  const {summary:s,load_start:start,load_end:end,seconds,points}=trace
  const since=(t:number)=>t-start+'s'
  return <section className="accuracy">
    <div className="row between wrap"><h2>Phản ứng co giãn và hồi phục</h2><small>Prometheus · mỗi {trace.step} giây</small></div>
    <div className="scores">
      <div><small>Tăng đến Ready · giây</small><strong>{num(s.ready_delay_s)}</strong></div>
      <div><small>Thu hồi · giây</small><strong>{num(s.recovery_delay_s)}</strong></div>
      <div><small>Chi phí sau tải · USD</small><strong>{num(s.cost_usd,6)}</strong></div>
    </div>
    <p>Vùng tô màu là {seconds} giây sau tải, từ {time(end)} đến {time(end+seconds)} · {num(s.pod_minutes,3)} Pod-phút. Chi phí này được tách riêng khỏi xếp hạng.</p>
    {s.reason&&<p className="notice">{reasons[s.reason]}</p>}
    {s.cost_usd==null&&<p>Thiếu mẫu replica mong muốn để tính chi phí sau tải.</p>}
    <ResponsiveContainer width="100%" height={280}>
      <ComposedChart data={points} margin={{left:0,right:0,top:12,bottom:6}}>
        <CartesianGrid vertical={false} stroke="var(--border)"/>
        <XAxis dataKey="time" type="number" domain={[start,end+seconds]} tickFormatter={since}
          ticks={[start,Math.floor((start+end)/2),end,end+seconds/2,end+seconds]} tick={{fontSize:11,fill:'var(--muted)'}}/>
        <YAxis yAxisId="pod" width={36} allowDecimals={false} tick={{fontSize:11,fill:'var(--muted)'}}/>
        <YAxis yAxisId="rps" width={40} orientation="right" tick={{fontSize:11,fill:'var(--muted)'}}/>
        <ReferenceArea yAxisId="pod" x1={end} x2={end+seconds} fill="#5483e6" fillOpacity={0.12}/>
        <ReferenceLine yAxisId="pod" x={end} stroke="#5483e6" strokeDasharray="4 3"/>
        {[s.up_at,s.down_at].map((t,i)=>t!=null&&<ReferenceLine key={i} yAxisId="pod" x={t} stroke="var(--green)" strokeDasharray="3 4"/>)}
        <Tooltip labelFormatter={v=>time(Number(v))} formatter={v=>num(Number(v),2)}
          contentStyle={{background:'var(--panel)',borderColor:'var(--border)',borderRadius:10}}/>
        <Legend iconType="plainline"/>
        <Line yAxisId="rps" name="RPS (30s)" type="linear" dataKey="rps" dot={false} stroke="#9775e2" strokeWidth={2} isAnimationActive={false}/>
        <Line yAxisId="pod" name="Pod mong muốn" type="stepAfter" dataKey="desired" dot={false} stroke="#5483e6" strokeWidth={2} strokeDasharray="6 4" isAnimationActive={false}/>
        <Line yAxisId="pod" name="Pod Ready" type="stepAfter" dataKey="ready" dot={false} stroke="var(--green)" strokeWidth={2} isAnimationActive={false}/>
      </ComposedChart>
    </ResponsiveContainer>
    {s.rise!=null&&<p>Mức nền {num(s.baseline)} Pod Ready · Tăng tải lúc {time(s.rise)}{s.up_at!=null&&' → Ready lúc '+time(s.up_at)} · Giảm tải lúc {time(s.fall)}{s.down_at!=null&&' → về nền lúc '+time(s.down_at)}.</p>}
    <p>Mốc tải lấy từ kịch bản k6. Trục trái là số Pod, trục phải là RPS. Các độ trễ ước tính theo mẫu đầu tiên quan sát được.</p>
    <details><summary>Đối chiếu {points.length} mẫu · giờ địa phương</summary>
      <div className="table-box"><table><thead><tr><th>Thời điểm</th><th>Cửa sổ</th><th>RPS</th><th>Mong muốn</th><th>Ready</th></tr></thead>
        <tbody>{points.map(p=><tr key={p.time}><td>{time(p.time)}</td><td>{p.time<end?'Trong tải':'Sau tải'}</td>
          <td>{num(p.rps,3)}</td><td>{num(p.desired)}</td><td>{num(p.ready)}</td></tr>)}</tbody></table></div>
    </details>
  </section>
}
