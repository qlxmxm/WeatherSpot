FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY data ./data
COPY alembic.ini ./alembic.ini
COPY alembic ./alembic

EXPOSE 8000
# 워커는 1개: 백그라운드 수집 스레드가 워커마다 뜨지 않게 한다(중복 실행은 DB 유니크로도 막힘).
# FORWARDED_ALLOW_IPS: 운영에서 Nginx 뒤에 둘 때 "*" (백엔드 포트를 외부에 열지 않는 전제)
CMD ["sh", "-c", "alembic upgrade head && python -m app.place_import && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\""]
