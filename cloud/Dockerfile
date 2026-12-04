FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY protocol.py database.py ingest.py api.py smoke_test.py serial_gateway.py serial_smoke_test.py sim_layout.py sim_control.py ./
COPY dashboard ./dashboard
ENV PYTHONUNBUFFERED=1
