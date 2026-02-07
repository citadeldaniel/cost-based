FROM python:3.12-alpine AS builder

RUN apk add --no-cache gcc musl-dev libffi-dev

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-alpine

RUN apk add --no-cache tini curl

COPY --from=builder /install /usr/local

WORKDIR /app
COPY app.py database.py electrs_client.py mempool_client.py xpub_derivation.py ./
COPY static/ /app/static/
COPY templates/ /app/templates/

ADD ./docker_entrypoint.sh /usr/local/bin/docker_entrypoint.sh
ADD ./stats_writer.sh /usr/local/bin/stats_writer.sh
RUN chmod a+x /usr/local/bin/docker_entrypoint.sh /usr/local/bin/stats_writer.sh
