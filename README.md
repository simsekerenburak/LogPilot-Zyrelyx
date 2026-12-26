# LogPilot v3 — Evidence-first incident triage

**A local, inspectable, read-only agent with real learned text routing and bounded tool use.** Developed from the December 20 LogPilot v2 during the December 1–31 Zyrelyx build window.

## Quick start (no model service, pip packages, or key)

Python 3.9+ (tested 3.12). Extract the ZIP and enter its directory.

```sh
python dashboard.py
```

Open http://127.0.0.1:8765. Select **Orders · working path**. Inspect the first incident, source alert IDs, model route, metric IDs, read-only runbook and trace. Approve the review or reject; these choices append to `reviews.jsonl`, never execute a fix. Refresh to see the decisions persist. **Guardrails · failure paths** shows a route disagreement, insufficient vocabulary and missing metrics.

```sh
python agent.py --input demo_orders.jsonl --metrics demo_metrics.jsonl
python -m unittest -v
python capture_demo.py
```

The CLI accepts bounded JSONL input; format is illustrated by the fixtures. The original v2 CLI and tests remain available for regression evidence. The source data and training examples are handcrafted synthetic data, not workplace logs.

## How it works

```mermaid
flowchart LR
  A[JSONL alerts] --> P[Parse and deterministic group]
  P --> M[Local Naive Bayes router]
  M --> G{Known or conflicting?}
  G -->|Safe classification| T[Metric timeline + runbook]
  G -->|Abstain / conflict| Z[Manual review]
  T --> V[Evidence quality verifier]
  V --> Z
  Z --> H[Human review decision only]
  H --> L[Local append-only-by-design log]
```

- **Parser/signal:** strict event fields; duplicate IDs and malformed records quarantined; severity and repeated-alert score preserved from v2. INFO events do not create an incident.
- **Learned router:** 30 synthetic training phrases across CPU, latency, queue backlog, error rate and timeout classes. A multinomial Naive Bayes model calculates log scores using known vocabulary, guards mixed-topic and low-margin inputs, and abstains on unknown text. Known event codes provide a conflict check; they do not choose a route when the model abstains. Margin is a score difference, not calibrated confidence.
- **Bounded tools:** at most two allowlisted in-process functions per incident. Read-only timeline uses matching service and metric and an alert window ±5 minutes; ignores other services, out-of-window and invalid records. Runbook selects a bundled review checklist. No shell, network call, service endpoint or cloud credential is present.
- **Verification:** missing data or tool exceptions lead to evidence-missing/manual triage. A falling metric is not a claim of recovery or root cause.
- **State:** SHA-256 fingerprints bind each review to incident evidence, model route, selected tools/metric rows and policy version. Changed evidence cannot reuse an old review. The dashboard shows only locally recorded review decisions, with `executed: false`. Post/redirect/get avoids repeated writes on refresh. It does not assert that a review signature proves human identity. The local log is not tamper-proof.
- **Deployment guard:** local decision-writing server binds loopback. Non-loopback serving needs `--readonly`, which rejects decision writes. The bundled Dockerfile builds a read-only, non-root inspectable demo; Docker image build and public hosting have not been performed.

## Inspectable deployment

For a network demo of only synthetic bundled fixtures, without review writes:

```sh
python dashboard.py --host 0.0.0.0 --readonly
# Optional Docker recipe, if Docker is installed:
docker build -t logpilot-demo .
docker run --rm -p 127.0.0.1:8765:8765 logpilot-demo
```

A public production service would additionally require authenticated users, tenant isolation, durable rate/size limits, secure storage, monitoring and stronger audit integrity; these are not claimed. The network demo is static-fixture / read-only, not a multi-user production service. Full human review execution is shown locally.

## Verified outcomes (23 December 2026)

- 28/28 actual Python unittest tests passed: 14 retained v2 tests and 14 v3 tests. See `TEST_RESULTS.txt`.
- 12 separate handcrafted model cases: 10 recognized examples routed correctly and two ambiguous/out-of-vocabulary examples abstained. Zero incorrect labels among these narrow cases; **not a production benchmark or calibrated accuracy**. See `MODEL_TEST.json`.
- Real loopback HTTP capture: 2 incident groups, 4 local tool calls, five CPU metrics plus one queue metric, malformed alert quarantined, distinct approved/rejected decisions; 0 external actions. The guardrail scenario made exactly two local calls for one route lacking metrics; unknown and conflicting groups made none. See `demo_capture.json`.
- CPU input demonstrates 82 → 85 → 87 → 84 → 61%; the agent reports trend and original metric IDs, not diagnosis.
- HTTP rendering, export and forms are tested. Actual Chromium browser rendering was not verified here because the cloud computer's Chromium executable was unavailable; Windows verification and public deployment are pending.
- The walkthrough is a captioned visualization of the real HTTP capture, not a screen recording of a hosted UI.

## Source structure

`agent.py` orchestration/decision state; `agent_model.py` trained router + authored test phrases; `tools_readonly.py` scoped metric and runbook tools; `dashboard.py` responsive English dashboard + HTTP routes; `logpilot.py`, `triage_model.py`, `local_ui.py` v2 code; `test_*.py` regression; `capture_demo.py` reproducible HTTP proof; JSONL fixtures; `MODEL_TEST.json`, `TEST_RESULTS.txt`, `demo_capture.json`.

Python standard library runtime only. No third-party pretrained model, private data or paid service. The project uses ChatGPT coding assistance; no external code or data imported apart from Python runtime and standard tools for development/rendering. The core code and demo assets were developed during the Zyrelyx build window. PIL/FFmpeg were used for the technical walkthrough, not required for the app.

## Delivery checklist (not submitted)

- [x] functional local/inspectable implementation and reproducible test files
- [x] architecture and setup documentation
- [x] technical walkthrough of real HTTP workflow
- [ ] actual browser visual QA (cloud binary unavailable; test locally if possible)
- [ ] judge-accessible source and video publication, and judge-accessible live/inspectable environment link
- [ ] Devpost form reviewed and submitted with user approval

Official Zyrelyx requirements: https://zyrelyx-global-ai-hackathon.devpost.com/ ; rules: https://zyrelyx-global-ai-hackathon.devpost.com/rules ; schedule: https://zyrelyx-global-ai-hackathon.devpost.com/details/dates . Deadline Dec 31, 2026 20:45 IST = 18:15 Türkiye, checked Dec 23.

Optional real-browser QA: install the Python Playwright package (separate development dependency), provide a locally installed Chromium/Chrome executable via `CHROME_PATH` or a Playwright-installed browser, then run `python browser_qa.py`. This checks rendering presence, click-through approval and rejection, persistence, desktop/mobile width overflow and the guardrail view. The command has not been run in the cloud due to the missing Chromium binary.


## Jury inspection (26 December 2026)
Public read-only snapshot: https://logpilot-zyrelyx-v3.frostynova131072.chatgpt.site
This static demo renders the preserved Python HTTP capture, not a remotely running Python agent. The local test suite was rerun on Dec 26: 28/28 passed.
