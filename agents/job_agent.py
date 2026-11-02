import logging
from agents.web_agent import WebAgent
from modules.browser_module import global_browser

logger = logging.getLogger(__name__)

class JobAgent:
    """
    Specialized agent for finding and applying to jobs.
    Uses WebAgent for searching and Playwright via BrowserModule for applications.
    """
    def __init__(self):
        self.web_agent = WebAgent()
        self.browser = global_browser

    def find_jobs(self, keywords: str, location: str) -> str:
        """
        Searches for job listings.
        """
        query = f"{keywords} jobs in {location} site:linkedin.com OR site:indeed.com"
        logger.info(f"JobAgent searching: {query}")
        results = self.web_agent.analyze_and_search(query)
        return results

    async def apply_to_job(self, job_url: str, resume_path: str) -> str:
        """
        Uses Playwright to navigate to a job and automate filling out the application.
        """
        logger.info(f"JobAgent attempting to apply at: {job_url}")
        
        # Simulated Playwright interaction
        page = await self.browser.get_new_page()
        try:
            # await page.goto(job_url)
            # await page.fill('input[name="first_name"]', "User")
            # await page.set_input_files('input[type="file"]', resume_path)
            # await page.click('button[type="submit"]')
            action_result = f"Successfully simulated submitting application to {job_url}"
        except Exception as e:
            action_result = f"Failed to apply: {e}"
        finally:
            await page.close()
            
        return action_result
