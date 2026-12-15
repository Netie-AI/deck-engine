# Huawei-KB extraction worker for the NAS: kb_extract over the hub store, in time-boxed rounds.
# Build from the repo root: docker build -t netie/kb-extract -f packaging/kb-extract.Dockerfile .
# No model, no network needed at run time. Company files stay in the mounted volumes.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      libreoffice-impress libreoffice-writer libreoffice-calc poppler-utils \
      fonts-noto-cjk fonts-wqy-microhei fonts-liberation fontconfig \
    && rm -rf /var/lib/apt/lists/* && fc-cache -f
RUN pip install --no-cache-dir python-pptx lxml pypdfium2 pymupdf pillow numpy openpyxl python-docx
WORKDIR /app
COPY deck_engine /app/deck_engine
COPY intake /app/intake
COPY packaging/kb_extract_loop.py /app/kb_extract_loop.py
ENV PYTHONUNBUFFERED=1 HOME=/tmp
USER 1000:1000
ENTRYPOINT ["python", "/app/kb_extract_loop.py", "--store", "/src", "--out", "/out", "--work", "/work"]
