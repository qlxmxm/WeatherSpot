# WeatherSpot 배포 가이드 (9단계용)

8단계에서 만든 운영 구성을 서버에 올리는 순서. 계정·결제·키 발급은 직접 해야 하는 부분이다.

## 0. 비용 안전장치 먼저 (AWS 콘솔)
이 프로젝트는 **AWS 무료 플랜(시드니 `ap-southeast-2`)** 으로 배포했다. 무료 플랜은 크레딧($100)이 떨어지거나 6개월(약 182일)이 지나면 서비스 접근이 종료되고, 크레딧을 넘겨 청구되지 않는다. 다른 리전(서울 등)을 쓰려면 유료 플랜 업그레이드가 필요해서 쓰지 않았다.
1. 계정(AWS Builder ID, 구글 로그인)에 **MFA(인증 앱)** 를 등록하고 복구 이메일을 추가한다.
2. **청구** 화면에서 남은 크레딧·남은 일수를 가끔 확인한다. (업그레이드 버튼은 누르지 않는다. 유료 플랜으로 올릴 때는 Budgets 로 월 예산 알림을 먼저 건다.)
3. IAM 사용자는 만들지 않는다(이 계정은 사람 사용자에게 IAM 사용자를 쓰지 않는 방식).

## 1. 서버 준비 (EC2, Ubuntu 24.04 LTS)
- 인스턴스: `t3.small`(메모리 2GB, 프리 티어 사용 가능 표시), Ubuntu Server 24.04 LTS, 스토리지 gp3 25GiB, 키 페어 `weatherspot-key`(ED25519, .pem). **.pem 은 프로젝트 폴더 밖(`C:\Users\User\.ssh`)에 보관하고 저장소에 넣지 않는다.**
- 메모리 1GB 인스턴스면 빌드 중 부족할 수 있음 → 스왑 2GB 추가(아래 명령).
- 보안 그룹 인바운드: **22(내 IP만), 80, 443**. 5432·8000 은 열지 않는다(compose.prod.yaml 도 열지 않음). 인터넷 환경(집·학원·핫스팟)이 바뀌면 SSH 가 막히므로 보안 그룹 22번 규칙의 IP 를 새 IP 로 고친다.
- **탄력적 IP** 를 인스턴스에 연결한다(서버를 껐다 켜도 주소 유지).
- 도메인: 무료 **DuckDNS** 서브도메인(예: `weatherspot-2612.duckdns.org`)을 만들고 current ip 에 탄력적 IP 를 넣는다. DuckDNS 의 token 은 비밀번호처럼 다룬다.

### 서버 접속 (내 PC 의 PowerShell)
```powershell
ssh -i $HOME\.ssh\weatherspot-key.pem ubuntu@weatherspot-2612.duckdns.org
```
- 처음 접속 때 `yes` 를 입력한다. "UNPROTECTED PRIVATE KEY FILE" 오류가 나면 .pem 파일의 권한을 본인만 읽도록 줄여야 한다(아래 문제 해결).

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
git clone https://github.com/qlxmxm/WeatherSpot.git && cd WeatherSpot   # 공개 저장소라 로그인 없이 받는다
cp .env.prod.example .env && nano .env      # DOMAIN=weatherspot-2612.duckdns.org, LETSENCRYPT_EMAIL, POSTGRES_PASSWORD, JWT_SECRET, ADMIN_EMAILS, WATSONX_*(선택), NL_*(선택)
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
| SSH 가 응답 없음(timeout) | 보안 그룹 22번 규칙의 IP 가 지금 내 공인 IP 와 같은지(인터넷이 바뀌면 달라진다) |
| `.pem` 권한 오류(Windows) | PowerShell: `icacls $HOME\.ssh\weatherspot-key.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"` |
| 인증서 발급 실패(DuckDNS) | `nslookup 도메인` 이 탄력적 IP 로 나오는지, 80 포트가 열렸는지 |

## 7. 평가가 끝나면 정리(요금·보안)
1. 필요하면 `./deploy/backup-db.sh` 로 DB 백업을 내 PC 로 복사한다.
2. EC2 인스턴스를 **종료(삭제)** 하고, 연결되어 있던 **탄력적 IP 를 해제(릴리스)** 한다. 서버만 중지하면 디스크·IP 요금이 계속 나간다.
3. DuckDNS 도메인을 삭제하거나, 다른 서버를 가리키게 바꾼다.
4. 키 페어(.pem)와 보안 그룹(`launch-wizard-*`)도 더 쓰지 않으면 삭제한다.
