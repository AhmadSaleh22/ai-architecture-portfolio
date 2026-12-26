"""Settings. Everything can be overridden with environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # poc/
DATA = ROOT / "data"
STATE = Path(os.environ.get("HESAL_STATE", ROOT / ".hesal"))   # SQLite DB and audit log (git-ignored)

# Models are pinned by name here and by digest at ingest time (stored with the index).
LLM = os.environ.get("HESAL_LLM", "mock")              # mock | ollama:<model> | openai:<model>
EMBED = os.environ.get("HESAL_EMBED", "hash")          # hash | ollama:<model>
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "")   # e.g. a vLLM server or Groq
OPENAI_API_KEY_ENV = "OPENAI_API_KEY"

# Context budget in tokens, sized for a 4,096-token model such as ALLaM-7B (Section C).
CONTEXT_TOKENS = 4096
BUDGET = {"system": 350, "tools": 300, "history": 700, "sources": 1700, "question": 200, "answer": 700}
KEEP_RECENT_TURNS = 2          # exchanges kept word for word; older ones are summarised
TOP_K = 5                       # passages retrieved
MAX_SOURCES = 3                 # passages given to the LLM
STATEMENT_RETENTION_DAYS = 365
