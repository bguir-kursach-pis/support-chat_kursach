FROM python:3.13-slim AS base
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY benchmark.py server.py summarizer.py chat.html ./
COPY templates templates
COPY data/ data/
COPY evaluation/dashboard.json evaluation/test.json evaluation/control20.json evaluation/
FROM base AS demo
COPY demo.py requirements-demo.txt ./
RUN pip install --no-cache-dir -r requirements-demo.txt
CMD ["python", "-m", "streamlit", "run", "demo.py", "--server.address=0.0.0.0", "--server.headless=true"]

FROM base AS web
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
