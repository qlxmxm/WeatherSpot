"""테스트 공통 설정: 임시 SQLite, 가짜 JWT 시크릿, RAG 대체 (Chroma/IBM 없이 테스트)."""
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-123456")
os.environ["COLLECTOR_ENABLED"] = "false"  # 테스트 중 백그라운드 수집 스레드를 띄우지 않는다
os.environ["WATSONX_ENABLED"] = "false"  # 실제 watsonx 호출 금지
os.environ["ADMIN_EMAILS"] = "admin@weatherspot-tests.com"
_db = Path(__file__).parent / "tests" / "_test.db"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.as_posix()}")

fake_rag = types.ModuleType("app.rag")
fake_rag.create_visit_guide = lambda *a, **k: {"guide": "test", "source": "local-rag", "citations": []}
sys.modules["app.rag"] = fake_rag
