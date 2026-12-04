FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY protocol.py database.py ingest.py api.py smoke_test.py ./
ENV PYTHONUNBUFFERED=1
