ARG BASE_IMAGE_REGISTRY=docker.io/library
FROM ${BASE_IMAGE_REGISTRY}/python:3.12-slim
ARG PIP_INDEX_URL=https://pypi.org/simple
ARG DEBIAN_MIRROR=https://deb.debian.org
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SEC_HOST=0.0.0.0 SEC_PORT=8000 SEC_DATA_DIR=/app/var
COPY requirements.lock ./
RUN sed -i "s|http://deb.debian.org|${DEBIAN_MIRROR}|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" -r requirements.lock \
    && mkdir -p /app/var && chown 10001:10001 /app/var
COPY app ./app
COPY knowledge ./knowledge
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "app.main"]
