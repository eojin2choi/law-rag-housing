"""청크 → data/law.db (SQLite). 임베딩은 Ollama bge-m3, 정규화한 float32 를 BLOB 으로 저장 (계획서 L3).

사용: python src/index.py      (chunks.jsonl 을 통째로 다시 색인한다)
"""
import json
import pathlib
import sqlite3
import time
import urllib.request

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHUNKS = ROOT / "data" / "chunks.jsonl"
DB = ROOT / "data" / "law.db"
OLLAMA = "http://localhost:11434"
EMBED_MODEL = "bge-m3"
BATCH = 32
COLS = ("id", "law_id", "mst", "law_name", "law_kind", "version_efyd", "promul_date", "promul_no",
        "article_key", "article_no", "title", "path", "efyd", "kind", "header", "text", "rag_text")


def embed(texts):
    req = urllib.request.Request(f"{OLLAMA}/api/embed", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"model": EMBED_MODEL, "input": texts}).encode())
    with urllib.request.urlopen(req, timeout=600) as r:
        v = np.array(json.loads(r.read())["embeddings"], dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def main():
    chunks = [json.loads(l) for l in CHUNKS.open(encoding="utf-8")]
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.execute(f"CREATE TABLE chunks ({', '.join(c + (' PRIMARY KEY' if c == 'id' else '') for c in COLS)}, emb BLOB NOT NULL)")
    t = time.time()
    for i in range(0, len(chunks), BATCH):
        part = chunks[i:i + BATCH]
        vecs = embed([c["rag_text"] for c in part])
        con.executemany(f"INSERT INTO chunks VALUES ({', '.join('?' * (len(COLS) + 1))})",
                        [tuple(c[k] for k in COLS) + (v.tobytes(),) for c, v in zip(part, vecs)])
        print(f"  {min(i + BATCH, len(chunks))}/{len(chunks)}", flush=True)
    con.commit()
    print(f"색인 {len(chunks)}개, {time.time() - t:.0f}초 → {DB}")


if __name__ == "__main__":
    main()
