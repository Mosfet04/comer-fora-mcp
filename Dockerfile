FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml .
COPY src/ src/
RUN pip install --no-cache-dir --no-deps .

COPY kb/ kb/

RUN useradd --uid 10001 --no-create-home app
# Embeddings já calculados: o servidor liga sem chamar o Gemini. Se faltar algum, ele gera e grava aqui.
COPY --chown=10001 .cache/embeddings/ .cache/embeddings/
USER 10001

EXPOSE 8000
CMD ["comer-fora-mcp"]
