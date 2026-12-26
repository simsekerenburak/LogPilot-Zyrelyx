"""Capture a real local HTTP run, with an isolated audit; no external calls."""
import http.client,json,re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import HTTPServer
from urllib.parse import urlencode
from dashboard import handler_for
ROOT=Path(__file__).resolve().parent

def capture():
    with TemporaryDirectory() as td:
        audit=Path(td)/"review.jsonl"
        with HTTPServer(("127.0.0.1",0),handler_for(audit)) as s:
            t=Thread(target=s.serve_forever,daemon=True);t.start()
            c=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=3)
            transcript=[]
            def call(method,path,body=None):
                headers={"Content-Type":"application/x-www-form-urlencoded"} if body else {}
                c.request(method,path,body,headers);r=c.getresponse();raw=r.read();transcript.append({"method":method,"path":path,"status":r.status})
                return r.status,raw
            try:
                code,html=call("GET","/?scenario=orders");assert code==200
                token=re.search(r'name="token" value="([^"]+)"',html.decode()).group(1)
                code,data=call("GET","/report?scenario=orders");assert code==200
                before=json.loads(data);inc=before["report"]["incidents"];assert len(before["reviews"])==0
                for item,selection in zip(inc,("approve","reject")):
                    body=urlencode(dict(token=token,scenario="orders",review_id=item["review_id"],choice=selection))
                    code,_=call("POST","/review",body);assert code==303
                code,after_html=call("GET","/?scenario=orders");assert code==200
                assert b"Review approved" in after_html and b"Review rejected" in after_html
                code,after_json=call("GET","/report?scenario=orders");assert code==200
                after=json.loads(after_json)
                code,guardrail=call("GET","/report?scenario=guardrails");assert code==200
                result={"requests":transcript,"before":before,"after":after,"guardrails":json.loads(guardrail)}
                assert len(after["reviews"])==2 and not any(v["executed"] for v in after["reviews"])
                assert before["report"]["run_id"]==after["report"]["run_id"]
                assert len(audit.read_text().splitlines())==2
                return result
            finally:c.close();s.shutdown();t.join()

if __name__=="__main__":
    p=ROOT/"demo_capture.json";p.write_text(json.dumps(capture(),indent=2,ensure_ascii=True),encoding="utf-8")
    print(p.name)
