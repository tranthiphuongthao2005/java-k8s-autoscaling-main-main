import {CartesianGrid,Line,LineChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {num} from './data'

type Point={origin_ms:number;issued_ms:number;target_ms:number;predicted:number;actual:number|null}
export type Trace={points:Point[];count:number;horizon_s:number;mae:number|null;rmse:number|null}
const time=(ms:number)=>new Date(ms).toLocaleTimeString('vi-VN',{hour12:false})
export function ForecastAccuracy({trace}:{trace?:Trace|null}){
  return <section className="accuracy">
    <h2>Độ chính xác dự báo</h2>
    {!trace?<p>Lượt này chưa có dữ liệu dự báo theo thời điểm đích. Chạy lại Forecast để thu mẫu.</p>:<>
      <div className="scores">
        <div><small>Cặp hợp lệ</small><strong>{trace.count} / {trace.points.length}</strong></div>
        <div><small>MAE · RPS</small><strong>{num(trace.mae,3)}</strong></div>
        <div><small>RMSE · RPS</small><strong>{num(trace.rmse,3)}</strong></div>
      </div>
      <p>Dự báo trước {trace.horizon_s} giây tính từ mẫu đầu vào cuối. RPS thực tế lấy từ Prometheus với cửa sổ 30 giây kết thúc đúng lúc dự báo hướng tới.</p>
      {!trace.count&&<p className="notice">Chưa có cặp hợp lệ. Kiểm tra dữ liệu Prometheus và chọn thời lượng tải dài hơn khoảng dự báo.</p>}
      {trace.points.length>0&&<>
        <div className="row wrap"><b>Thời điểm đích</b><span className="actual">Thực tế (RPS)</span><span className="prediction">Dự báo (RPS)</span></div>
        <ResponsiveContainer width="100%" height={245}>
          <LineChart data={trace.points} margin={{top:8,right:34,bottom:5,left:0}}>
            <CartesianGrid vertical={false} stroke="var(--border)"/>
            <XAxis dataKey="target_ms" type="number" domain={['dataMin','dataMax']} tickFormatter={time}
              ticks={trace.points.map(p=>p.target_ms)} minTickGap={18} tick={{fontSize:11,fill:'var(--muted)'}}/>
            <YAxis width={44} domain={[0,'auto']} tick={{fontSize:11,fill:'var(--muted)'}}/>
            <Tooltip labelFormatter={v=>time(Number(v))} formatter={v=>num(Number(v),3)}
              contentStyle={{background:'var(--panel)',borderColor:'var(--border)',borderRadius:10}}/>
            <Line type="linear" name="Thực tế" dataKey="actual" stroke="var(--green)" strokeWidth={2.5} isAnimationActive={false}/>
            <Line type="linear" name="Dự báo" dataKey="predicted" stroke="#9170e5" strokeWidth={2.5} strokeDasharray="6 4" isAnimationActive={false}/>
          </LineChart>
        </ResponsiveContainer>
        <details><summary>Đối chiếu từng mẫu · giờ địa phương</summary>
          <div className="table-box"><table><thead><tr><th>Mẫu đầu vào cuối</th><th>Thời điểm đích</th><th>Dự báo</th><th>Thực tế</th><th>Sai số tuyệt đối</th></tr></thead>
          <tbody>{trace.points.map(p=><tr key={p.target_ms}><td>{time(p.origin_ms)}</td><td>{time(p.target_ms)}</td>
            <td>{num(p.predicted,3)}</td><td>{num(p.actual,3)}</td><td>{num(p.actual==null?null:Math.abs(p.predicted-p.actual),3)}</td></tr>)}</tbody></table></div>
        </details>
      </>}
      <p>MAE là trung bình sai số tuyệt đối. RMSE là căn bậc hai của trung bình bình phương sai số. Chỉ tính cặp có đủ dữ liệu trong thời gian chạy tải.</p>
    </>}
  </section>
}
