import os
import tempfile

# Point the app at an isolated, file-based SQLite DB before any app import.
_db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_db_file.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_db_file.name}"
os.environ["DISABLE_SCHEDULER"] = "1"

TEST_DB_PATH = _db_file.name
