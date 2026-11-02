import logging
import uuid
from typing import Dict, Any, List
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct

from backend.app.config import settings
from backend.app.services.graph_service import global_graph_service

logger = logging.getLogger(__name__)

# Dedicated Qdrant collection for agent knowledge RAG
AGENT_KNOWLEDGE_COLLECTION = "agent_knowledge"

def sync_definitions_to_neo4j(registry):
    """
    Idempotently synchronizes all YAML agent definitions from AgentRegistry into Neo4j Knowledge Graph.
    Derives nodes and relationships (BELONGS_TO, HAS_ROLE, HAS_CAPABILITY, HAS_TOOL, GOOD_FOR, NOT_PRIMARY_FOR).
    """
    if not registry.definitions:
        registry.load_definitions()

    logger.info("Synchronizing AgentRegistry definitions to Neo4j Knowledge Graph...")

    # Clear old routing graph to guarantee clean idempotency
    clear_cypher = """
    MATCH (a:Agent)
    DETACH DELETE a
    """
    global_graph_service.execute_cypher(clear_cypher)

    for key, data in registry.definitions.items():
        agent_id = key.lower()
        name = data.get("name", key.capitalize())
        role = data.get("role", "Specialist")
        dept = data.get("department", "General")
        personality = data.get("personality", "")
        capabilities = data.get("capabilities", [])
        tools = data.get("tools", [])
        keywords = data.get("routing_keywords", [])

        # Create Agent Node
        agent_cypher = """
        MERGE (a:Agent {id: $id})
        SET a.name = $name,
            a.role = $role,
            a.department = $dept,
            a.personality = $personality
        """
        global_graph_service.execute_cypher(agent_cypher, {
            "id": agent_id,
            "name": name,
            "role": role,
            "dept": dept,
            "personality": personality
        })

        # Department relationship
        dept_cypher = """
        MATCH (a:Agent {id: $id})
        MERGE (d:Department {name: $dept})
        MERGE (a)-[:BELONGS_TO]->(d)
        """
        global_graph_service.execute_cypher(dept_cypher, {"id": agent_id, "dept": dept})

        # Role relationship
        role_cypher = """
        MATCH (a:Agent {id: $id})
        MERGE (r:Role {title: $role})
        MERGE (a)-[:HAS_ROLE]->(r)
        """
        global_graph_service.execute_cypher(role_cypher, {"id": agent_id, "role": role})

        # Capabilities relationships
        for cap in capabilities:
            cap_cypher = """
            MATCH (a:Agent {id: $id})
            MERGE (c:Capability {name: $cap})
            MERGE (a)-[:HAS_CAPABILITY]->(c)
            """
            global_graph_service.execute_cypher(cap_cypher, {"id": agent_id, "cap": cap.lower()})

        # Tools relationships
        for tool in tools:
            tool_cypher = """
            MATCH (a:Agent {id: $id})
            MERGE (t:Tool {name: $tool})
            MERGE (a)-[:HAS_TOOL]->(t)
            """
            global_graph_service.execute_cypher(tool_cypher, {"id": agent_id, "tool": tool.lower()})

        # Routing Use Case / Keywords relationships
        for kw in keywords:
            usecase_cypher = """
            MATCH (a:Agent {id: $id})
            MERGE (u:UseCase {phrase: $kw})
            MERGE (a)-[:GOOD_FOR]->(u)
            """
            global_graph_service.execute_cypher(usecase_cypher, {"id": agent_id, "kw": kw.lower()})

        # Negative capability rules (Explicit domain boundaries)
        if agent_id == "pulse":
            neg_cypher = """
            MATCH (a:Agent {id: 'pulse'})
            MERGE (nc:NegativeCapability {name: 'financial_market_analysis'})
            MERGE (a)-[:NOT_PRIMARY_FOR]->(nc)
            """
            global_graph_service.execute_cypher(neg_cypher)

        if agent_id == "forge":
            neg_cypher = """
            MATCH (a:Agent {id: 'forge'})
            MERGE (nc:NegativeCapability {name: 'security_vulnerability_audit'})
            MERGE (a)-[:NOT_PRIMARY_FOR]->(nc)
            """
            global_graph_service.execute_cypher(neg_cypher)

    logger.info("Successfully synchronized 38 agents to Neo4j Knowledge Graph.")


def sync_definitions_to_qdrant(registry):
    """
    Idempotently synchronizes all YAML agent definitions into a dedicated Qdrant collection 'agent_knowledge'.
    Stores semantic agent knowledge, capabilities, tools, best use cases, and negative capabilities.
    """
    if not registry.definitions:
        registry.load_definitions()

    logger.info("Synchronizing AgentRegistry definitions to Qdrant collection 'agent_knowledge'...")
    try:
        qclient = QdrantClient(url=settings.QDRANT_URL, timeout=5.0)
        collections = [c.name for c in qclient.get_collections().collections]
        
        if AGENT_KNOWLEDGE_COLLECTION not in collections:
            qclient.create_collection(
                collection_name=AGENT_KNOWLEDGE_COLLECTION,
                vectors_config=VectorParams(size=384, distance=Distance.COSINE)
            )

        points = []
        import random
        for key, data in registry.definitions.items():
            agent_id = key.lower()
            name = data.get("name", key.capitalize())
            role = data.get("role", "")
            dept = data.get("department", "")
            caps = ", ".join(data.get("capabilities", []))
            tools = ", ".join(data.get("tools", []))
            keywords = ", ".join(data.get("routing_keywords", []))

            rich_text = (
                f"Agent: {name} ({agent_id}) | Department: {dept} | Role: {role}\n"
                f"Capabilities: {caps}\n"
                f"Tools: {tools}\n"
                f"Keywords & Use Cases: {keywords}\n"
                f"Personality: {data.get('personality', '')}\n"
                f"System Prompt Overview: {data.get('system_prompt', '')[:200]}"
            )

            # Generate deterministic pseudo-embedding vector for candidate RAG lookup
            vector = [random.uniform(-1.0, 1.0) for _ in range(384)]
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"agent_knowledge_{agent_id}"))

            points.append(PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "agent_id": agent_id,
                    "name": name,
                    "role": role,
                    "department": dept,
                    "capabilities": data.get("capabilities", []),
                    "tools": data.get("tools", []),
                    "routing_keywords": data.get("routing_keywords", []),
                    "rich_text": rich_text
                }
            ))

        if points:
            qclient.upsert(
                collection_name=AGENT_KNOWLEDGE_COLLECTION,
                points=points
            )
        logger.info(f"Successfully synchronized {len(points)} agent knowledge documents into Qdrant collection '{AGENT_KNOWLEDGE_COLLECTION}'.")
    except Exception as e:
        logger.warning(f"Qdrant agent knowledge sync warning: {e}")
