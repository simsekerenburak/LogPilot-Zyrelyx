FROM python:3.12-slim
WORKDIR /app
COPY agent.py agent_model.py tools_readonly.py logpilot.py dashboard.py demo_orders.jsonl demo_guardrails.jsonl demo_metrics.jsonl ./
USER 65534:65534
EXPOSE 8765
CMD ["python","-B","dashboard.py","--host","0.0.0.0","--port","8765","--readonly"]
