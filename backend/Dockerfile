FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt requirements-embeddings.txt ./
ARG INSTALL_EMBEDDINGS=false
RUN pip install --no-cache-dir -r requirements.txt &&     if [ "$INSTALL_EMBEDDINGS" = "true" ]; then pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0 && pip install -r requirements-embeddings.txt; fi
RUN useradd --create-home --uid 10501 nexus && chown nexus:nexus /app
COPY --chown=nexus:nexus . .
USER nexus
EXPOSE 8010
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8010} --workers 1"]
