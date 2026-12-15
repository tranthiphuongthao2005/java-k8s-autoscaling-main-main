"""Portable reports built from the same validated groups as the Results page."""
import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import HTTPException
from fastapi.responses import Response
from . import recovery

LIMITS = (
    "Chỉ tính lượt hợp lệ, kể cả lượt trượt SLO. Loại lượt bị thay thế, bị hủy hoặc thiếu kết quả.",
    "Chi phí USD ước tính từ replica mong muốn và tài nguyên yêu cầu. Chưa gồm hạ tầng, mạng và lưu trữ.",
    "CPU và RAM là mẫu Prometheus. Các đỉnh giữa hai mốc có thể bị bỏ sót. Ô trống hoặc N/A biểu thị thiếu dữ liệu.",
    "Chỉ so sánh trong cùng bộ tải. Xếp hạng theo chi phí rồi P95 trung vị khi đủ lượt và mọi lượt đạt SLO.",
)
STATES = dict(ready="Đủ dữ liệu xếp hạng", incomplete="Chưa đủ lượt để kết luận",
              single="Chỉ có một chính sách", none="Không nhóm nào đạt toàn bộ SLO",
              unknown="Thiếu cấu hình để xếp hạng")
POLICY = dict(cpu="HPA CPU",requests="HPA RPS",forecast="Forecast",fixed="Fixed")


def resource_window(path):
    if path:
        try:
            with path.open(encoding="utf-8-sig",newline="") as stream:
                stamps = [datetime.fromisoformat(r["timestamp"]) for r in csv.DictReader(stream)]
            if len(stamps)>1 and all(a<b for a,b in zip(stamps,stamps[1:])):
                return stamps[0].isoformat(), stamps[-1].isoformat()
        except (ValueError,KeyError,TypeError,OSError,csv.Error,OverflowError):
            pass
    return None,None


def snapshot(data, paths, reports, scope, read):
    sets = [c for c in data["comparisons"] if scope in ("all",c["id"])]
    if not sets:
        raise HTTPException(404,"Chưa có dữ liệu phù hợp để xuất.")
    by_group = {key:c for c in sets for key in c["groups"]}
    groups = []
    for row in data["groups"]:
        c = by_group.get(row["group"])
        if not c:
            continue
        groups.append({**row,"comparison":c["id"],"rank":row["rank"] if c["status"]=="ready" else None})
    runs = []
    for entry in data["history"]:
        if entry.get("group") not in by_group:
            continue
        uid = entry["id"]
        record = read(paths[uid]["run"]) if uid in paths else {}
        start,end = resource_window(paths.get(uid,{}).get("resources"))
        trace = recovery.stored(paths.get(uid,{}),uid,read)
        summary = trace["summary"] if trace else {}
        runs.append(dict(group=entry["group"],load_start=record.get("load_started_at"),
                         recovery_seconds=trace["seconds"] if trace else None,
                         recovery_start_unix=trace["load_end"] if trace else None,
                         recovery_end_unix=trace["load_end"]+trace["seconds"] if trace else None,
                         ready_delay_s=summary.get("ready_delay_s"), recovery_delay_s=summary.get("recovery_delay_s"),
                         recovery_reason=summary.get("reason"),post_load_pod_minutes=summary.get("pod_minutes"),
                         post_load_cost_usd=summary.get("cost_usd"),
                         load_end=record.get("load_ended_at"),resource_start=start,resource_end=end,
                         **reports[uid].model_dump()))
    return dict(version=1,generated_at=datetime.now(timezone.utc).isoformat(),scope=scope,
                limitations=LIMITS,comparisons=sets,groups=groups,runs=runs)


def csv_bytes(doc):
    output = io.StringIO(newline="")
    groups = {r["group"]:r for r in doc["groups"]}
    comparisons = {c["id"]:c for c in doc["comparisons"]}
    writer = None
    for run in doc["runs"]:
        group = groups[run["group"]]
        c = comparisons[group["comparison"]]
        row = dict(generated_at=doc["generated_at"],comparison_status=c["status"],required=c["required"],
                   **group,
                   **{"run_"+k if k in group else k:v for k,v in run.items()
                      if k not in ("plan","cost_assumptions","slo_met","policy","profile","group")},
                   **run["cost_assumptions"],slo=json.dumps(c["slo"]),plan=json.dumps(run["plan"]),
                   limitations=" ".join(LIMITS))
        if writer is None:
            writer = csv.DictWriter(output,fieldnames=list(row))
            writer.writeheader()
        writer.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                         for k,v in row.items()})
    return output.getvalue().encode("utf-8-sig")


