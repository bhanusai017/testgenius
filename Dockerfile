FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TESTGENIUS_HOST=0.0.0.0 \
    TESTGENIUS_DATABASE=/data/testgenius.db

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /data

EXPOSE 5000
CMD ["python", "app.py"]
