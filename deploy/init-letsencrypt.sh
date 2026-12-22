#!/usr/bin/env bash
# 첫 HTTPS 인증서 발급 (서버에서 한 번 실행). 이후 갱신은 certbot 컨테이너가 자동으로 한다.
#
#   ./deploy/init-letsencrypt.sh              # Let's Encrypt 실제 인증서
#   STAGING=1 ./deploy/init-letsencrypt.sh    # 테스트 인증서(발급 횟수 제한 걱정 없이 연습)
#   ./deploy/init-letsencrypt.sh --self-signed  # 로컬 검증용 자체 서명 인증서만 만들고 끝
#
# 필요: .env 에 DOMAIN, LETSENCRYPT_EMAIL, POSTGRES_PASSWORD. 도메인의 A 레코드가 이 서버를 가리키고 80 포트가 열려 있어야 한다.
set -euo pipefail
cd "$(dirname "$0")/.."

COMPOSE=(docker compose -f compose.prod.yaml ${COMPOSE_PROJECT:+-p "$COMPOSE_PROJECT"})
env_value() { { grep -E "^$1=" .env || true; } | tail -n1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"//' -e 's/"$//'; }

[ -f .env ] || { echo ".env 가 없습니다 (.env.prod.example 참고)"; exit 1; }
DOMAIN="${DOMAIN:-$(env_value DOMAIN)}"
EMAIL="${LETSENCRYPT_EMAIL:-$(env_value LETSENCRYPT_EMAIL)}"
[ -n "$DOMAIN" ] || { echo ".env 에 DOMAIN 이 없습니다"; exit 1; }
LIVE="/etc/letsencrypt/live/$DOMAIN"

echo "### 1/4 임시 자체 서명 인증서 생성 ($DOMAIN) — nginx 가 먼저 뜰 수 있게"
"${COMPOSE[@]}" run --rm --entrypoint /bin/sh certbot -c "
  mkdir -p '$LIVE' &&
  openssl req -x509 -nodes -newkey rsa:2048 -days 1 \
    -keyout '$LIVE/privkey.pem' -out '$LIVE/fullchain.pem' -subj '/CN=$DOMAIN' 2>/dev/null"

echo "### 2/4 nginx(web) 시작 (db, backend 포함)"
"${COMPOSE[@]}" up -d --build web

if [ "${1:-}" = "--self-signed" ]; then
  echo "자체 서명 인증서로 실행 중입니다. https://$DOMAIN (브라우저 경고는 정상)"
  exit 0
fi
[ -n "$EMAIL" ] || { echo ".env 에 LETSENCRYPT_EMAIL 이 없습니다"; exit 1; }

echo "### 3/4 임시 인증서 삭제 후 Let's Encrypt 발급 요청"
"${COMPOSE[@]}" run --rm --entrypoint /bin/sh certbot -c "
  rm -rf '/etc/letsencrypt/live/$DOMAIN' '/etc/letsencrypt/archive/$DOMAIN' '/etc/letsencrypt/renewal/$DOMAIN.conf'"
STAGING_ARG=""
[ "${STAGING:-0}" != "0" ] && STAGING_ARG="--staging"
# certbot 서비스의 기본 entrypoint 는 갱신 반복 루프라서, 발급 명령을 직접 실행하려면 entrypoint 를 certbot 으로 바꿔야 한다.
"${COMPOSE[@]}" run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot \
  $STAGING_ARG -d "$DOMAIN" --email "$EMAIL" --agree-tos --no-eff-email --rsa-key-size 4096 --non-interactive

echo "### 4/4 nginx 설정 다시 읽기"
"${COMPOSE[@]}" exec web nginx -s reload
"${COMPOSE[@]}" up -d certbot
echo "완료: https://$DOMAIN"
