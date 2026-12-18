# Local picture captions for the NAS (container netie-florence). CPU only.
# Build from the repo root: docker build -t netie/florence -f packaging/florence.Dockerfile .
FROM python:3.12-slim
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.5.1 \
 && pip install --no-cache-dir transformers==4.46.3 timm==1.0.11 einops==0.8.0 pillow==11.0.0
WORKDIR /app
COPY packaging/florence_server.py /app/florence_server.py
ENV PYTHONUNBUFFERED=1 HF_HOME=/models HOME=/tmp
USER 1000:1000
EXPOSE 8000
ENTRYPOINT ["python", "/app/florence_server.py"]
