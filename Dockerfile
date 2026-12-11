FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORTAL_DATA_DIR=/app/data \
    TH_MAP_DIR=/app/th-map \
    TH_MAP_DATA_DIR=/app/data/th_map

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ ./server/
COPY assets/ ./assets/
COPY welcome/ ./welcome/
COPY index.html admin.html monitor.html config.json VERSION ./

RUN mkdir -p /app/data /app/data/th_map /app/th-map

EXPOSE 80

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "80"]
