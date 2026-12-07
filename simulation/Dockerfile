FROM python:3.11-slim

WORKDIR /app

# Includes Eclipse SUMO & GDAL for high-fidelity traffic + geospatial simulation worker
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gdal-bin \
    libgdal-dev \
    libgeos-dev \
    libproj-dev \
    libpq-dev \
    libgomp1 \
    sumo \
    sumo-tools \
    && rm -rf /var/lib/apt/lists/*

ENV SUMO_HOME=/usr/share/sumo
ENV PYTHONPATH=/app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/requirements.txt

COPY config /app/config
COPY backend /app/backend
COPY simulation /app/simulation
COPY data /app/data

CMD ["python", "-m", "backend.services.worker"]
