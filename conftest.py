import os
import pathlib
import sys
import tempfile

_db = pathlib.Path(tempfile.mkdtemp(prefix="ddtest_")) / "test.db"
os.environ["DATABASE_URL"] = "sqlite:///" + str(_db)
os.environ["JWT_SECRET"] = "test-secret-please-change-0123456789abcd"
os.environ["ADMIN_TOKEN"] = "test-admin-token"
os.environ["RL_READ_PER_MINUTE"] = "100000"
os.environ["RL_WRITE_PER_MINUTE"] = "100000"
os.environ["RL_SUBMIT_PER_MINUTE"] = "100000"
os.environ["MIN_DURATION"] = "1"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
