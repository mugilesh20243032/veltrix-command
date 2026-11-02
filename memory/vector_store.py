import os
import uuid
from typing import List, Dict, Any, Optional
from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels
from qdrant_client.http.exceptions import UnexpectedResponse

class VectorStoreManager:
    """
    Manages long-term memory and contextual history using a local Qdrant Vector DB.
    Qdrant should run as a separate Docker container in production, or a local file DB.
    """
    def __init__(self, host: str = "localhost", port: int = 6333, use_memory: bool = False):
        self.collection_name = "agent_memory"
        
        # Local file or memory fallback for quick dev
        path = os.getenv("QDRANT_PATH", None)
        
        if use_memory:
            self.client = QdrantClient(":memory:")
        elif path:
            self.client = QdrantClient(path=path)
        else:
            try:
                self.client = QdrantClient(url=os.getenv("QDRANT_URL", f"http://{host}:{port}"))
            except Exception:
                # Fallback to local file if docker isn't up
                self.client = QdrantClient(path="./qdrant_data")
                
        self._ensure_collection()
        
        # Simple local embedding fallback, or we can use an HF minimal model
        # For simplicity without loading another large transformer, we'll use FastEmbed.
        # But here we'll assume we pass embeddings manually from the LLM or standard text.

    def _ensure_collection(self):
        try:
            self.client.get_collection(self.collection_name)
        except UnexpectedResponse:
             self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=qmodels.VectorParams(
                    size=1536, # Example size, e.g. for FastEmbed or nomic
                    distance=qmodels.Distance.COSINE
                )
            )
            
    def store_memory(self, session_id: str, text: str, vector: List[float], metadata: Dict[str, Any] = None):
        """
        Stores an interaction or fact into the vector store.
        """
        if metadata is None:
            metadata = {}
        metadata["session_id"] = session_id
        metadata["text"] = text
        
        self.client.upsert(
            collection_name=self.collection_name,
            points=[
                qmodels.PointStruct(
                    id=str(uuid.uuid4()),
                    vector=vector,
                    payload=metadata
                )
            ]
        )

    def retrieve_memory(self, session_id: str, query_vector: List[float], top_k: int = 3) -> List[Dict[str, Any]]:
        """
        Retrieves contextually relevant memories for a specific session.
        """
        search_result = self.client.search(
            collection_name=self.collection_name,
            query_vector=query_vector,
            query_filter=qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="session_id",
                        match=qmodels.MatchValue(value=session_id)
                    )
                ]
            ),
            limit=top_k
        )
        return [hit.payload for hit in search_result]
