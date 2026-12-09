# Pass a verified digest-pinned official Python 3.11 image, see docs/operations.md.
ARG PYTHON_IMAGE=python:3.11.15-slim-bookworm@sha256:77923445c077d8eb971b14b2b114a1d9cd4a87edb4c75654820ca4832ee8cb15
FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.lock uv.lock ./
RUN python -m pip install --require-hashes -r requirements.lock
COPY requirements-judge.lock ./
ARG WASI_SHA256=""
ENV JUDGE_BACKEND=wasi JUDGE_WASI_SHA256=${WASI_SHA256}
COPY praximesh ./praximesh
COPY core ./core
COPY learning ./learning
COPY community ./community
COPY practice_api ./practice_api
COPY showcase ./showcase
COPY localization ./localization
COPY projects ./projects
COPY organizations ./organizations
COPY coaching ./coaching
COPY challenges ./challenges
COPY locale ./locale
COPY judge ./judge
COPY vendor/quickjs ./vendor/quickjs
COPY content ./content
COPY templates ./templates
COPY static ./static
COPY scripts/container_worker_entry.py scripts/container_practice_entry.py scripts/gpu_environment_probe.py scripts/gpu_kernel_probe.py scripts/gpu_service_entry.py ./scripts/
COPY scripts/deploy_database.py ./scripts/
COPY manage.py gunicorn.conf.py ./
COPY LICENSES.md ./
# Only allowlisted application files have been copied into /app. A private
# checkout can give them owner-only modes, while the runtime uses UID 65532.
RUN chmod -R u=rwX,go=rX /app && python -c "from judge.gpu_policy import execution_digest; print('GPU policy:', execution_digest())"
RUN python manage.py collectstatic --noinput && mkdir /data /ai && chown 65532:65532 /data /ai && chmod 700 /data /ai
USER 65532:65532
EXPOSE 8000
CMD ["gunicorn", "praximesh.wsgi:application"]

# Worker uses the same code/locks as Web. It needs no Docker client or socket:
# learner Python still runs only inside WASI, under the reviewed driver limits.
FROM runtime AS worker
USER 0:0
RUN python -m pip install --require-hashes -r requirements-judge.lock
COPY runtime/wasi /opt/praximesh/wasi
ENV JUDGE_BACKEND=wasi JUDGE_WASI_BUNDLE=/opt/praximesh/wasi JUDGE_RECEIPT=/tmp/sandbox-receipt.json
USER 65532:65532
CMD ["python", "manage.py", "wasi_service"]

# Development foundation for containerized trusted GPU control. No GPU devices,
# learner execution, admission or readiness receipt is provided by this image.
FROM ${PYTHON_IMAGE} AS container-supervisor
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
LABEL io.praximesh.supervision.protocol="praximesh-container-supervision-v1"
COPY judge/container_contract.py judge/container_entry.py /opt/praximesh/
COPY scripts/container_supervision_fixture.py /opt/praximesh/
RUN chmod 0755 /opt/praximesh \
    && chmod 0644 /opt/praximesh/container_contract.py /opt/praximesh/container_entry.py /opt/praximesh/container_supervision_fixture.py \
    && mkdir -p /run/praximesh && chown 65532:65532 /run/praximesh && chmod 700 /run/praximesh
USER 65532:65532
WORKDIR /run/praximesh
ENTRYPOINT ["/usr/local/bin/python", "-I", "/opt/praximesh/container_entry.py"]

# Compose builds interpreters from the same pinned, verified sources as native deployment.
# Keep this stage independent of application edits so its expensive build is cached.
FROM ${PYTHON_IMAGE} AS wasi-build
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 RAYON_NUM_THREADS=1 TOKIO_WORKER_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential pkg-config patch git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-judge.lock ./
RUN python -m pip install --require-hashes -r requirements-judge.lock
COPY scripts/build_wasi.py scripts/build_functions_wasi.py scripts/build_compose_wasi.py scripts/fetch_verified.py ./scripts/
COPY judge/__init__.py judge/wasi_policy.py judge/javascript_bridge.c ./judge/
COPY vendor ./vendor
RUN python scripts/build_compose_wasi.py

FROM wasi-build AS numpy-build
COPY scripts/build_numpy_wasi.py ./scripts/
COPY judge/wasi.py judge/sandbox.py judge/numpy_wasi.py ./judge/
RUN python scripts/build_numpy_wasi.py --base /build/wasi --base-sha256 "$(cat /build/wasi.sha256)" --output /build/wasi-numpy \
    && sha256sum /build/wasi-numpy/manifest.json | cut -d ' ' -f 1 > /build/wasi-numpy.sha256

FROM runtime AS compose-web
COPY --from=numpy-build /build/wasi-numpy.sha256 /opt/praximesh/wasi.sha256
CMD ["python", "-m", "core.selfhost", "web"]

FROM compose-web AS compose-worker
USER 0:0
RUN python -m pip install --require-hashes -r requirements-judge.lock
COPY --from=numpy-build /build/wasi-numpy /opt/praximesh/wasi
USER 65532:65532
CMD ["python", "-m", "core.selfhost", "worker"]

# Keep the default/release target without WASI artifacts/runtime.
FROM runtime AS web
