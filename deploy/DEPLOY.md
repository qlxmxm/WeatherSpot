# WeatherSpot 배포 가이드 (9단계용)

8단계에서 만든 운영 구성을 서버에 올리는 순서. 계정·결제·키 발급은 직접 해야 하는 부분이다.

## 0. 비용 안전장치 먼저 (AWS 콘솔)
1. **Billing → Budgets**: 월 예산(예: $5) + 80%/100% 메일 알림.
2. 루트 계정 MFA 켜기, 작업용 IAM 사용자 만들기.
3. 무료 혜택은 계정 생성 시점·플랜에 따라 다르다. 인스턴스 유형을 고르기 전에 콘솔의 Free Tier 화면에서 확인.

## 1. 서버 준비 (EC2, Ubuntu 24.04 LTS)
- 메모리 1GB 인스턴스면 빌드 중 부족할 수 있음 → 스왑 2GB 추가 권장.
- 보안 그룹 인바운드: **22(내 IP만), 80, 443**. 5432·8000 은 열지 않는다(compose.prod.yaml 도 열지 않음).
- 탄력적 IP 연결 → 도메인 A 레코드를 그 IP 로.

```bash
# 서버에서
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER && newgrp docker
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo timedatectl set-timezone Asia/Seoul   # 로그·백업 시각 보기 편하게(앱은 시간대와 무관하게 KST 로 계산)
```

## 2. 코드와 비밀값
```bash
git clone <저장소 주소> WeatherSpot && cd WeatherSpot
cp .env.prod.example .env && nano .env      # DOMAIN, LETSENCRYPT_EMAIL, POSTGRES_PASSWORD, JWT_SECRET, ADMIN_EMAILS, WATSONX_*
openssl rand -hex 24   # POSTGRES_PASSWORD 용
openssl rand -hex 32   # JWT_SECRET 용
```

## 3. 첫 실행 + HTTPS
```bash
chmod +x deploy/*.sh
STAGING=1 ./deploy/init-letsencrypt.sh   # 연습(테스트 인증서) — 성공 확인
./deploy/init-letsencrypt.sh             # 실제 인증서
```
- 스크립트 순서: 임시 인증서 → nginx 시작 → Let's Encrypt 발급 → nginx 재로딩.
- 이후 갱신: `certbot` 컨테이너가 12시간마다 확인, `web` 이 6시간마다 설정을 다시 읽는다.

## 4. 확인
```bash
docker compose -f compose.prod.yaml ps                 # 모두 healthy
curl -s https://$DOMAIN/api/ready                      # {"status":"ok",...}
curl -sI http://$DOMAIN | head -3                      # 301 → https
docker compose -f compose.prod.yaml logs backend --tail 50
docker compose -f compose.prod.yaml exec backend python -m app.collector   # 수동 수집 1회
```
- 브라우저: `https://도메인` → 로그인(ADMIN_EMAILS 계정) → 상단 "운영 현황".
- 운영에서는 `/docs` 가 꺼져 있다(ENABLE_DOCS=false).

## 5. 백업
```bash
./deploy/backup-db.sh          # backups/weatherspot-날짜.dump, 최근 14개 유지
crontab -e                     # 매일 04:30 자동 백업
30 4 * * * cd /home/ubuntu/WeatherSpot && ./deploy/backup-db.sh >> backups/backup.log 2>&1
```
- 서버가 사라지면 백업도 같이 사라지므로, 중요해지면 S3 등 다른 곳으로 복사.

## 6. 업데이트 배포
```bash
git pull
docker compose -f compose.prod.yaml up -d --build      # 마이그레이션·장소 임포트는 백엔드 시작 때 자동
docker image prune -f
```
- GitHub Actions 자동 배포는 수동 배포가 안정된 뒤 추가(SSH 키를 저장소 Secrets 에 등록하는 방식).

## 문제 해결
| 증상 | 확인 |
|---|---|
| 인증서 발급 실패 | 도메인 A 레코드가 서버 IP 인지, 보안 그룹 80 이 열렸는지. 연습은 `STAGING=1` 로(실제 발급은 횟수 제한 있음) |
| web 이 안 뜸 | `logs web` — 인증서 파일이 없으면 nginx 가 시작하지 못함 → init 스크립트 다시 실행 |
| backend unhealthy | `logs backend` — `.env` 의 JWT_SECRET(32자 이상), POSTGRES_PASSWORD |
| 429 응답 | Nginx 요청 제한(로그인 분당 10회, API 초당 10회). `deploy/nginx/default.conf.template` 에서 조정 |
| 메모리 부족으로 빌드 중단 | 스왑 확인(`free -h`) |
