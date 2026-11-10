FROM python:3.12-slim AS runtime

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash iproute2 iputils-ping tcpdump
COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
COPY src /app/src
COPY specs /app/specs
COPY datasets /app/datasets
COPY network /app/network
RUN sed -i 's/\r$//' /app/network/entrypoint.sh && chmod +x /app/network/entrypoint.sh

ENV PYTHONUNBUFFERED=1
ENV SWAT_STATE_DB=/app/data/swat_state.sqlite3
ENTRYPOINT ["/app/network/entrypoint.sh"]

FROM runtime AS validation
COPY requirements-dev.txt /app/requirements-dev.txt
RUN python -m pip install --no-cache-dir -r /app/requirements-dev.txt
COPY pytest.ini /app/pytest.ini
COPY tests/test_phase6_validation.py /app/tests/test_phase6_validation.py
