FROM python:3.12-slim

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin runner

WORKDIR /workspace

COPY worker.py /workspace/worker.py

USER 10001:10001

ENTRYPOINT ["python", "-I", "/workspace/worker.py"]
