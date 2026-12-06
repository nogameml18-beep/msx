FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py catalog_store.py catalog_jobs.py provider_registry.py secure_backup.py /app/
RUN python -m py_compile server.py catalog_store.py catalog_jobs.py provider_registry.py secure_backup.py
ENV WV_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]
