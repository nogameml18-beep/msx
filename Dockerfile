FROM python:3.13-slim
WORKDIR /app
COPY server.py catalog_store.py catalog_jobs.py provider_registry.py xtream_direct.py /app/
RUN python -m py_compile server.py catalog_store.py catalog_jobs.py provider_registry.py xtream_direct.py
ENV WV_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]
