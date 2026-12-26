"""Offline deterministic incident triage, Python 3.9+."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from datetime import datetime, timezone

LEVEL = {"INFO": 0, "WARN": 1, "ERROR": 2, "CRITICAL": 3}
NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
CODES = {
    "CPU_HIGH": "Kanıt zamanlarına ait CPU kullanım ölçümlerini karşılaştır.",
    "LATENCY": "Kanıt satırlarındaki gecikme ölçümlerini karşılaştır.",
    "QUEUE_HIGH": "Kanıt zamanlarındaki kuyruk derinliğini karşılaştır.",
    "TIMEOUT": "Kanıt satırlarında hangi çağrıların zaman aşımına uğradığını incele.",
}
DEFAULT = "Kanıt satırlarını ve aynı zaman aralığındaki servis durumunu incele."

def analyse(lines):
    groups, errors, seen = {}, [], set()
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("JSON nesnesi gerekli")
            for field in ("id", "service", "code"):
                if not isinstance(event.get(field), str) or not NAME.fullmatch(event[field]):
                    raise ValueError("geçersiz alan: " + field)
            level = event.get("level")
            if not isinstance(level, str) or level not in LEVEL:
                raise ValueError("geçersiz level")
            ts = event.get("ts")
            if not isinstance(ts, str) or datetime.fromisoformat(ts.replace("Z", "+00:00")).tzinfo is None:
                raise ValueError("zaman dilimli ISO tarih gerekli")
            if not isinstance(event.get("message"), str) or not event["message"].strip():
                raise ValueError("message gerekli")
            if event["id"] in seen:
                raise ValueError("tekrar event id: " + event["id"])
            seen.add(event["id"])
            if LEVEL[level] == 0:
                continue
            key = event["service"], event["code"]
            groups.setdefault(key, []).append({k: event[k] for k in ("id", "ts", "level", "message")})
        except ValueError as err:
            errors.append({"line": lineno, "reason": str(err)})
    incidents = []
    for (service, code), evidence in groups.items():
        evidence.sort(key=lambda e: (datetime.fromisoformat(e["ts"].replace("Z", "+00:00")), e["id"]))
        severity = max((e["level"] for e in evidence), key=LEVEL.get)
        incident_id = hashlib.sha256(json.dumps([service, code, evidence], sort_keys=True).encode()).hexdigest()
        score = 10 * LEVEL[severity] + min(len(evidence) - 1, 9)
        incidents.append(dict(id=incident_id, service=service, code=code, severity=severity,
                              count=len(evidence), score=score, evidence=evidence,
                              suggested_check=CODES.get(code, DEFAULT)))
    incidents.sort(key=lambda i: (-i["score"], i["service"], i["code"]))
    return {"incidents": incidents, "issues": errors}

def record_decision(report, incident_id, selection, audit):
    if selection not in ("approve", "reject"):
        raise ValueError("approve veya reject gerekli")
    incident = next((i for i in report["incidents"] if i["id"] == incident_id), None)
    if incident is None:
        raise ValueError("bu raporda böyle bir olay yok")
    entry = {"at": datetime.now(timezone.utc).isoformat(), "incident_id": incident_id,
             "selection": selection, "executed": False,
             "evidence_ids": [e["id"] for e in incident["evidence"]]}
    with Path(audit).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry

def latest_decisions(report, audit):
    """Read only decisions belonging to current evidence; never infer execution."""
    incidents = {item["id"]: item for item in report["incidents"]}
    latest, invalid = {}, 0
    try:
        with Path(audit).open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    entry = json.loads(line)
                    if not isinstance(entry, dict):
                        raise ValueError("decision must be an object")
                    iid = entry.get("incident_id")
                    if (not isinstance(iid, str) or entry.get("selection") not in ("approve", "reject")
                            or entry.get("executed") is not False or not isinstance(entry.get("at"), str)):
                        raise ValueError("invalid decision")
                    if iid not in incidents:
                        continue  # decision for another evidence snapshot
                    if entry.get("evidence_ids") != [r["id"] for r in incidents[iid]["evidence"]]:
                        raise ValueError("evidence mismatch")
                    latest[iid] = entry
                except ValueError:
                    invalid += 1
    except FileNotFoundError:
        pass
    return latest, invalid

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--decision", nargs=2, metavar=("INCIDENT_ID", "APPROVE_OR_REJECT"))
    p.add_argument("--audit", type=Path)
    p.add_argument("--model", action="store_true", help="İsteğe bağlı çevrimdışı model ipucu")
    args = p.parse_args(argv)
    if bool(args.decision) != bool(args.audit):
        p.error("--decision ve --audit birlikte verilmeli")
    try:
        if args.audit and (args.audit.resolve() == args.input.resolve()
                            or (args.audit.exists() and args.audit.samefile(args.input))):
            p.error("girdi ve karar dosyası ayrı olmalı")
        with args.input.open(encoding="utf-8-sig") as f:
            report = analyse(f)
        if args.model:
            from triage_model import add_model_hints
            add_model_hints(report)
        output = record_decision(report, *args.decision, args.audit) if args.decision else report
    except (OSError, ValueError) as err:
        p.error(str(err))
    print(json.dumps(output, ensure_ascii=True, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
