import sys
import os

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import logging
from sqlalchemy import text
from backend.app.main import get_db_session
from backend.app.config import settings
from backend.app.agents.registry import global_agent_registry
from backend.app.knowledge.graph import global_knowledge_graph
from qdrant_client import QdrantClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("migrate_branding")

def migrate_branding():
    logger.info("Starting VELTRIX Memory & Vector Database Migration...")

    # 1. Re-derive the knowledge graph's registry rows from the agent definitions (PostgreSQL)
    logger.info("Syncing updated YAML agent definitions to the knowledge graph...")
    global_agent_registry.load_definitions()
    with get_db_session() as graph_session:
        count = global_knowledge_graph.sync_registry(graph_session, global_agent_registry.definitions)
    logger.info("Knowledge graph sync complete (%d relations).", count)

    # 2. Update PostgreSQL records
    logger.info("Checking and updating PostgreSQL records...")
    with get_db_session() as session:
        # Update knowledge_items using SQLModel ORM
        import re
        from sqlmodel import select
        from backend.app.models.entities import KnowledgeItem
        
        items = session.exec(select(KnowledgeItem)).all()
        updated_k = 0
        for item in items:
            changed = False
            if item.content and "synapse" in item.content.lower():
                item.content = re.sub(r'SYNAPSE(\s+AI\s+(CORPORATION|CORP))?', 'VELTRIX', item.content, flags=re.IGNORECASE)
                item.content = re.sub(r'SYNAPSE', 'VELTRIX', item.content, flags=re.IGNORECASE)
                changed = True
            if item.title and "synapse" in item.title.lower():
                item.title = re.sub(r'SYNAPSE', 'VELTRIX', item.title, flags=re.IGNORECASE)
                changed = True
            if item.claim and "synapse" in item.claim.lower():
                item.claim = re.sub(r'SYNAPSE', 'VELTRIX', item.claim, flags=re.IGNORECASE)
                changed = True
            if changed:
                session.add(item)
                updated_k += 1
        session.commit()
        logger.info(f"Updated knowledge_items rows via ORM: {updated_k}")

        # Check agents table if present
        try:
            res_agents = session.execute(
                text("UPDATE agents SET system_prompt = REPLACE(system_prompt, 'SYNAPSE AI CORPORATION', 'VELTRIX') WHERE system_prompt ILIKE '%SYNAPSE%'")
            )
            logger.info(f"Updated agents rows: {res_agents.rowcount}")
        except Exception as e:
            logger.info(f"Agents table check note: {e}")

        # Check agent_memories, tasks, meetings, reports
        for tbl, col in [("agent_memories", "content"), ("tasks", "description"), ("meetings", "topic"), ("meetings", "transcript"), ("reports", "content")]:
            try:
                res = session.execute(
                    text(f"UPDATE {tbl} SET {col} = REPLACE(REPLACE({col}, 'SYNAPSE AI CORPORATION', 'VELTRIX'), 'SYNAPSE', 'VELTRIX') WHERE {col} ILIKE '%SYNAPSE%'")
                )
                if res.rowcount > 0:
                    logger.info(f"Updated {tbl}.{col}: {res.rowcount} rows")
            except Exception as e:
                logger.debug(f"Table {tbl} update check note: {e}")

        session.commit()
    logger.info("PostgreSQL migration complete.")

    # 3. Verify Qdrant collections
    logger.info("Verifying Qdrant collections...")
    qclient = QdrantClient(url=settings.QDRANT_URL, timeout=5.0)
    
    stale_count_qdrant = 0
    for collection_name in ["agent_knowledge", "agent_memories"]:
        try:
            res, _ = qclient.scroll(
                collection_name=collection_name,
                limit=2000,
                with_payload=True,
                with_vectors=False
            )
            for p in res:
                payload_str = str(p.payload)
                if "SYNAPSE" in payload_str.upper():
                    stale_count_qdrant += 1
                    logger.warning(f"Found stale SYNAPSE in {collection_name} point {p.id}: {payload_str[:120]}")
        except Exception as e:
            logger.warning(f"Error checking collection {collection_name}: {e}")

    logger.info(f"Verification: Total stale SYNAPSE points in Qdrant: {stale_count_qdrant}")

    # 4. Verify PostgreSQL tables
    logger.info("Verifying PostgreSQL tables...")
    stale_count_pg = 0
    with get_db_session() as session:
        for tbl, col in [("knowledge_items", "content"), ("agent_memories", "content"), ("tasks", "description"), ("meetings", "topic"), ("meetings", "transcript"), ("reports", "content")]:
            try:
                res = session.execute(text(f"SELECT COUNT(*) FROM {tbl} WHERE {col} ILIKE '%SYNAPSE%'")).scalar()
                stale_count_pg += res
                if res > 0:
                    logger.warning(f"Found {res} stale rows in {tbl}.{col}")
            except Exception:
                pass

    logger.info(f"Verification: Total stale SYNAPSE rows in PostgreSQL: {stale_count_pg}")

    if stale_count_qdrant == 0 and stale_count_pg == 0:
        logger.info("SUCCESS: 0 stale SYNAPSE references in both Qdrant and PostgreSQL!")
    else:
        logger.error(f"ATTENTION: {stale_count_qdrant} in Qdrant, {stale_count_pg} in PostgreSQL need cleanup.")

if __name__ == "__main__":
    migrate_branding()
