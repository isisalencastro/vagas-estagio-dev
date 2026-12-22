FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY radar radar
RUN pip install --no-cache-dir .

# Run without privileges.
RUN useradd --create-home --uid 10001 radar && install -d -o radar /data
ENV JOB_RADAR_DB=/data/jobs.db
VOLUME /data
USER radar

EXPOSE 8765
HEALTHCHECK --interval=60s --timeout=10s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=5).status==200 else 1)"
CMD ["uvicorn", "radar.main:app", "--host", "0.0.0.0", "--port", "8765"]
