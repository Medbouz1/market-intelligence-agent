# Image of the autonomous edition. No key, no data inside: both come from the host at run time.
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-dejavu-extra && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/mia
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[ai,market]" && useradd --uid 10001 --create-home mia && mkdir /data && chown mia /data
USER mia
ENV TZ=Europe/Paris PYTHONUTF8=1
VOLUME /data
WORKDIR /data
ENTRYPOINT ["market-intelligence-run", "--root", "/data"]
