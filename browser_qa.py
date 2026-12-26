"""Optional human/browser verification. Not executed in the cloud test environment."""
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import HTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright
from dashboard import handler_for
import os

def verify():
    with TemporaryDirectory() as td, sync_playwright() as p:
        audit=Path(td)/"reviews.jsonl"
        browser_path=os.environ.get("CHROME_PATH")
        args={"headless":True}
        if browser_path:args["executable_path"]=browser_path
        browser=p.chromium.launch(**args)
        with HTTPServer(("127.0.0.1",0),handler_for(audit)) as server:
            worker=Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                page=browser.new_page(viewport={"width":1366,"height":768})
                origin=f"http://127.0.0.1:{server.server_port}"
                page.goto(origin)
                assert page.locator("article.incident").count()==2
                assert page.get_by_text("D02",exact=True).is_visible()
                # Human approval records rather than executes an action.
                page.locator("article.incident").first.get_by_role("button",name="Approve review").click()
                page.get_by_text("Review approved",exact=True).wait_for()
                page.locator("article.incident").nth(1).get_by_role("button",name="Reject").click()
                page.get_by_text("Review rejected",exact=True).wait_for()
                page.reload()
                assert page.get_by_text("Review approved",exact=True).is_visible()
                assert page.get_by_text("Review rejected",exact=True).is_visible()
                assert len(audit.read_text().splitlines())==2
                for width,height in ((1366,768),(390,844),(320,640)):
                    page.set_viewport_size({"width":width,"height":height})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Horizontal overflow at {width}"
                page.get_by_role("link",name="Guardrails · failure paths").click()
                assert page.get_by_text("Manual Triage",exact=True).count()==2
                assert page.get_by_text("Evidence Missing",exact=True).count()==1
                print("Browser QA passed: two groups, approve/reject persistence, three viewport widths, guardrail view")
            finally:
                server.shutdown();worker.join();browser.close()
if __name__=="__main__":verify()