def pdf_bytes(doc):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether

    for folder, regular, bold in [(Path("C:/Windows/Fonts"),"arial.ttf","arialbd.ttf"),
                                  (Path("/usr/share/fonts/truetype/dejavu"),"DejaVuSans.ttf","DejaVuSans-Bold.ttf")]:
        if (folder/regular).is_file() and (folder/bold).is_file():
            for name,filename in [("Lab",regular),("LabBold",bold)]:
                if name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(name,str(folder/filename)))
            break
    else:
        raise HTTPException(503,"Cần phông Arial hoặc DejaVu Sans cho PDF.")
    out = io.BytesIO()
    pdf = SimpleDocTemplate(out,pagesize=A4,leftMargin=36,rightMargin=36,topMargin=55,bottomMargin=52,
                            title="ScaleLab | Báo cáo thực nghiệm")
    navy, teal, muted = "#152D46","#007661","#486076"
    def frame(canvas, page):
        canvas.setFont("LabBold",10)
        canvas.setFillColor(colors.HexColor(teal))
        canvas.drawString(42,808,"SCALELAB    /    KUBERNETES")
        canvas.setFont("Lab",9)
        canvas.drawRightString(553,808,doc["generated_at"][:19].replace("T"," ")+" UTC")
        canvas.setStrokeColor(colors.HexColor("#D4DFE8"))
        canvas.line(42,797,553,797)
        canvas.line(42,43,553,43)
        canvas.drawString(42,28,"Chi phí quy đổi và chất lượng dịch vụ")
        canvas.drawRightString(553,28,f"Trang {page.page}")
    def text(value,size=9,color=navy,bold=False):
        return Paragraph(escape(str(value)),ParagraphStyle("lab",fontName="LabBold" if bold else "Lab",
                         fontSize=size,leading=size*1.4,textColor=colors.HexColor(color)))
    def table(rows,widths):
        t = Table([[text(v,8,"#FFFFFF" if i==0 else navy,i==0) for v in row]
                   for i,row in enumerate(rows)],colWidths=widths,repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor(navy)),
                               ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#EAF3F6"),colors.white]),
                               ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
                               ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        return t
    def fmt(v,n=2):
        return "N/A" if v is None else f"{v:.{n}f}"
    def stamp(value):
        if not value:
            return "N/A"
        return datetime.fromisoformat(value).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    story = [text("Báo cáo thực nghiệm co giãn",22,navy,True),Spacer(1,6),
             text(f'{len(doc["runs"])} lượt hợp lệ    /    {len(doc["groups"])} nhóm    /    {len(doc["comparisons"])} bộ so sánh',11,teal,True),
             Spacer(1,10),text("Phạm vi và giới hạn",11,navy,True)]
    story.extend(text(s,9,muted) for s in LIMITS)
    for c in doc["comparisons"]:
        rows = [g for g in doc["groups"] if g["comparison"]==c["id"]]
        first = rows[0]
        slo = c["slo"]
        prefix = "Mở rộng · " if first.get("extended") else ""
        block = [Spacer(1,16),text(prefix+f'{first["profile"].title()}   /   {STATES[c["status"]]}',13,teal,True),
                 text(f'{first["source"]}  ·  {first["campaign"]}  ·  Bộ {c["id"]}  ·  Tối thiểu {c["required"]} lượt'),
                 text(f'P95 < {slo["latencyMs"]} ms   |   Lỗi HTTP < {slo["errorRate"]*100:g}%   |   Vi phạm < {slo["violationRate"]*100:g}%'),
                 Spacer(1,6)]
        summary = [["Chính sách","Đạt / lượt","P95 ms","Lỗi %","Vi phạm %","Pod-phút","USD","Tiết kiệm %","Hạng"]]
        for g in rows:
            summary.append([POLICY[g["policy"]],f'{g["passed"]}/{g["valid"]}',fmt(g["latency_p95_ms"]),
                            fmt(g["http_error_rate"]*100),fmt(g["slo_violation_rate"]*100),
                            fmt(g["pod_minutes"],3),fmt(g["estimated_resource_cost"],6),
                            fmt(g["saving_pct"]),g["rank"] or "N/A"])
        block.append(table(summary,[70,53,49,42,59,54,61,75,46]))
        block.append(text("Trung vị từng nhóm. Mốc tiết kiệm là HPA CPU cùng điều kiện tải.",8,muted))
        for g in rows:
            runs = [r for r in doc["runs"] if r["group"]==g["group"]]
            p = runs[0]["cost_assumptions"]
            plan = runs[0]["plan"]
            details = [Spacer(1,9),text(f'{POLICY[g["policy"]]}   /   {g["group"]}',10,teal,True),
                       text(f'CPU {fmt(g["cpu_m"],1)} mCPU   |   RAM {fmt(g["ram_mib"],1)} MiB   |   Replica trung bình {fmt(g["replicas_avg"])}   |   Đỉnh {fmt(g["replicas_peak"],1)}'),
                       text(f'Mỗi Pod yêu cầu {p["cpu_request_cores"]:g} core và {p["memory_request_gib"]:g} GiB. Đơn giá {p["cpu_price_per_core_hour"]:g} USD/core-giờ và {p["memory_price_per_gib_hour"]:g} USD/GiB-giờ.')]
            if plan:
                sc = plan["scenario"]
                stages = ", ".join(f'{s["duration"]} đến {s["target"]} RPS' for s in sc["stages"])
                details.extend([text("Chính sách  ·  "+", ".join(f"{k}={v}" for k,v in plan["settings"].items() if v is not None)),
                                text(f'Tải {plan["cpuMillis"]} ms CPU/yêu cầu, {sc["executor"]}, VU {sc["preAllocatedVUs"]}/{sc["maxVUs"]}. Bắt đầu {sc["startRate"]} RPS, {stages}.')])
            else:
                details.append(text("Hồ sơ thiếu cấu hình chi tiết của chính sách và tải.",9,muted))
            windows = [["Mã lượt","Nguồn","Bắt đầu (UTC)","Kết thúc (UTC)","SLO"]]
            for r in runs:
                windows.append([r["run_id"],"k6",stamp(r["load_start"]),stamp(r["load_end"]),
                                "Đạt" if r["status"]=="passed" else "Trượt"])
                windows.append(["","Prometheus",stamp(r["resource_start"]),stamp(r["resource_end"]),""])
            details.extend([Spacer(1,5),table(windows,[175,68,111,111,44])])
            post = [["Mã lượt","Sau tải (s)","Tăng (s)","Thu hồi (s)","Pod-phút","USD sau tải"]]
            for r in runs:
                if r.get("recovery_seconds"):
                    post.append([r["run_id"],r["recovery_seconds"],fmt(r["ready_delay_s"],0),
                                 fmt(r["recovery_delay_s"],0),fmt(r["post_load_pod_minutes"],3),
                                 fmt(r["post_load_cost_usd"],6)])
            if len(post)>1:
                details.extend([Spacer(1,8),text("Hồi phục sau k6 · chi phí tách riêng khỏi xếp hạng",10,teal,True),
                                text("Độ trễ từ lần tăng tải đầu và đợt giảm cuối theo kịch bản. Mẫu 5 giây.",9,muted),
                                table(post,[167,64,57,65,64,92])])
            story.append(KeepTogether(block+details))
            block = []
    pdf.build(story,onFirstPage=frame,onLaterPages=frame)
    return out.getvalue()


def download(doc, kind):
    formats = {"json":("application/json",lambda d:json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False).encode()),
               "csv":("text/csv",csv_bytes),"pdf":("application/pdf",pdf_bytes)}
    mime,encode = formats[kind]
    name = f'scalelab-{doc["scope"]}.{kind}'
    return Response(encode(doc),media_type=mime,headers={"Content-Disposition":f'attachment; filename="{name}"'})
