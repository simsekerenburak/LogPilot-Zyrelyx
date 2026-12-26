"""Render real capture JSON as explanatory cards, not a browser screen recording."""
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import json,sys,textwrap
ROOT=Path(__file__).resolve().parent
data=json.loads((ROOT/"demo_capture.json").read_text())
before=data["before"]["report"]; after=data["after"]
cpu,queue=before["incidents"]; guards=data["guardrails"]["report"]["incidents"]
fontpath="/usr/share/fonts/truetype/dejavu/DejaVuSans"
def font(size,bold=False):return ImageFont.truetype(fontpath+("-Bold" if bold else "")+".ttf",size)
BG="#09111c"; CARD="#122239"; LINE="#294158"; ACC="#64e7d0"; TEXT="#e5edf7"; MUTED="#a6b8ce"; GOLD="#ffc789"
def t(draw,x,y,s,size=30,color=TEXT,bold=False):draw.text((x,y),str(s),font=font(size,bold),fill=color)
def panel(draw,x,y,w,h,title,rows):
    draw.rounded_rectangle((x,y,x+w,y+h),radius=15,fill=CARD,outline=LINE,width=2)
    t(draw,x+24,y+18,title,26,ACC,True);cur=y+63
    for a in rows:
        if isinstance(a,tuple):s,color= a
        else:s,color=a,TEXT
        for line in textwrap.wrap(str(s), width=48 if w>600 else 30,break_long_words=True):
            t(draw,x+24,cur,line,23,color);cur+=32
        cur+=9
    assert cur<=y+h+12,(title,cur,y+h)
def base(n,title,caption):
    im=Image.new("RGB",(1440,900),BG);d=ImageDraw.Draw(im)
    d.rectangle((0,0,1440,9),fill=ACC); t(d,45,22,"LogPilot v3  /  Zyrelyx",28,ACC,True)
    t(d,1162,25,f"{n:02} · HTTP proof",23,MUTED)
    t(d,45,90,title,51,TEXT,True)
    t(d,45,165,caption,27,MUTED)
    d.rectangle((0,835,1440,900),fill="#0e1c2d")
    t(d,45,853,"REAL LOCAL HTTP CAPTURE • SYNTHETIC DATA • EXPLANATORY VISUALIZATION",22,ACC,True)
    return im,d
out=Path(sys.argv[1] if len(sys.argv)>1 else "frames");out.mkdir(exist_ok=True)
def save(n,im):im.save(out/f"{n:02}.png")
im,d=base(1,"From noisy alerts to review","One autonomous workflow. Two read-only tools. No remote remediation.")
panel(d,45,240,665,550,"01 · INPUT",["Six source records + one malformed row","Deterministic grouping keeps original IDs","Alert groups ranked by severity and count"])
panel(d,730,240,665,550,"02 · AGENT",["Text ML routes to metric timeline + runbook","Evidence verification gates unsupported claims","Human reviews a proposal; no command executes"])
save(1,im)
im,d=base(2,"The real incident queue","GET /report?scenario=orders → "+str(data["requests"][1]["status"]))
panel(d,45,240,665,550,"CPU HIGH · priority "+str(cpu["score"]),[f'{cpu["count"]} alerts · {cpu["service"]}',*[(x["id"]+"  "+x["message"],TEXT) for x in cpu["evidence"]],("Grouped, not a verified cause.",GOLD)])
panel(d,730,240,665,550,"QUEUE HIGH · priority "+str(queue["score"]),[f'{queue["count"]} alert · {queue["service"]}',*[x["id"]+"  "+x["message"] for x in queue["evidence"]],f'{len(before["issues"])} malformed row quarantined'])
save(2,im)
im,d=base(3,"Learned text route, bounded tools","30 synthetic training phrases · Naive Bayes · no API key")
r=cpu["router"];panel(d,45,240,665,550,"MODEL RESPONSE",[("route = "+str(cpu["route"]),ACC),"status = "+r["status"],"recognized terms:",", ".join(r["matched_terms"]),"log-score margin = "+str(r["margin"]),"margin is not a probability"])
panel(d,730,240,665,550,"TOOL EXECUTION",[f'{x["stage"]}  →  {x["status"]}' for x in cpu["trace"] if x["stage"] in ("group","route","metric_timeline","runbook","verify","review_gate")])
save(3,im)
im,d=base(4,"The tools return actual evidence","Same service and selected metric · alert interval ±5 minutes")
panel(d,45,240,665,550,"METRIC TIMELINE",[f'{x["metric_id"]}    {x["ts"][11:19]}   {x["value"]} {x["unit"]}' for x in cpu["tools"]["metric_timeline"]["observations"]]+[f'Trend: {cpu["metric_summary"]["trend"]}; latest {cpu["metric_summary"]["latest"]}%'])
panel(d,730,240,665,550,"RUNBOOK + VERIFIER",[cpu["tools"]["runbook"]["ref"],cpu["recommendation"],("No causality or recovery is established.",GOLD),f'{before["tools_executed"]} total local tool calls'])
save(4,im)
im,d=base(5,"Human has the final say","Actual POST /review × 2 → 303 · refresh → 200 · export → 200")
choices={x["incident_id"]:x for x in after["reviews"]}
panel(d,45,240,665,550,"RECORDED REVIEW",[f'CPU: {choices[cpu["id"]]["selection"]}',f'Queue: {choices[queue["id"]]["selection"]}',"executed: false (both decisions)","local_only: true (both decisions)","Same run fingerprint after refresh"])
panel(d,730,240,665,550,"AUDIT BOUND TO EVIDENCE",["CPU alert IDs: "+", ".join(choices[cpu["id"]]["evidence_ids"]),"Metric IDs: "+", ".join(choices[cpu["id"]]["metric_ids"]),("No external actions executed: "+str(after["report"]["external_actions"]),ACC),"Decisions do not authorize a restart or change."])
save(5,im)
im,d=base(6,"Failure paths are explicit","GET /report?scenario=guardrails → "+str(data["requests"][-1]["status"]))
g={x["code"]:x for x in guards}
panel(d,45,240,665,550,"MODEL GUARDRAILS",[f'CPU_HIGH conflict: {g["CPU_HIGH"]["route_conflict"]}',"No selected tool route",f'UNKNOWN: {g["UNKNOWN"]["router"]["status"]}',"No selected tool route"])
panel(d,730,240,665,550,"MISSING EVIDENCE",[f'TIMEOUT route: {g["TIMEOUT"]["route"]}',f'State: {g["TIMEOUT"]["state"]}',"No matching metric observations",("Manual review instead of invented results.",GOLD),f'{data["guardrails"]["report"]["tools_executed"]} local tool calls across 3 groups'])
save(6,im)
im,d=base(7,"Reproduce it locally","Python 3.9+ · standard-library application · English dashboard")
panel(d,45,240,665,550,"VALIDATION",["28 / 28 unittest tests passed","10 correct routes + 2 correct abstentions","Handcrafted synthetic cases only","HTTP workflow and audit persistence verified"])
panel(d,730,240,665,550,"START THE DEMO",["python dashboard.py","http://127.0.0.1:8765","Read-only Docker recipe included","Source, model test, HTTP capture, setup in package","Public deployment and browser visual QA pending."])
save(7,im)
