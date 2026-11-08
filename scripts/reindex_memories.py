"""Embed agent memories that are missing from the vector store (real bge-small embeddings).

Memories stored before real embeddings existed carry a vector_id that points into an abandoned collection of
random vectors. This re-embeds them into the current collection and updates only the vector_id column.

Dry run (default) only reports what would change:
    docker exec -w /app -e PYTHONPATH=/app ai_org_backend python /tmp/reindex_memories.py
Apply:
    docker exec -w /app -e PYTHONPATH=/app ai_org_backend python /tmp/reindex_memories.py --apply
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlmodel import select, func  # noqa: E402

from backend.app.main import get_db_session  # noqa: E402
from backend.app.memory.embeddings import embedding_status  # noqa: E402
from backend.app.memory.manager import global_memory_manager as mgr  # noqa: E402
from backend.app.models.entities import AgentMemory  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write the embeddings (default: dry run)")
    args = parser.parse_args()

    status = mgr.status()
    emb = embedding_status()
    print(f"vector store: reachable={status['reachable']} collection={status['collection']} points={status['points']}")
    print(f"embedder:     available={emb['available']} name={emb['name']}")
    if not status["reachable"] or not emb["available"]:
        print("cannot continue: need both a reachable vector store and an embedding model")
        return 2

    with get_db_session() as session:
        total = session.exec(select(func.count()).select_from(AgentMemory)).one()
        present = mgr._indexed_memory_ids(mgr._get_client())
        missing = total - len(present)
        print(f"memories:     {total} stored, {len(present)} already embedded, {missing} to embed")
        if not args.apply:
            print("dry run: nothing written. Re-run with --apply to embed them.")
            return 0
        started = time.time()
        done = mgr.reindex(session, rebuild=True)
        print(f"embedded {done} memories in {time.time() - started:.0f}s; vectors in store now: {mgr.status()['points']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
