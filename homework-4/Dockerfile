FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.115.12 uvicorn==0.34.2 pika==1.3.2
COPY common.py orders.py payments.py ./
ENV PYTHONUNBUFFERED=1
