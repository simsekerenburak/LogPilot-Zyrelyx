"""Allowlisted, in-process read-only evidence tools. No shell, HTTP, or arbitrary files."""
from datetime import datetime, timedelta
import math
import re

METRIC_UNITS={"CPU":"%","LATENCY":"ms","QUEUE":"items","ERROR_RATE":"%","TIMEOUT":"count"}
RUNBOOKS={
 "CPU": {"ref":"RB-CPU-01","check":"Review CPU utilization and request load during the alert interval. Check whether the newest reading remains elevated.","limit":"Measurements alone do not establish causality."},
 "LATENCY":{"ref":"RB-LAT-01","check":"Compare latency measurements during the interval; review request timing distribution.","limit":"No trace or upstream correlation is supplied."},
 "QUEUE":{"ref":"RB-QUEUE-01","check":"Review queue depth and compare enqueue/dequeue rates for the interval.","limit":"Only queue depth is available in the demo."},
 "ERROR_RATE":{"ref":"RB-ERR-01","check":"Review the error ratio and request volume with representative error samples.","limit":"No request-level trace or restart authorization."},
 "TIMEOUT":{"ref":"RB-TIME-01","check":"Review timed-out call counts and compare event timing with service status.","limit":"Underlying network state has not been measured."},
}
NAME=re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")

def dt(s): return datetime.fromisoformat(s.replace("Z","+00:00"))
def timeline(incident,kind,snapshots):
    """Return only same-service, type-correct observations in a bounded window."""
    stamps=[dt(e["ts"]) for e in incident["evidence"]]
    start,end=min(stamps)-timedelta(minutes=5),max(stamps)+timedelta(minutes=5)
    accepted=[]; rejected=0; seen=set()
    for r in snapshots:
        if not isinstance(r,dict): rejected+=1; continue
        if r.get("service")!=incident["service"] or r.get("kind")!=kind: continue
        try:
            value=r["value"]; when=dt(r["ts"]); key=r["metric_id"]
            if type(value) not in (int,float) or not math.isfinite(value) or value<0 or (kind in ("CPU","ERROR_RATE") and value>100):
                raise ValueError("invalid metric")
            if not isinstance(key,str) or not NAME.fullmatch(key) or key in seen or when.tzinfo is None:
                raise ValueError("invalid metric id/time")
            if not start<=when<=end: continue
            seen.add(key)
            accepted.append({"metric_id":key,"ts":r["ts"],"value":value,"unit":METRIC_UNITS[kind]})
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError): rejected+=1
    accepted.sort(key=lambda x:(dt(x["ts"]),x["metric_id"]))
    accepted=accepted[-30:]
    return {"status":"ok" if accepted else "no_data","observations":accepted,"ignored_invalid":rejected,
            "scope":{"service":incident["service"],"kind":kind,"start":start.isoformat(),"end":end.isoformat()}}

def runbook(kind):
    if kind not in RUNBOOKS: return {"status":"no_data"}
    return {"status":"ok",**RUNBOOKS[kind]}

def summarize_metrics(result):
    rows=result.get("observations",[])
    if not rows:return {"status":"unavailable","trend":"unknown","metric_ids":[]}
    v=[r["value"] for r in rows]; unit=rows[0]["unit"]
    trend="single_reading" if len(v)==1 else "rising" if v[-1]>v[0] else "falling" if v[-1]<v[0] else "flat"
    return {"status":"observed","trend":trend,"minimum":min(v),"maximum":max(v),"latest":v[-1],
            "unit":unit,"metric_ids":[r["metric_id"] for r in rows]}
