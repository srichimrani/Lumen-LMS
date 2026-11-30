import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("ENGINE_DATA_DIR", BACKEND_DIR / "data" / "engine"))
RESULTS_DIR = Path(os.getenv("ENGINE_RESULTS_DIR", BACKEND_DIR / "results"))
MIN_WORDS = int(os.getenv("MIN_WORDS", "5"))
LEXICAL_NGRAM_RANGE = (3, 5)

# Module B: embeddings and vector search
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# Pinned commit, so everyone downloads exactly the same model files.
EMBEDDING_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
EMBEDDING_DIM = 384
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
MODEL_DIR = Path(os.getenv("ENGINE_MODEL_DIR", BACKEND_DIR / "models" / "all-MiniLM-L6-v2"))
CHROMA_DIR = Path(os.getenv("ENGINE_CHROMA_DIR", BACKEND_DIR / "data" / "chroma"))
CHROMA_COLLECTION = "submission_sentences"
TOP_K = 5
# Compare with every allowed sentence up to this many, so no match is missed.
# Above it, use ChromaDB's faster approximate (HNSW) search.
EXACT_SEARCH_LIMIT = int(os.getenv("EXACT_SEARCH_LIMIT", "20000"))
