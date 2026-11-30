FROM condaforge/miniforge3:24.11.3-2

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /app

# Single env (/app/env): MCP server + boda2 (CODA) model stack.
# Job scripts run via bare "python" (PATH) and sync tools via sys.executable.
RUN mamba create -y -p /app/env python=3.10 pip && mamba clean -afy
RUN /app/env/bin/pip install --no-cache-dir \
      torch==2.0.1 --index-url https://download.pytorch.org/whl/cu118
# boda needs Lightning 1.9 (validation_epoch_end), but the `lightning==1.9.5` meta-package
# hard-imports lightning.app (fastapi 0.88 / pydantic v1), which conflicts with fastmcp's
# pydantic v2. Install standalone pytorch-lightning 1.9.5 and expose it as `lightning.pytorch`.
RUN /app/env/bin/pip install --no-cache-dir \
      pytorch-lightning==1.9.5 torchmetrics==0.11.4 "setuptools<70" "numpy<2" pandas scipy matplotlib seaborn tqdm \
      cloudml-hypertune dmslogo==0.6.2 palettable==3.3.0 imageio==2.9.0 torchsummary \
    && SP=$(/app/env/bin/python -c "import site; print(site.getsitepackages()[0])") \
    && mkdir -p $SP/lightning \
    && printf '%s\n' \
       '"""Shim: expose standalone pytorch_lightning 1.9.5 as lightning.pytorch (no lightning.app)."""' \
       'import sys' \
       'import pytorch_lightning as pytorch' \
       'from pytorch_lightning import *  # noqa: F401,F403' \
       'sys.modules[__name__ + ".pytorch"] = pytorch' \
       > $SP/lightning/__init__.py \
    && /app/env/bin/python -c "import lightning.pytorch as pl; from lightning.pytorch import LightningModule; print(pl.__version__)"
RUN /app/env/bin/pip install --no-cache-dir \
      fastmcp==2.14.1 "mcp<2" loguru click

# boda2 source (scripts add MCP_ROOT/repo/boda2 to sys.path), pinned commit;
# only the `boda` package is kept (the repo's analysis/ data is ~850 MB).
ARG BODA_COMMIT=d74deca7a754f98f5dfefc1fd3f4506fed764947
RUN for i in 1 2 3; do git clone https://github.com/sjgosai/boda2 /tmp/boda2 && break || (rm -rf /tmp/boda2; sleep 5); done \
    && git -C /tmp/boda2 checkout ${BODA_COMMIT} \
    && mkdir -p /app/repo/boda2 \
    && mv /tmp/boda2/boda /tmp/boda2/setup.py /tmp/boda2/LICENSE* /app/repo/boda2/ \
    && rm -rf /tmp/boda2

# Bake the Malinois MPRA model artifact (public GCS bucket from the boda2 README)
ARG MALINOIS=malinois_artifacts__20211113_021200__287348.tar.gz
RUN mkdir -p /app/models \
    && wget -q --tries=3 -O /app/models/${MALINOIS} \
       https://storage.googleapis.com/tewhey-public-data/CODA_resources/${MALINOIS} \
    && echo "06e926e42304b8207138f1fb871ec19e0654dcdb6b26a62ed23fe1e9ac8cc592  /app/models/${MALINOIS}" | sha256sum -c -

COPY --chmod=a+rX src/ ./src/
COPY --chmod=a+rX scripts/ ./scripts/
COPY --chmod=a+rX configs/ ./configs/
COPY --chmod=a+rX examples/ ./examples/

# boda's load_model() unpacks artifacts into ./artifacts (cwd=/app), so /app itself must be writable
RUN mkdir -p /app/jobs /app/results /app/tmp \
    && chmod a+rwx /app /app/jobs /app/results /app/tmp

ENV HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    NUMBA_CACHE_DIR=/tmp/numba_cache \
    TORCHINDUCTOR_CACHE_DIR=/tmp/torch_cache \
    TMPDIR=/tmp \
    CODA_SCRIPT_PYTHON=/app/env/bin/python \
    CODA_JOBS_DIR=/app/jobs \
    CODA_ALLOWED_ROOT=/ \
    CODA_MODEL_TMP_ROOT=/tmp/coda_mcp \
    PATH=/app/env/bin:$PATH
ENTRYPOINT []
CMD ["/app/env/bin/python", "src/server.py"]
