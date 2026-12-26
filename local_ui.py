"""Single-screen local demo; no network beyond loopback."""
import argparse
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import parse_qs
from logpilot import analyse, record_decision, latest_decisions

def render(report, token, status="", decisions=None, invalid=0):
    decisions = decisions or {}
    cards = []
    for item in report["incidents"]:
        title = escape(item["service"] + " / " + item["code"])
        evidence = "".join(
            "<li><code>" + escape(row["id"]) + "</code> " + escape(row["ts"]) + ": " +
            escape(row["message"]) + "</li>" for row in item["evidence"])
        hint = item.get("model_hint")
        advisory = ""
        if hint:
            label = hint["label"] or "yetersiz veya belirsiz kanıt"
            advisory = "<p><small>Model ipucu: " + escape(label) + " · " + escape(hint.get("suggested_review", "Öneri verilmedi.")) + "</small></p>"
        decision = decisions.get(item["id"])
        state = "Bekliyor" if decision is None else ("Onaylandı" if decision["selection"] == "approve" else "Reddedildi")
        cards.append(f'''<article><h2>{title}</h2>
        <p class="decision">Karar: <strong>{state}</strong></p>
        <p>{item["severity"]} · {item["count"]} kayıt · Öncelik: {item["score"]}</p>
        <ul>{evidence}</ul><p>{escape(item["suggested_check"])}</p>{advisory}
        <form method="post" action="/decision">
          <input type="hidden" name="id" value="{item["id"]}">
          <input type="hidden" name="token" value="{token}">
          <button name="choice" value="approve">Onayla</button>
          <button name="choice" value="reject">Reddet</button>
        </form></article>''')
    problems = "".join(f'<li>Satır {e["line"]}: {escape(e["reason"])}</li>' for e in report["issues"])
    return f'''<!doctype html><html lang="tr"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>LogPilot</title>
    <style>body{{font:16px system-ui;background:#0f172a;color:#f8fafc;margin:2rem auto;
    padding:0 1rem;max-width:800px}} article{{background:#1e293b;border:1px solid #475569;
    padding:1rem;border-radius:12px;margin:1rem 0}} button{{padding:.5rem .9rem;margin-right:.4rem}}
    code{{color:#a5f3fc}} small{{color:#cbd5e1}}</style><h1>LogPilot</h1>
    <p>Sentetik operasyon verisi · Çevrimdışı prototip</p>
    <small>Onay ve ret yalnız yerel karar dosyasına yazılır. Komut çalıştırılmaz.</small>
    <p role="status">{escape(status)}</p>
    <p>{len(report["incidents"])} uyarı grubu · {len(decisions)} karar · {len(report["incidents"])-len(decisions)} bekliyor</p>
    {f'<p role="alert">{invalid} geçersiz karar satırı atlandı.</p>' if invalid else ''}{''.join(cards) or '<p>İncelenecek uyarı yok.</p>'}
    <h2>Ayrıştırma uyarıları</h2><ul>{problems or '<li>Yok</li>'}</ul></html>'''

def handler_for(report, audit):
    token = token_urlsafe(24)
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status=200, notice=""):
            try:
                decisions, invalid = latest_decisions(report, audit)
            except (OSError, UnicodeError):
                self.send_error(500, "Decision log unreadable")
                return
            body = render(report, token, notice, decisions, invalid).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                self.reply()
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != "/decision":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4096:
                    raise ValueError("geçersiz boyut")
                form = parse_qs(self.rfile.read(size).decode("utf-8"), max_num_fields=3)
                if form.get("token") != [token]:
                    self.send_error(403)
                    return
                if len(form.get("id", [])) != 1 or len(form.get("choice", [])) != 1:
                    raise ValueError("geçersiz form")
                record_decision(report, form["id"][0], form["choice"][0], audit)
            except (ValueError, OSError):
                self.reply(400, "Karar kaydedilemedi.")
                return
            # POST/redirect/GET prevents a simple page refresh from re-appending a decision.
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
    return Handler

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--audit", type=Path, default=Path("decisions.jsonl"))
    p.add_argument("--model", action="store_true", help="İsteğe bağlı çevrimdışı model ipucu")
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args()
    if args.audit.resolve() == args.input.resolve() or (args.audit.exists() and args.audit.samefile(args.input)):
        p.error("girdi ve karar dosyası ayrı olmalı")
    with args.input.open(encoding="utf-8-sig") as f:
        report = analyse(f)
    if args.model:
        from triage_model import add_model_hints
        add_model_hints(report)
    with HTTPServer(("127.0.0.1", args.port), handler_for(report, args.audit)) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
