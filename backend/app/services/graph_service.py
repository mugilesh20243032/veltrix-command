import logging
import time
from typing import List, Dict, Any, Optional
from backend.app.config import settings

logger = logging.getLogger(__name__)

class Neo4jGraphService:
    """
    Service wrapper for managing Neo4j Knowledge Graph connections and Cypher queries.
    Operates in fallback mode if Neo4j is offline or initializing.
    """
    def __init__(self):
        self.uri = settings.NEO4J_URI
        self.user = settings.NEO4J_USER
        self.password = settings.NEO4J_PASSWORD
        self.driver = None
        self._last_failure = 0.0
        self._connect()

    # After a failed connect, stay in fallback mode this long before trying again.
    RECONNECT_COOLDOWN_SECONDS = 60.0

    def _connect(self):
        try:
            from neo4j import GraphDatabase
            self.driver = GraphDatabase.driver(
                self.uri,
                auth=(self.user, self.password),
                max_connection_lifetime=3600,
                connection_timeout=3.0,
                max_transaction_retry_time=2.0,
            )
            # Verify connectivity
            self.driver.verify_connectivity()
            logger.info(f"Successfully connected to Neo4j Knowledge Graph at {self.uri}")
        except Exception as e:
            logger.warning(f"Neo4j Knowledge Graph connection offline ({e}). Graph layer operating in memory fallback mode.")
            self.driver = None
            self._last_failure = time.monotonic()

    def execute_cypher(self, query: str, parameters: Dict[str, Any] = None) -> List[Dict[str, Any]]:
        """Executes a Cypher query against Neo4j and returns results as a list of dicts."""
        if not self.driver:
            if time.monotonic() - self._last_failure < self.RECONNECT_COOLDOWN_SECONDS:
                return []
            self._connect()
            if not self.driver:
                return []

        parameters = parameters or {}
        results = []
        try:
            with self.driver.session() as session:
                result = session.run(query, parameters)
                for record in result:
                    results.append(record.data())
            return results
        except Exception as e:
            logger.error(f"Error executing Cypher query: {e}")
            return []

    def close(self):
        if self.driver:
            try:
                self.driver.close()
            except Exception:
                pass

global_graph_service = Neo4jGraphService()
