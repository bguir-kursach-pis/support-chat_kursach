FROM python:3.13-slim AS base
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
FROM base AS demo
COPY requirements-demo.txt ./
RUN pip install --no-cache-dir -r requirements-demo.txt
COPY demo.py summarizer.py ./
COPY data/ data/
CMD ["python", "-m", "streamlit", "run", "demo.py", "--server.address=0.0.0.0", "--server.headless=true"]

FROM base AS web
COPY benchmark.py server.py summarizer.py chat.html ./
COPY templates templates
COPY data/ data/
COPY evaluation/dashboard.json evaluation/control20_v5.json evaluation/final_v5.json evaluation/issues_v5.json evaluation/validation_v5.json evaluation/performance_v5.json evaluation/
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
