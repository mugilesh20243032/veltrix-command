import logging
from modules.document_module import DocumentModule
from llm.model_loader import get_llm

logger = logging.getLogger(__name__)

class DocumentAgent:
    """
    Agent responsible for generating various document types using the DocumentModule.
    Drafts the content utilizing the LLM before saving it.
    """
    def __init__(self):
        self.doc_module = DocumentModule()
        self.llm = get_llm("planner") # High context and reasoning required

    def create_document(self, task_description: str, format_type: str, file_name: str) -> str:
        """
        Uses the LLM to draft the content, then uses the module to generate the requested file type.
        """
        logger.info(f"DocumentAgent drafting a {format_type} document: {file_name}")
        
        # Generate the content utilizing the LLM
        prompt = f"Write the complete content for a {format_type} document based on the following request:\n{task_description}"
        # In actual LangChain: content = self.llm.invoke(prompt)
        content = f"Simulated drafted content for: {task_description}"
        
        # Generate the file
        result_path = self.doc_module.generate_document(file_name, content, format_type)
        return result_path
