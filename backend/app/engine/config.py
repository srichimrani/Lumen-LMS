import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("ENGINE_DATA_DIR", BACKEND_DIR / "data" / "engine"))
RESULTS_DIR = Path(os.getenv("ENGINE_RESULTS_DIR", BACKEND_DIR / "results"))
MIN_WORDS = int(os.getenv("MIN_WORDS", "5"))
LEXICAL_NGRAM_RANGE = (3, 5)
