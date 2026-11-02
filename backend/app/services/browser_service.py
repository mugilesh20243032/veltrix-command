import asyncio
import logging
import re
from typing import Dict, Any, Optional
from playwright.async_api import async_playwright, Browser, BrowserContext

logger = logging.getLogger(__name__)

class BrowserService:
    """
    Reusable Web Browser & Scraping Gateway backed by Playwright.
    Manages browser instance lifecycle, connection pooling, concurrency limits, safe timeouts,
    and structured page content extraction.
    """
    def __init__(self, max_concurrency: int = 5, timeout_ms: int = 15000):
        self.max_concurrency = max_concurrency
        self.timeout_ms = timeout_ms
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def initialize(self):
        """Initializes shared Playwright Chromium instance."""
        if not self.browser:
            try:
                self.playwright = await async_playwright().start()
                self.browser = await self.playwright.chromium.launch(
                    headless=True,
                    args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]
                )
                self.context = await self.browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                    viewport={"width": 1280, "height": 800}
                )
                logger.info("[BROWSER SERVICE] Playwright Chromium pool initialized.")
            except Exception as e:
                logger.error(f"[BROWSER SERVICE] Failed to initialize Playwright: {e}")

    async def extract_page_text(self, url: str) -> Dict[str, Any]:
        """Extracts clean text content, title, and metadata from a target URL safely."""
        await self.initialize()

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        async with self._semaphore:
            if not self.context:
                return {"status": "error", "error": "Browser pool unavailable", "url": url}

            page = await self.context.new_page()
            try:
                page.set_default_timeout(self.timeout_ms)
                response = await page.goto(url, wait_until="domcontentloaded")
                
                title = await page.title()
                raw_text = await page.evaluate("document.body.innerText")
                clean_text = re.sub(r'\s+', ' ', raw_text).strip()

                status_code = response.status if response else 200

                return {
                    "status": "success",
                    "url": url,
                    "title": title,
                    "status_code": status_code,
                    "extracted_text": clean_text[:4000],  # 4k preview for LLM
                    "length": len(clean_text)
                }
            except Exception as e:
                logger.error(f"[BROWSER SERVICE] Page extraction failed for {url}: {e}")
                return {
                    "status": "error",
                    "url": url,
                    "error": str(e)
                }
            finally:
                await page.close()

    async def close(self):
        """Closes Playwright pool cleanly."""
        if self.browser:
            await self.browser.close()
            self.browser = None
        if self.playwright:
            await self.playwright.stop()
            self.playwright = None

global_browser_service = BrowserService()
