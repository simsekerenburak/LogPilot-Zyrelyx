"""LogPilot v3 inspectable demo: Python stdlib HTTP, loopback by default."""
import argparse,json
from html import escape
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from secrets import compare_digest,token_urlsafe
from urllib.parse import urlsplit,parse_qs,urlencode
from agent import run_agent,metrics_load,read_bounded,reviews,record_review
ROOT=Path(__file__).resolve().parent
SCENARIOS={"orders":"demo_orders.jsonl","guardrails":"demo_guardrails.jsonl"}
def esc(value):return escape(str(value),quote=True)
def label(value):return esc(value.replace("_"," ").title())
def metric_chart(item):
    rows=item["tools"].get("metric_timeline",{}).get("observations",[])
    if not rows:return '<div class="empty">No matching measurements. No recovery or root-cause claim.</div>'
    high=max((r["value"] for r in rows),default=1) or 1
    return '<div class="chart">'+''.join(f'<div class="bar"><strong>{esc(r["value"])} {esc(r["unit"])}</strong><span class="track"><i style="width:{r["value"]/high*100:.1f}%"></i></span><code>{esc(r["metric_id"])}</code><small>{esc(r["ts"][11:19])}</small></div>' for r in rows)+'</div>'
def render(report, token, scenario, choices, bad, readonly=False):
    cards=[]
    for i,item in enumerate(report["incidents"]):
        decisions=choices.get(item["review_id"]);state="Pending review" if decisions is None else ("Review approved" if decisions["selection"]=="approve" else "Review rejected")
        status="pending" if decisions is None else decisions["selection"]
        suggestion=item["router"]; route=item["route"] or "Abstained"
        evidence=''.join(f'<li><code>{esc(row["id"])}</code><span>{esc(row["message"])}</span><small>{esc(row["level"])} · {esc(row["ts"])}</small></li>' for row in item["evidence"])
        trace=''.join(f'<li><b>{esc(t["stage"].replace("_"," ").upper())}</b><span class="tag">{label(t["status"])}</span><small>{esc(t["detail"])}</small></li>' for t in item["trace"])
        plan=item["tools"].get("runbook",{}); ref=plan.get("ref","No runbook selected")
        if readonly:form='<p class="muted">Hosted read-only mode: decision writes disabled.</p>'
        else:form=f'''<form method="post" action="/review"><input type="hidden" name="token" value="{esc(token)}"><input type="hidden" name="scenario" value="{esc(scenario)}"><input type="hidden" name="review_id" value="{esc(item["review_id"])}"><button class="approve" name="choice" value="approve">Approve review</button><button class="reject" name="choice" value="reject">Reject</button></form>'''
        summary=item["metric_summary"]; trend=summary["trend"].replace("_"," ")
        terms=', '.join(suggestion.get("matched_terms",[])) or "None"
        margin=suggestion.get("margin")
        cards.append(f'''<article class="incident"><div class="incident-top"><div><div class="eyebrow">INCIDENT {i+1:02} &nbsp; · &nbsp; {esc(item["service"])}</div><h2>{esc(item["code"])}</h2></div><div class="severity">{esc(item["severity"])}<b>{item["score"]:02}</b><small>priority</small></div></div>
<section class="badges"><span class="tag">{item["count"]} alert(s)</span><span class="tag hot">{label(item["state"])}</span><span class="tag {status}">{esc(state)}</span></section>
<div class="columns"><div class="panel"><h3>01 · Source evidence</h3><ul class="rows">{evidence}</ul></div>
<div class="panel"><h3>02 · ML router</h3><div class="route">{esc(route)}</div><p>{label(suggestion["status"])}{" · code conflict" if item["route_conflict"] else ""}</p><small>Recognized terms · {esc(terms)}<br>Log-score margin · {esc(margin if margin is not None else "not applicable")} (not probability)</small></div></div>
<div class="columns"><div class="panel"><h3>03 · Read-only metrics</h3><p class="muted">Scope: same service and metric, ±5 min · trend {esc(trend)}</p>{metric_chart(item)}</div><div class="panel"><h3>04 · Review proposal</h3><span class="tag">{esc(ref)}</span><p>{esc(item["recommendation"])}</p><small>{esc(plan.get("limit","No conclusions without tool evidence."))}</small><p class="safe">No external action. Human decision recorded locally.</p>{form}</div></div>
<details {'open' if i==0 else ''}><summary>Execution trace · {len(item["trace"])} stages</summary><ol class="trace">{trace}</ol></details><div class="finger">Review fingerprint: <code>{esc(item["review_id"][:18])}…</code></div></article>''')
    alerts=''.join(f'<li>Row {e["line"]}: {esc(e["reason"])}</li>' for e in report["issues"])
    stats=(len(report["incidents"]),report["tools_executed"],len(choices),report["external_actions"])
    stats_html=''.join(f'<div class="stat"><b>{v}</b><span>{n}</span></div>' for v,n in zip(stats,("incident groups","local tool calls","decisions logged","external actions")))
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LogPilot · Incident triage</title>
<style>
:root{{--bg:#09111c;--panel:#111e2e;--card:#122239;--text:#e5edf7;--muted:#a6b8ce;--accent:#64e7d0;--line:#294158;--lime:#b9f4c8}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}} a{{color:var(--accent);text-decoration:none}}main{{max-width:1160px;margin:0 auto;padding:28px}}header{{display:flex;justify-content:space-between;align-items:center;margin-bottom:22px;gap:12px;flex-wrap:wrap}}.brand{{font-size:26px;font-weight:800;letter-spacing:-1px}}.brand b{{color:var(--accent)}}.muted,small{{color:var(--muted)}}.tag{{display:inline-block;border:1px solid #35506a;border-radius:5px;padding:5px 9px;font-size:12px;color:#b4c6da;background:#162940;overflow-wrap:anywhere}}.tag.hot{{color:#f4c987}}.tag.approve{{color:var(--lime)}}.tag.reject{{color:#ffb2ae}}.hero{{background:linear-gradient(140deg,#153341,#142339);border:1px solid var(--line);border-radius:16px;padding:24px;margin-bottom:20px}}.hero h1{{font-size:36px;letter-spacing:-1.3px;margin:0 0 7px;line-height:1.12}}.hero p{{margin:10px 0;color:#cbd9e8;max-width:760px}}.nav{{display:flex;gap:9px;flex-wrap:wrap;margin-top:17px}}.nav a{{padding:9px 14px;border:1px solid var(--line);border-radius:9px;color:var(--text);background:#182c43}}.nav a.active{{background:#2d625f;border-color:#68d4c6}}.stats{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:20px}}.stat,.panel{{background:var(--panel);border:1px solid var(--line);padding:14px;border-radius:10px;min-width:0}}.stat b{{font-size:30px;display:block;color:var(--accent)}}.stat span{{color:var(--muted);font-size:13px}}.incident{{background:var(--card);border:1px solid var(--line);border-radius:15px;padding:20px;margin-bottom:20px}}.incident-top{{display:flex;justify-content:space-between;align-items:start;gap:10px}}.eyebrow{{color:var(--accent);font-size:12px;letter-spacing:.7px;font-weight:700}}h2{{margin:4px 0;font-size:30px}}h3{{font-size:16px;margin:0 0 12px;color:#cde0f3}}.severity{{color:#ffcd8f;text-align:right;font-weight:700;font-size:12px}}.severity b{{display:block;font-size:29px;line-height:1}}.severity small{{font-weight:400}}.badges{{display:flex;gap:7px;flex-wrap:wrap;margin:11px 0 15px}}.columns{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:12px}}.rows,.trace{{list-style:none;margin:0;padding:0}}.rows li,.trace li{{margin:6px 0;padding:9px 10px;background:#172b41;border-radius:7px;overflow-wrap:anywhere}}.rows li code{{color:var(--accent);margin-right:10px}}.rows li small,.trace li small{{display:block;margin-top:4px}}.route{{font-size:26px;color:var(--accent);font-weight:800}}.chart{{display:grid;gap:8px}}.bar{{display:grid;grid-template-columns:85px minmax(30px,1fr) 38px 61px;align-items:center;gap:7px;font-size:13px}}.bar code{{color:var(--accent)}}.bar .track{{background:#263e59;height:12px;border-radius:7px;overflow:hidden}}.track i{{background:linear-gradient(90deg,#226e76,#66e6cc);height:12px;display:block;border-radius:7px}}.safe{{color:var(--lime);font-size:12px}}.empty{{color:#a9bbcc;padding:10px 12px;border:1px dashed var(--line);border-radius:8px}}form{{display:flex;flex-wrap:wrap;gap:8px}}button{{font:inherit;font-weight:700;border:1px solid #456078;border-radius:8px;padding:8px 12px;cursor:pointer;color:#f2f8fd;background:#20364f}}button.approve{{background:#1e5e5d;border-color:#75d3c8}}button.reject{{background:#402a39;border-color:#a76872}}button:hover,a:hover{{filter:brightness(1.15)}}button:focus-visible,a:focus-visible,summary:focus-visible{{outline:3px solid #fff;outline-offset:3px}}details{{border-top:1px solid var(--line);padding:12px 0}}summary{{color:var(--accent);cursor:pointer;font-weight:700}}.trace li{{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 8px}}.trace li small{{grid-column:1/-1}}.finger{{color:var(--muted);font-size:12px;overflow-wrap:anywhere}}footer{{padding:2px 0 20px;color:var(--muted)}}@media(max-width:700px){{main{{padding:14px}}.columns{{grid-template-columns:minmax(0,1fr)}}.stats{{grid-template-columns:repeat(2,minmax(0,1fr))}}.hero h1{{font-size:29px}}.incident{{padding:13px}}.bar{{grid-template-columns:76px minmax(20px,1fr) 35px 48px;font-size:11px}}h2{{font-size:24px}}}}
</style></head><body><main><header><div class="brand">Log<b>Pilot</b> <small>v3</small></div><span class="tag">LOCAL · SYNTHETIC WORKSPACE</span></header><section class="hero"><div class="eyebrow">AGENTIC OPERATIONS TRIAGE</div><h1>From noisy alerts to traceable reviews.</h1><p>Offline ML routes evidence to an allowlisted metric timeline and runbook. The agent produces a bounded, read-only proposal; people decide. Nothing is remediated automatically.</p><div class="nav"><a class="{'active' if scenario=='orders' else ''}" href="/?scenario=orders">Orders · working path</a><a class="{'active' if scenario=='guardrails' else ''}" href="/?scenario=guardrails">Guardrails · failure paths</a><a href="/report?scenario={esc(scenario)}">Export JSON ↗</a></div></section><section class="stats">{stats_html}</section>
{f'<p role="alert">{bad} malformed audit row(s) ignored.</p>' if bad else ''}
{''.join(cards) or '<p>No alert group.</p>'}
<section class="panel"><h3>Input validation · {len(report["issues"])} quarantined row(s)</h3><ul>{alerts or '<li>No issues</li>'}</ul><p class="muted">Run fingerprint: <code>{esc(report["run_id"][:20])}…</code></p></section><footer>LogPilot · deterministic grouping + local text ML · no network, credentials, shell or production integration.</footer></main></body></html>'''

def handler_for(audit,readonly=False):
    token=token_urlsafe(32)
    def report_for(scenario):
        metrics,metric_issues=metrics_load(ROOT/"demo_metrics.jsonl")
        report=run_agent(read_bounded(ROOT/SCENARIOS[scenario]),metrics)
        report["metric_issues"]=metric_issues;return report
    class Handler(BaseHTTPRequestHandler):
        def common(self,status,ctype,body):
            self.send_response(status);self.send_header("Content-Type",ctype)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options","nosniff");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            try:
                u=urlsplit(self.path);q=parse_qs(u.query,max_num_fields=1);scenario=q.get("scenario",["orders"])
                if len(scenario)!=1 or scenario[0] not in SCENARIOS:self.send_error(400);return
                scenario=scenario[0]
                if u.path not in ("/","/report"):self.send_error(404);return
                report=report_for(scenario);latest,bad=({},0) if readonly else reviews(report,audit)
                if u.path=="/report":self.common(200,"application/json; charset=utf-8",json.dumps({"report":report,"reviews":list(latest.values()),"invalid_audit":bad},ensure_ascii=True,indent=2).encode());return
                self.common(200,"text/html; charset=utf-8",render(report,token,scenario,latest,bad,readonly).encode())
            except (OSError,ValueError,UnicodeError):self.send_error(400,"Invalid input or local audit")
        def do_POST(self):
            if self.path!="/review":self.send_error(404);return
            if readonly:self.send_error(403,"Read-only mode");return
            try:
                if self.headers.get_content_type()!="application/x-www-form-urlencoded":self.send_error(415);return
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=4096:raise ValueError("Bad body")
                form=parse_qs(self.rfile.read(n).decode(),max_num_fields=4)
                if set(form)!={"token","scenario","review_id","choice"} or any(len(v)!=1 for v in form.values()):raise ValueError("Bad form")
                if not compare_digest(form["token"][0],token):self.send_error(403);return
                scenario=form["scenario"][0]
                if scenario not in SCENARIOS:raise ValueError("Bad scenario")
                record_review(report_for(scenario),form["review_id"][0],form["choice"][0],audit)
                self.send_response(303);self.send_header("Location","/?"+urlencode({"scenario":scenario}));self.send_header("Content-Length","0");self.end_headers()
            except (OSError,ValueError,TypeError,UnicodeError):self.send_error(400,"Review could not be recorded")
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--port",type=int,default=8765);p.add_argument("--audit",type=Path,default=Path("reviews.jsonl"));p.add_argument("--host",default="127.0.0.1",choices=("127.0.0.1","0.0.0.0"));p.add_argument("--readonly",action="store_true");args=p.parse_args()
    if args.host!="127.0.0.1" and not args.readonly:p.error("Non-loopback mode requires --readonly")
    if not args.readonly:
        sources=[ROOT/name for name in (*SCENARIOS.values(),"demo_metrics.jsonl")]
        if any(args.audit.resolve()==s.resolve() or (args.audit.exists() and args.audit.samefile(s)) for s in sources):p.error("Audit path must not be an input")
    with HTTPServer((args.host,args.port),handler_for(args.audit,args.readonly)) as server:
        print(f"LogPilot: http://{args.host}:{server.server_port}",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
if __name__=="__main__":main()
