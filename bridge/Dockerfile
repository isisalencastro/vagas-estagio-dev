FROM python:3.12-slim

WORKDIR /app

# lxml traz wheel pronta para slim; sem build-essential a imagem fica pequena.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Roda sem privilegio: o servico so faz GET na internet publica.
RUN useradd --create-home --uid 10001 bridge
USER bridge

EXPOSE 8765

HEALTHCHECK --interval=60s --timeout=10s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=5).status==200 else 1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8765"]
