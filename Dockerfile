FROM python:3.13-slim
WORKDIR /app
COPY server.py /app/server.py
ENV WV_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]
