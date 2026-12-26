"""LogPilot v3: bounded evidence-first triage agent. Python stdlib, offline."""
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from logpilot import analyse
from agent_model import Router
from tools_readonly import timeline,runbook,summarize_metrics

CODE_ROUTE={"CPU_HIGH":"CPU","LATENCY":"LATENCY","QUEUE_HIGH":"QUEUE","TIMEOUT":"TIMEOUT","ERROR_RATE":"ERROR_RATE"}
POLICY_VERSION="v3.0"
MAX_BYTES=2_000_000
MAX_EVENTS=10000
MAX_GROUPS=500
MAX_TOOLS=2

def fingerprint(value): return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()
def read_bounded(path):
    with Path(path).open("rb") as f: raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError("Input size limit exceeded")
    rows=raw.decode("utf-8-sig").splitlines()
    if len(rows)>MAX_EVENTS: raise ValueError("Input row limit exceeded")
    return rows
def metrics_load(path):
    rows=[];issues=[]
    if path is None:return rows,issues
    for n,line in enumerate(read_bounded(path),1):
        if not line.strip():continue
        try:
            r=json.loads(line)
            if not isinstance(r,dict):raise ValueError("object required")
            rows.append(r)
        except ValueError:issues.append({"line":n,"reason":"Malformed metric record"})
    return rows,issues

def run_agent(lines,snapshots,model=None):
    """Parse → route → bounded tools → verify → review gate. Raw text is never executable."""
    model=model or Router()
    base=analyse(lines)
    if len(base["incidents"])>MAX_GROUPS:raise ValueError("Incident group limit exceeded")
    output={"policy":POLICY_VERSION,"incidents":[],"issues":base["issues"],"tools_executed":0,"external_actions":0}
    for incident in base["incidents"]:
        trace=[{"stage":"group","status":"ok","detail":f'{incident["count"]} alert(s); severity {incident["severity"]}',"evidence_ids":[r["id"] for r in incident["evidence"]]}]
        expected=CODE_ROUTE.get(incident["code"])
        try:
            prediction=model.classify(" ".join(r["message"] for r in incident["evidence"]))
            # Defensive validation if someone swaps the local model adapter.
            if prediction.get("label") not in (None,*CODE_ROUTE.values()) or prediction.get("status") not in ("classified","ambiguous","insufficient_vocabulary"):
                raise ValueError("invalid router output")
        except Exception:
            prediction={"label":None,"status":"model_error","matched_terms":[],"margin":None}
        label=prediction.get("label")
        conflict=bool(label and expected and label!=expected)
        route=label if label and not conflict and prediction["status"]=="classified" else None
        trace.append({"stage":"route","status":"conflict" if conflict else prediction["status"],
                      "detail":("Alert code and model disagree" if conflict else (route or "No safe ML route"))})
        tools={}
        if route:
            for name,call in (("metric_timeline",lambda:timeline(incident,route,snapshots)),("runbook",lambda:runbook(route))):
                try:
                    tools[name]=call()
                    if not isinstance(tools[name],dict) or tools[name].get("status") not in ("ok","no_data"):
                        raise ValueError("invalid tool output")
                except Exception:
                    tools[name]={"status":"tool_error"}
                trace.append({"stage":name,"status":tools[name]["status"],"detail":"Read-only local data"})
                output["tools_executed"]+=1
        else:
            trace.append({"stage":"tools","status":"skipped","detail":"Guardrail: no safe route"})
        observed=summarize_metrics(tools.get("metric_timeline",{}))
        ready=bool(route and observed["status"]=="observed" and tools.get("runbook",{}).get("status")=="ok")
        if ready: state="evidence_ready"; recommendation=tools["runbook"]["check"]
        elif route: state="evidence_missing"; recommendation="Obtain missing local measurements or runbook context before drawing a conclusion."
        else: state="manual_triage"; recommendation="Inspect the original evidence manually; the model did not authorize a tool route."
        trace.append({"stage":"verify","status":state,"detail":"No root-cause or recovery claim; evidence only","metric_ids":observed["metric_ids"]})
        trace.append({"stage":"review_gate","status":"waiting","detail":"Human may record review or rejection. No operation is executed."})
        result={**incident,"router":prediction,"route":route,"route_conflict":conflict,"tools":tools,
                "metric_summary":observed,"state":state,"recommendation":recommendation,"trace":trace}
        result["review_id"]=fingerprint({k:result[k] for k in ("id","router","route","tools","metric_summary","recommendation","state")}|{"policy":POLICY_VERSION})
        assert len(tools)<=MAX_TOOLS
        output["incidents"].append(result)
    output["run_id"]=fingerprint(output)
    return output

def find_review(report, review_id):
    item=next((r for r in report["incidents"] if r["review_id"]==review_id),None)
    if item is None:raise ValueError("Unknown or stale review")
    return item

def record_review(report,review_id,choice,audit):
    if choice not in ("approve","reject"):raise ValueError("Invalid decision")
    item=find_review(report,review_id)
    entry={"at":datetime.now(timezone.utc).isoformat(),"review_id":review_id,"incident_id":item["id"],
           "run_id":report["run_id"],"selection":choice,"executed":False,
           "local_only":True,"evidence_ids":[r["id"] for r in item["evidence"]],"metric_ids":item["metric_summary"]["metric_ids"]}
    with Path(audit).open("a",encoding="utf-8") as f:f.write(json.dumps(entry,ensure_ascii=True)+"\n")
    return entry

def reviews(report,audit):
    latest,invalid={},0
    try:
        rows=read_bounded(audit)
    except FileNotFoundError:return latest,invalid
    current={i["review_id"]:i for i in report["incidents"]}
    for line in rows:
        try:
            entry=json.loads(line)
            if not isinstance(entry,dict) or not isinstance(entry.get("review_id"),str) or not isinstance(entry.get("at"),str) or dt_check(entry["at"]) is False or entry.get("executed") is not False or entry.get("local_only") is not True or entry.get("selection") not in ("approve","reject"):raise ValueError("Invalid")
            item=current.get(entry["review_id"])
            if item is None:continue
            if entry.get("incident_id")!=item["id"] or entry.get("evidence_ids")!=[r["id"] for r in item["evidence"]] or entry.get("metric_ids")!=item["metric_summary"]["metric_ids"]:raise ValueError("Evidence mismatch")
            latest[entry["review_id"]]=entry
        except (ValueError,TypeError):invalid+=1
    return latest,invalid
def dt_check(value):
    return datetime.fromisoformat(value.replace("Z","+00:00")).tzinfo is not None
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--input",type=Path,required=True);p.add_argument("--metrics",type=Path);p.add_argument("--audit",type=Path);p.add_argument("--decision",nargs=2)
    args=p.parse_args()
    try:
        if bool(args.audit)!=bool(args.decision):p.error("--audit requires --decision and vice versa")
        if args.audit and any(args.audit.resolve()==q.resolve() or (args.audit.exists() and q.exists() and args.audit.samefile(q)) for q in (args.input,args.metrics) if q):p.error("Audit must be separate from inputs")
        snapshots,issues=metrics_load(args.metrics);report=run_agent(read_bounded(args.input),snapshots);report["metric_issues"]=issues
        value=record_review(report,*args.decision,args.audit) if args.decision else report
        print(json.dumps(value,ensure_ascii=True,indent=2))
    except (OSError,ValueError,UnicodeError) as e:p.error(str(e))
if __name__=="__main__":main()
