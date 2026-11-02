import logging
import asyncio
from modules.scraper_module import ScraperModule
from llm.model_loader import get_llm

logger = logging.getLogger(__name__)

class ScraperAgent:
    """
    Handles unstructured web content extraction and formatting using AI.
    """
    def __init__(self):
        self.scraper_module = ScraperModule()
        self.llm = get_llm("planner") # Needs good reasoning to structure JSON

    async def extract_information(self, url: str, instructions: str) -> str:
        """
        Extracts specific info from a page using ScrapeGraphAI/Playwright module.
        """
        logger.info(f"ScraperAgent extracting info from: {url}")
        
        # We delegate the heavily intelligent scraping to the scraper module
        result = await self.scraper_module.scrape_structured_data(url, instructions)
        return result
