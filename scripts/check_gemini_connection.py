"""Make one bounded Gemini planner call without printing credentials."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)
os.environ["LLM_BASE_URL"] = "https://generativelanguage.googleapis.com/v1beta/openai/"
os.environ["LLM_MODEL"] = "gemini-3.5-flash-lite"
os.environ["MOCK_LLM"] = "false"
from smart_grocery.agents.planner import plan_meals

try:
    result = plan_meals({"days": 1}, [{"id": "rice", "name": "Rice"}])
    print("result:", result)
except Exception as exc:
    print("error_type:", type(exc).__name__)
    print("status_code:", getattr(exc, "status_code", None))
    sys.exit(1)
