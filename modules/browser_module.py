import asyncio
from typing import Optional
from playwright.async_api import async_playwright, Page, Browser

class BrowserModule:
    """
    Handles Playwright browser automation for web searching and scraping agents.
    """
    def __init__(self):
        self._pw = None
        self._browser: Optional[Browser] = None
        
    async def initialize(self):
        if not self._pw:
            self._pw = await async_playwright().start()
            # Run headless for Docker environments
            self._browser = await self._pw.chromium.launch(headless=True)
            
    async def get_new_page(self) -> Page:
        if not self._browser:
            await self._initialize()
        return await self._browser.new_page()

    async def close(self):
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None

    async def extract_text(self, url: str) -> str:
        """
        Navigates to a URL and extracts the inner text of the body.
        Good for basic scraping if advanced AI tools aren't necessary.
        """
        page = await self.get_new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded")
            text = await page.evaluate("() => document.body.innerText")
            return text
        except Exception as e:
            return f"Failed to extract text from {url}: {str(e)}"
        finally:
            await page.close()

# Global browser instance for use across agents
global_browser = BrowserModule()
