import http.client
from http.server import HTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode

from logpilot import analyse, record_decision, latest_decisions
from local_ui import handler_for, render
from triage_model import Classifier, TRAIN, HELD_OUT, add_model_hints

ROOT = Path(__file__).parent
SAMPLE = ROOT / "sample.jsonl"

class Tests(unittest.TestCase):
    def setUp(self):
        self.report = analyse(SAMPLE.read_text(encoding="utf-8").splitlines())

    def test_priority_evidence_and_repeated_alerts(self):
        items = self.report["incidents"]
        self.assertEqual([i["service"] for i in items], ["storage", "gateway", "worker"])
        self.assertEqual(items[1]["count"], 3)
        self.assertEqual([r["id"] for r in items[1]["evidence"]], ["A01", "A02", "A03"])

    def test_bad_and_duplicate_lines(self):
        self.assertEqual([issue["line"] for issue in self.report["issues"]], [8, 9])
        self.assertIn("tekrar event id", self.report["issues"][0]["reason"])
        report = analyse(['null', '{"id": "ok", "service":"gateway", "code":"LATENCY","level":[] }'])
        self.assertEqual(report["incidents"], [])
        self.assertEqual(len(report["issues"]), 2)

    def test_input_order_for_valid_events(self):
        initial = SAMPLE.read_text(encoding="utf-8").splitlines()[:7]
        self.assertEqual(analyse(initial), analyse(reversed(initial)))

    def test_group_isolated_by_service_and_code(self):
        first = json.loads(SAMPLE.read_text(encoding="utf-8").splitlines()[0])
        versions = [first, dict(first, id="b", service="other"), dict(first, id="c", code="OTHER")]
        self.assertEqual(len(analyse(map(json.dumps, versions))["incidents"]), 3)

    def test_decisions_append_and_no_execution(self):
        with TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            i = self.report["incidents"][0]
            for selection in ("approve", "reject"):
                result = record_decision(self.report, i["id"], selection, audit)
                self.assertFalse(result["executed"])
                self.assertEqual(result["evidence_ids"], ["C01"])
            for selection, iid in (("approve", "bogus"), ("unknown", i["id"])):
                with self.assertRaises(ValueError):
                    record_decision(self.report, iid, selection, audit)
            self.assertEqual([json.loads(r)["selection"] for r in audit.read_text().splitlines()],
                             ["approve", "reject"])

    def test_cli_end_to_end(self):
        with TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            command = [sys.executable, str(ROOT / "logpilot.py"), "--input", str(SAMPLE)]
            result = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout), self.report)
            iid = self.report["incidents"][0]["id"]
            decision = subprocess.run(command + ["--decision", iid, "approve", "--audit", str(audit)],
                                      capture_output=True, text=True, check=True)
            self.assertFalse(json.loads(decision.stdout)["executed"])
            self.assertEqual(len(audit.read_text().splitlines()), 1)
            blocked = subprocess.run(command + ["--decision", iid, "approve", "--audit", str(SAMPLE)],
                                     capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 2)

    def test_html_escapes_log_message(self):
        self.report["incidents"][0]["evidence"][0]["message"] = "<script>alert(1)</script>"
        html = render(self.report, "test")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_model_separate_synthetic_examples(self):
        model = Classifier()
        self.assertTrue(set(TRAIN).isdisjoint(HELD_OUT))
        observed = [model.classify(message)["label"] for _, message in HELD_OUT]
        self.assertEqual(observed, ["LATENCY", "LATENCY", "CPU", "CPU", "ERROR_RATE", None])
        self.assertEqual(sum(result == row[0] for result, row in zip(observed, HELD_OUT)), 5)

    def test_model_cli_opt_in(self):
        response = subprocess.run([sys.executable, str(ROOT / "logpilot.py"), "--input",
                                   str(SAMPLE), "--model"], capture_output=True, text=True, check=True)
        got = json.loads(response.stdout)["incidents"]
        self.assertEqual(got[1]["model_hint"]["label"], "LATENCY")
        self.assertNotIn("model_hint", self.report["incidents"][1])

    def test_model_abstains_and_preserves_report_identity(self):
        self.assertIsNone(Classifier().classify("zog blip unknown")["label"])
        base = json.loads(json.dumps(self.report))
        add_model_hints(self.report)
        for item in self.report["incidents"]:
            self.assertIn("model_hint", item)
            item.pop("model_hint")
        self.assertEqual(base, self.report)

    def test_single_service_demo(self):
        sample = ROOT / "demo_orders.jsonl"
        report = analyse(sample.read_text(encoding="utf-8").splitlines())
        self.assertEqual(len(report["incidents"]), 2)
        self.assertEqual({i["service"] for i in report["incidents"]}, {"orders-service"})
        self.assertEqual(report["incidents"][0]["code"], "CPU_HIGH")
        self.assertEqual([r["id"] for r in report["incidents"][0]["evidence"]], ["D02", "D03", "D04"])
        self.assertEqual(report["incidents"][0]["score"], 12)
        self.assertEqual(report["issues"][0]["line"], 7)

    def test_latest_decision_persistence_and_bad_record(self):
        iid = self.report["incidents"][0]["id"]
        with TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            self.assertEqual(latest_decisions(self.report, audit), ({}, 0))
            record_decision(self.report, iid, "approve", audit)
            record_decision(self.report, iid, "reject", audit)
            with audit.open("a", encoding="utf-8") as f:
                f.write("{bad record}\n")
                f.write(json.dumps({"incident_id": iid, "selection": "approve", "executed": False,
                                    "at": "test", "evidence_ids": ["forged"]}) + "\n")
            latest, invalid = latest_decisions(self.report, audit)
            self.assertEqual(invalid, 2)
            self.assertEqual(latest[iid]["selection"], "reject")
            self.assertFalse(latest[iid]["executed"])
            self.assertIn("Reddedildi", render(self.report, "test", decisions=latest, invalid=invalid))
            self.assertIn("2 geçersiz karar", render(self.report, "test", decisions=latest, invalid=invalid))

    def test_decision_does_not_transfer_to_changed_evidence(self):
        with TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            initial = SAMPLE.read_text(encoding="utf-8").splitlines()[0]
            before = analyse([initial])
            record_decision(before, before["incidents"][0]["id"], "approve", audit)
            changed = json.loads(initial)
            changed["message"] += " (new measurement)"
            after = analyse([json.dumps(changed)])
            self.assertNotEqual(before["incidents"][0]["id"], after["incidents"][0]["id"])
            self.assertEqual(latest_decisions(after, audit), ({}, 0))

    def test_loopback_ui_get_and_post(self):
        with TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            with HTTPServer(("127.0.0.1", 0), handler_for(self.report, audit)) as server:
                worker = Thread(target=server.serve_forever, daemon=True)
                worker.start()
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    conn.request("GET", "/")
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    page = response.read().decode()
                    self.assertIn("C01", page)
                    token = re.search(r'name="token" value="([^"]+)"', page).group(1)
                    iid = self.report["incidents"][0]["id"]
                    for choice, csrf, status in (("approve", "wrong", 403),
                                                  ("approve", token, 303), ("reject", token, 303)):
                        body = urlencode(dict(id=iid, token=csrf, choice=choice))
                        conn.request("POST", "/decision", body=body)
                        receipt = conn.getresponse()
                        self.assertEqual(receipt.status, status)
                        receipt.read()
                        if status == 303:
                            self.assertEqual(receipt.getheader("Location"), "/")
                            for _ in range(2):  # refresh does not append another record
                                conn.request("GET", "/")
                                page = conn.getresponse().read().decode()
                                self.assertIn("Karar: <strong>" + ("Onaylandı" if choice == "approve" else "Reddedildi"), page)
                    self.assertEqual([json.loads(r)["selection"] for r in audit.read_text().splitlines()],
                                     ["approve", "reject"])
                finally:
                    conn.close()
                    server.shutdown()
                    worker.join()

if __name__ == "__main__":
    unittest.main()
