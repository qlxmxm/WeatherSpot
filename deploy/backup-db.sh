#!/usr/bin/env bash
# PostgreSQL 백업 (pg_dump custom 형식). 최근 KEEP 개만 남긴다.
#
#   ./deploy/backup-db.sh                    # 운영(compose.prod.yaml)
#   COMPOSE_FILE_NAME=compose.yaml ./deploy/backup-db.sh   # 개발 PC
#   KEEP=30 ./deploy/backup-db.sh
#
# 복원(주의: 같은 이름의 데이터는 덮어씀):
#   docker compose -f compose.prod.yaml exec -T db pg_restore -U weather_spot -d weather_spot --clean --if-exists < backups/파일.dump
# 매일 자동 백업(서버 crontab -e):
#   30 4 * * * cd /home/ubuntu/WeatherSpot && ./deploy/backup-db.sh >> backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."

FILE_NAME="${COMPOSE_FILE_NAME:-compose.prod.yaml}"
KEEP="${KEEP:-14}"
mkdir -p backups
target="backups/weatherspot-$(date +%Y%m%d-%H%M%S).dump"

docker compose -f "$FILE_NAME" ${COMPOSE_PROJECT:+-p "$COMPOSE_PROJECT"} exec -T db \
  pg_dump -U weather_spot -d weather_spot --format=custom > "$target"

if [ ! -s "$target" ]; then
  echo "백업 실패: 빈 파일" >&2
  rm -f "$target"
  exit 1
fi
echo "백업 완료: $target ($(du -h "$target" | cut -f1))"

# 오래된 백업 정리
ls -1t backups/weatherspot-*.dump 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
