FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/modelos

# Dependências primeiro: esta camada só é refeita quando o pyproject.toml muda.
COPY pyproject.toml ./
RUN python -c "import subprocess, sys, tomllib; deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--no-cache-dir', *deps])"

# O modelo de embedding (67 MB) entra na imagem, para o primeiro pedido não esperar o download.
ARG MODELO_EMBEDDING=BAAI/bge-small-en-v1.5
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('${MODELO_EMBEDDING}')"

COPY . .
RUN pip install --no-cache-dir --no-deps -e .

RUN useradd --create-home app && chown -R app /app /modelos
USER app

EXPOSE 8000 8501
# Os dois últimos argumentos fazem a API enxergar o IP real do visitante atrás do
# proxy da hospedagem (Railway, Render). Sem eles, todos contam como um usuário só.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
