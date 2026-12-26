import http.client,json,re,sys,subprocess,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import HTTPServer
from threading import Thread
from urllib.parse import urlencode
from unittest.mock import patch
from agent import run_agent,metrics_load,read_bounded,reviews,record_review
from agent_model import Router,HOLDOUT,TRAIN
from dashboard import handler_for,render
ROOT=Path(__file__).resolve().parent
class AgentTests(unittest.TestCase):
    def setUp(self):
        self.lines=read_bounded(ROOT/"demo_orders.jsonl")
        self.metrics,_=metrics_load(ROOT/"demo_metrics.jsonl")
        self.report=run_agent(self.lines,self.metrics)
        self.cpu=self.report["incidents"][0]
    def test_model_baseline(self):
        self.assertEqual(len([p for v in TRAIN.values() for p in v]),30)
        self.assertTrue(all(s not in [p for v in TRAIN.values() for p in v] for _,s in HOLDOUT))
        self.assertEqual([Router().classify(s)["label"] for _,s in HOLDOUT],[x for x,_ in HOLDOUT])
    def test_full_workflow_and_evidence(self):
        self.assertEqual([i["route"] for i in self.report["incidents"]],["CPU","QUEUE"])
        self.assertEqual([i["state"] for i in self.report["incidents"]],["evidence_ready","evidence_ready"])
        self.assertEqual(self.report["tools_executed"],4)
        self.assertEqual(self.report["external_actions"],0)
        self.assertEqual([r["id"] for r in self.cpu["evidence"]],["D02","D03","D04"])
        self.assertEqual(self.cpu["metric_summary"]["metric_ids"],["M01","M02","M03","M04","M05"])
        self.assertEqual(self.cpu["metric_summary"]["latest"],61)
        self.assertEqual(self.cpu["metric_summary"]["trend"],"falling")
        self.assertEqual([r["stage"] for r in self.cpu["trace"]],["group","route","metric_timeline","runbook","verify","review_gate"])
        self.assertEqual(len(self.report["issues"]),1)
    def test_input_order_stable_without_invalid_rows(self):
        a=run_agent(self.lines[:-1],self.metrics)
        b=run_agent(reversed(self.lines[:-1]),self.metrics)
        self.assertEqual(a,b)
    def test_guardrails_and_tool_budget(self):
        result=run_agent(read_bounded(ROOT/"demo_guardrails.jsonl"),self.metrics)
        by={i["code"]:i for i in result["incidents"]}
        self.assertTrue(by["CPU_HIGH"]["route_conflict"]);self.assertIsNone(by["CPU_HIGH"]["route"])
        self.assertEqual(by["CPU_HIGH"]["tools"],{})
        self.assertEqual(by["UNKNOWN"]["state"],"manual_triage")
        self.assertEqual(by["TIMEOUT"]["state"],"evidence_missing")
        self.assertEqual(by["TIMEOUT"]["metric_summary"]["metric_ids"],[])
        self.assertEqual(result["tools_executed"],2)
    def test_model_failure_abstains(self):
        class Broken:
            def classify(self,_):raise RuntimeError("offline model failed")
        result=run_agent(self.lines,self.metrics,model=Broken())
        self.assertEqual(result["tools_executed"],0)
        self.assertTrue(all(i["router"]["status"]=="model_error" for i in result["incidents"]))
    def test_tool_failure_no_claim(self):
        with patch("agent.timeline",side_effect=RuntimeError("tool failed")):
            result=run_agent(self.lines,self.metrics)
        self.assertEqual(result["incidents"][0]["tools"]["metric_timeline"]["status"],"tool_error")
        self.assertEqual(result["incidents"][0]["state"],"evidence_missing")
        self.assertFalse(result["incidents"][0]["metric_summary"]["metric_ids"])
    def test_metric_isolation_invalid_and_missing(self):
        r=dict(self.metrics[0],value="NaN",metric_id="INVALID")
        result=run_agent(self.lines,self.metrics+[r])
        self.assertNotIn("M07",result["incidents"][0]["metric_summary"]["metric_ids"])
        self.assertNotIn("M08",result["incidents"][0]["metric_summary"]["metric_ids"])
        self.assertEqual(result["incidents"][0]["tools"]["metric_timeline"]["ignored_invalid"],1)
    def test_review_binding_to_metric_state(self):
        with TemporaryDirectory() as td:
            audit=Path(td)/"audit"
            record_review(self.report,self.cpu["review_id"],"approve",audit)
            latest,_=reviews(self.report,audit)
            self.assertFalse(latest[self.cpu["review_id"]]["executed"])
            m=[dict(x,value=60) if x["metric_id"]=="M05" else x for x in self.metrics]
            other=run_agent(self.lines,m)
            self.assertNotEqual(other["incidents"][0]["review_id"],self.cpu["review_id"])
            self.assertEqual(reviews(other,audit),({},0))
            with self.assertRaises(ValueError):record_review(other,self.cpu["review_id"],"approve",audit)
    def test_malformed_audit_ignored(self):
        with TemporaryDirectory() as td:
            p=Path(td)/"audit";p.write_text("bad\n")
            record_review(self.report,self.cpu["review_id"],"reject",p)
            good=json.loads(p.read_text().splitlines()[1]);good["executed"]=True
            with p.open("a") as f:f.write(json.dumps(good)+"\n")
            found,bad=reviews(self.report,p)
            self.assertEqual(bad,2);self.assertEqual(found[self.cpu["review_id"]]["selection"],"reject")
    def test_cli_real(self):
        proc=subprocess.run([sys.executable,"-B",str(ROOT/"agent.py"),"--input",str(ROOT/"demo_orders.jsonl"),"--metrics",str(ROOT/"demo_metrics.jsonl")],check=True,capture_output=True,text=True)
        self.assertEqual(json.loads(proc.stdout)["run_id"],self.report["run_id"])
    def test_html_escape(self):
        self.cpu["evidence"][0]["message"]="<script>malicious</script>"
        page=render(self.report,"token","orders",{},0)
        self.assertNotIn("<script>",page);self.assertIn("&lt;script&gt;",page)
    def test_bounded_inputs(self):
        with TemporaryDirectory() as td:
            p=Path(td)/"input";p.write_bytes(b"x"*2000001)
            with self.assertRaises(ValueError):read_bounded(p)
    def test_http_review_export_and_prg(self):
        with TemporaryDirectory() as td:
            audit=Path(td)/"audit"
            with HTTPServer(("127.0.0.1",0),handler_for(audit)) as server:
                worker=Thread(target=server.serve_forever,daemon=True);worker.start()
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                try:
                    c.request("GET","/?scenario=orders");r=c.getresponse();self.assertEqual(r.status,200);html=r.read().decode()
                    token=re.search(r'name="token" value="([^"]+)"',html).group(1)
                    for tok,choice,status in (("wrong","approve",403),(token,"approve",303),(token,"reject",303)):
                        data=urlencode(dict(token=tok,scenario="orders",review_id=self.cpu["review_id"],choice=choice))
                        c.request("POST","/review",data,{"Content-Type":"application/x-www-form-urlencoded"})
                        r=c.getresponse();self.assertEqual(r.status,status);r.read()
                    c.request("GET","/report?scenario=orders");r=c.getresponse();body=json.loads(r.read())
                    self.assertEqual(body["reviews"][0]["selection"],"reject");self.assertFalse(body["reviews"][0]["executed"])
                    self.assertEqual(len(audit.read_text().splitlines()),2)
                    c.request("GET","/?scenario=bad");r=c.getresponse();self.assertEqual(r.status,400);r.read()
                finally:c.close();server.shutdown();worker.join()
    def test_readonly_host_rejects_review(self):
        with TemporaryDirectory() as td:
            p=Path(td)/"audit"
            with HTTPServer(("127.0.0.1",0),handler_for(p,readonly=True)) as s:
                t=Thread(target=s.serve_forever,daemon=True);t.start()
                c=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=3)
                try:
                    c.request("GET","/");r=c.getresponse();html=r.read().decode();self.assertIn("Hosted read-only mode",html)
                    c.request("POST","/review","x",{"Content-Type":"application/x-www-form-urlencoded"})
                    r=c.getresponse();self.assertEqual(r.status,403);r.read();self.assertFalse(p.exists())
                finally:c.close();s.shutdown();t.join()
if __name__=="__main__":unittest.main()
