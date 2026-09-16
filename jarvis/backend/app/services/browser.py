"""
Phase 6 — Real browser automation with Playwright.

Design
──────
• One BrowserManager instance per backend process (singleton).
• Persistent Playwright browser, context, and pages.
• Browser launches on demand (first browser_open call).
• Browser remains alive across multiple tool calls within a session.
• Supports real browser automation:
  - navigate(url) → page.goto()
  - click(selector) → page.click()
  - type_text(selector, text) → page.fill()
  - get_page_text() → evaluate() to get innerText
  - screenshot() → page.screenshot()
  - execute_javascript() → page.evaluate()
  - Multiple tabs/pages with tab management
  - All Playwright features

All methods return {"ok": bool, ...}.
"""

from __future__ import annotations

import asyncio
import base64
import logging
from typing import Optional

logger = logging.getLogger("jarvis.browser")

# Try to import Playwright
try:
    from playwright.async_api import (
        async_playwright,
        Browser,
        BrowserContext,
        Page,
        Playwright,
        TimeoutError as PWTimeout,
    )
    _PLAYWRIGHT_AVAILABLE = True
except ImportError:
    _PLAYWRIGHT_AVAILABLE = False
    logger.warning("[Browser] Playwright not installed — browser tools will be unavailable")


class BrowserManager:
    """
    Manages a persistent Playwright browser with multiple pages/tabs.
    Launches on demand, survives across multiple tool calls.
    """

    def __init__(self) -> None:
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._pages: list[Page] = []
        self._active_page_idx: int = 0
        self._lock = asyncio.Lock()

    def _active_page(self) -> Optional[Page]:
        """Get the currently active page, or None if no pages exist."""
        if 0 <= self._active_page_idx < len(self._pages):
            page = self._pages[self._active_page_idx]
            if page and not page.is_closed():
                return page
        return None

    async def _ensure_browser(self) -> dict:
        """
        Ensure browser is launched and ready.
        Returns {"ok": True} on success or {"ok": False, "error": "..."} on failure.
        """
        async with self._lock:
            if not _PLAYWRIGHT_AVAILABLE:
                return {
                    "ok": False,
                    "error": "Playwright is not installed. Please install: pip install playwright",
                }

            # Check if browser is still connected
            if self._browser is not None and self._browser.is_connected():
                # Browser is alive, ensure we have a page
                if len(self._pages) == 0:
                    try:
                        logger.info("[Browser] Creating initial page")
                        page = await self._context.new_page()
                        self._pages.append(page)
                        self._active_page_idx = 0
                    except Exception as exc:
                        logger.exception("[Browser] Failed to create page")
                        return {"ok": False, "error": f"Failed to create page: {exc}"}
                return {"ok": True}

            # Browser is dead or doesn't exist — start fresh
            try:
                logger.info("[Browser] Starting Playwright")
                self._pw = await async_playwright().start()

                logger.info("[Browser] Launching Chromium (headed=True)")
                self._browser = await self._pw.chromium.launch(
                    headless=False,  # VISIBLE BROWSER
                    args=["--start-maximized"],
                )
                logger.info("[Browser] Chromium launched successfully")

                logger.info("[Browser] Creating browser context")
                self._context = await self._browser.new_context(
                    viewport={"width": 1280, "height": 800},
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0.0.0 Safari/537.36"
                    ),
                )
                logger.info("[Browser] Context created")

                logger.info("[Browser] Creating initial page")
                page = await self._context.new_page()
                self._pages.append(page)
                self._active_page_idx = 0
                logger.info("[Browser] Initial page created")

                return {"ok": True}

            except Exception as exc:
                logger.exception("[Browser] Failed to launch browser")
                return {"ok": False, "error": f"Failed to launch browser: {exc}"}

    # ────────────────────────────────────────────────────────────────
    # Lifecycle
    # ────────────────────────────────────────────────────────────────

    async def open_browser(self) -> dict:
        """Open the browser window (no-op if already open)."""
        result = await self._ensure_browser()
        if result["ok"]:
            logger.info("[Browser] Browser is ready")
            return {
                "ok": True,
                "message": "Browser is open",
                "pages": len(self._pages),
            }
        return result

    async def close_browser(self) -> dict:
        """Close the browser and clean up."""
        try:
            async with self._lock:
                if self._pages:
                    logger.info("[Browser] Closing %d pages", len(self._pages))
                    for page in self._pages:
                        if not page.is_closed():
                            await page.close()
                    self._pages.clear()
                    self._active_page_idx = 0

                if self._context is not None:
                    logger.info("[Browser] Closing context")
                    await self._context.close()
                    self._context = None

                if self._browser is not None:
                    logger.info("[Browser] Closing browser")
                    await self._browser.close()
                    self._browser = None

                if self._pw is not None:
                    logger.info("[Browser] Stopping Playwright")
                    await self._pw.stop()
                    self._pw = None

                logger.info("[Browser] Browser closed")
                return {"ok": True, "message": "Browser closed"}

        except Exception as exc:
            logger.exception("[Browser] Error closing browser")
            return {"ok": False, "error": str(exc)}

    async def browser_status(self) -> dict:
        """Return current browser status."""
        is_open = self._browser is not None and self._browser.is_connected()
        active_url = self._active_page().url if self._active_page() else None

        return {
            "ok": True,
            "browser_open": is_open,
            "pages": len(self._pages),
            "active_page_index": self._active_page_idx if is_open else -1,
            "current_url": active_url or "(none)",
        }

    # ────────────────────────────────────────────────────────────────
    # Navigation
    # ────────────────────────────────────────────────────────────────

    async def navigate(self, url: str) -> dict:
        """Navigate to a URL."""
        result = await self._ensure_browser()
        if not result["ok"]:
            return result

        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            # Normalise URL
            if not url.startswith(("http://", "https://")):
                url = "https://" + url

            logger.info("[Browser] Navigating active page to %s", url)
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            status = resp.status if resp else None
            final_url = page.url
            title = await page.title()

            logger.info("[Browser] Navigation completed: %s | %s", final_url, title)

            return {
                "ok": True,
                "url": final_url,
                "title": title,
                "status_code": status,
            }

        except Exception as exc:
            logger.exception("[Browser] Navigation error")
            return {"ok": False, "error": str(exc)}

    async def go_back(self) -> dict:
        """Navigate back."""
        result = await self._ensure_browser()
        if not result["ok"]:
            return result

        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Going back")
            await page.go_back(wait_until="domcontentloaded", timeout=10000)
            return {"ok": True, "url": page.url, "title": await page.title()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def go_forward(self) -> dict:
        """Navigate forward."""
        result = await self._ensure_browser()
        if not result["ok"]:
            return result

        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Going forward")
            await page.go_forward(wait_until="domcontentloaded", timeout=10000)
            return {"ok": True, "url": page.url, "title": await page.title()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def reload(self) -> dict:
        """Reload the current page."""
        result = await self._ensure_browser()
        if not result["ok"]:
            return result

        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Reloading page")
            await page.reload(wait_until="domcontentloaded", timeout=15000)
            return {"ok": True, "url": page.url, "title": await page.title()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ────────────────────────────────────────────────────────────────
    # Page Inspection
    # ────────────────────────────────────────────────────────────────

    async def get_page_text(self) -> dict:
        """Extract visible text from the page."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Extracting page text")
            text = await page.evaluate("() => document.body.innerText")
            text = (text or "").strip()

            # Truncate if too long
            if len(text) > 8000:
                text = text[:8000] + "\n...[truncated]"

            return {
                "ok": True,
                "url": page.url,
                "title": await page.title(),
                "text": text,
            }

        except Exception as exc:
            logger.exception("[Browser] Error extracting text")
            return {"ok": False, "error": str(exc)}

    async def get_page_title(self) -> dict:
        """Get the current page URL and title."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            return {
                "ok": True,
                "url": page.url,
                "title": await page.title(),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def get_links(self) -> dict:
        """Find all links on the page."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Extracting links")
            links_data = await page.evaluate(
                """() => {
                    return Array.from(document.querySelectorAll('a[href]'))
                        .slice(0, 50)
                        .map(a => ({text: a.innerText.trim(), href: a.href}));
                }"""
            )

            return {
                "ok": True,
                "count": len(links_data),
                "links": links_data,
            }

        except Exception as exc:
            logger.exception("[Browser] Error extracting links")
            return {"ok": False, "error": str(exc)}

    async def find_elements(self, selector: str) -> dict:
        """Find elements matching a CSS selector."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Finding elements: %s", selector)
            elements_data = await page.evaluate(
                f"""(sel) => {{
                    return Array.from(document.querySelectorAll(sel))
                        .slice(0, 20)
                        .map(el => ({{
                            text: el.innerText?.trim() || '',
                            href: el.href || null,
                            tag: el.tagName.toLowerCase()
                        }}));
                }}""",
                selector,
            )

            return {
                "ok": True,
                "count": len(elements_data),
                "elements": elements_data,
            }

        except Exception as exc:
            logger.exception("[Browser] Error finding elements")
            return {"ok": False, "error": str(exc)}

    async def get_form_fields(self) -> dict:
        """Get all form fields on the page."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Extracting form fields")
            fields_data = await page.evaluate(
                """() => {
                    const fields = [];
                    document.querySelectorAll('input, textarea, select').forEach((el, idx) => {
                        if (idx < 30) {
                            fields.push({
                                tag: el.tagName.toLowerCase(),
                                type: el.type || '',
                                name: el.name || '',
                                id: el.id || '',
                                placeholder: el.placeholder || ''
                            });
                        }
                    });
                    return fields;
                }"""
            )

            return {
                "ok": True,
                "fields": fields_data,
            }

        except Exception as exc:
            logger.exception("[Browser] Error extracting form fields")
            return {"ok": False, "error": str(exc)}

    async def get_clickable_elements(self) -> dict:
        """Get all clickable elements on the page."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Extracting clickable elements")
            clickables_data = await page.evaluate(
                """() => {
                    const clickables = [];
                    let index = 0;

                    // Links
                    document.querySelectorAll('a[href]').forEach((el, i) => {
                        if (i < 50 && index < 100) {
                            clickables.push({
                                index: index++,
                                type: 'link',
                                text: el.innerText?.trim() || '(empty link)',
                                href: el.href,
                                selector: 'a'
                            });
                        }
                    });

                    // Buttons
                    document.querySelectorAll('button').forEach((el, i) => {
                        if (i < 30 && index < 100) {
                            const text = el.innerText?.trim();
                            if (text) {
                                clickables.push({
                                    index: index++,
                                    type: 'button',
                                    text: text,
                                    selector: 'button'
                                });
                            }
                        }
                    });

                    // Input buttons
                    document.querySelectorAll('input[type="button"], input[type="submit"]').forEach((el, i) => {
                        if (i < 20 && index < 100) {
                            clickables.push({
                                index: index++,
                                type: el.type,
                                text: el.value,
                                selector: 'input'
                            });
                        }
                    });

                    return clickables;
                }"""
            )

            logger.info("[Browser] Found %d clickable elements", len(clickables_data))

            return {
                "ok": True,
                "count": len(clickables_data),
                "clickables": clickables_data,
            }

        except Exception as exc:
            logger.exception("[Browser] Error extracting clickable elements")
            return {"ok": False, "error": str(exc)}

    # ────────────────────────────────────────────────────────────────
    # Interaction
    # ────────────────────────────────────────────────────────────────

    async def click(self, selector: str) -> dict:
        """Click an element."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Clicking: %s", selector)
            await page.click(selector, timeout=5000)
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
            logger.info("[Browser] Click completed")
            return {"ok": True, "url": page.url, "title": await page.title()}

        except Exception as exc:
            logger.exception("[Browser] Click error")
            return {"ok": False, "error": str(exc)}

    async def type_text(self, selector: str, text: str, clear_first: bool = True) -> dict:
        """Type text into an element."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Typing into %s: %s", selector, text[:50])
            await page.click(selector, timeout=5000)
            if clear_first:
                await page.evaluate(f"el => el.value = ''", await page.query_selector(selector))
            await page.type(selector, text, delay=50)
            logger.info("[Browser] Type completed")
            return {"ok": True, "typed": text}

        except Exception as exc:
            logger.exception("[Browser] Type error")
            return {"ok": False, "error": str(exc)}

    async def press_key(self, key: str) -> dict:
        """Press a keyboard key."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Pressing key: %s", key)
            await page.press("body", key)
            logger.info("[Browser] Key press completed")
            return {"ok": True, "key": key}

        except Exception as exc:
            logger.exception("[Browser] Press key error")
            return {"ok": False, "error": str(exc)}

    async def select_option(self, selector: str, value: str) -> dict:
        """Select an option in a dropdown."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Selecting %s in %s", value, selector)
            await page.select_option(selector, value)
            return {"ok": True, "selected": value}

        except Exception as exc:
            logger.exception("[Browser] Select option error")
            return {"ok": False, "error": str(exc)}

    async def scroll(self, direction: str = "down", amount: int = 500) -> dict:
        """Scroll the page."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Scrolling %s by %d", direction, amount)
            if direction == "down":
                await page.evaluate(f"window.scrollBy(0, {amount})")
            elif direction == "up":
                await page.evaluate(f"window.scrollBy(0, {-amount})")
            elif direction == "top":
                await page.evaluate("window.scrollTo(0, 0)")
            elif direction == "bottom":
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

            return {"ok": True, "direction": direction, "amount": amount}

        except Exception as exc:
            logger.exception("[Browser] Scroll error")
            return {"ok": False, "error": str(exc)}

    async def wait_for_element(self, selector: str, timeout_ms: int = 10000) -> dict:
        """Wait for an element to appear."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Waiting for element: %s", selector)
            await page.wait_for_selector(selector, timeout=timeout_ms)
            logger.info("[Browser] Element appeared")
            return {"ok": True, "selector": selector}

        except Exception as exc:
            logger.exception("[Browser] Wait for element error")
            return {"ok": False, "error": str(exc)}

    async def wait_for_navigation(self, timeout_ms: int = 15000) -> dict:
        """Wait for navigation to complete."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Waiting for navigation")
            await page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
            return {"ok": True, "url": page.url}

        except Exception as exc:
            logger.exception("[Browser] Wait for navigation error")
            return {"ok": False, "error": str(exc)}

    # ────────────────────────────────────────────────────────────────
    # Tabs
    # ────────────────────────────────────────────────────────────────

    async def new_tab(self) -> dict:
        """Open a new tab."""
        result = await self._ensure_browser()
        if not result["ok"]:
            return result

        try:
            logger.info("[Browser] Opening new tab")
            page = await self._context.new_page()
            self._pages.append(page)
            self._active_page_idx = len(self._pages) - 1
            logger.info("[Browser] New tab created at index %d", self._active_page_idx)
            return {
                "ok": True,
                "tab_index": self._active_page_idx,
                "tab_count": len(self._pages),
            }

        except Exception as exc:
            logger.exception("[Browser] Error creating tab")
            return {"ok": False, "error": str(exc)}

    async def list_tabs(self) -> dict:
        """List all open tabs."""
        tabs_info = []
        for idx, page in enumerate(self._pages):
            if not page.is_closed():
                tabs_info.append({
                    "index": idx,
                    "url": page.url,
                    "title": await page.title() if not page.is_closed() else "(closed)",
                    "active": idx == self._active_page_idx,
                })

        return {
            "ok": True,
            "tabs": tabs_info,
            "active_index": self._active_page_idx,
        }

    async def switch_tab(self, index: int) -> dict:
        """Switch to a specific tab."""
        if not (0 <= index < len(self._pages)):
            return {"ok": False, "error": f"Invalid tab index: {index}"}

        page = self._pages[index]
        if page.is_closed():
            return {"ok": False, "error": f"Tab {index} is closed"}

        logger.info("[Browser] Switching to tab %d", index)
        self._active_page_idx = index
        return {
            "ok": True,
            "tab_index": index,
            "url": page.url,
            "title": await page.title(),
        }

    async def close_tab(self, index: Optional[int] = None) -> dict:
        """Close a tab."""
        if index is None:
            index = self._active_page_idx

        if not (0 <= index < len(self._pages)):
            return {"ok": False, "error": f"Invalid tab index: {index}"}

        page = self._pages[index]

        try:
            logger.info("[Browser] Closing tab %d", index)
            if not page.is_closed():
                await page.close()

            # Don't remove from list yet, just mark as closed
            # Update active index if needed
            if self._active_page_idx >= len(self._pages):
                self._active_page_idx = max(0, len(self._pages) - 1)

            logger.info("[Browser] Tab closed")
            return {
                "ok": True,
                "closed_index": index,
                "remaining_tabs": sum(1 for p in self._pages if not p.is_closed()),
            }

        except Exception as exc:
            logger.exception("[Browser] Error closing tab")
            return {"ok": False, "error": str(exc)}

    # ────────────────────────────────────────────────────────────────
    # Screenshots & JS
    # ────────────────────────────────────────────────────────────────

    async def screenshot(self) -> dict:
        """Take a screenshot."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Taking screenshot")
            png_bytes = await page.screenshot(type="png", full_page=False)
            b64 = base64.b64encode(png_bytes).decode("ascii")

            logger.info("[Browser] Screenshot taken: %d bytes", len(png_bytes))
            return {
                "ok": True,
                "format": "png",
                "size_bytes": len(png_bytes),
                "data_base64": b64,
                "url": page.url,
                "title": await page.title(),
            }

        except Exception as exc:
            logger.exception("[Browser] Screenshot error")
            return {"ok": False, "error": str(exc)}

    async def execute_javascript(self, code: str) -> dict:
        """Execute JavaScript in the page context."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Executing JavaScript: %s", code[:60])
            result = await page.evaluate(code)
            logger.info("[Browser] JavaScript result: %s", str(result)[:100])

            return {
                "ok": True,
                "result": str(result),
            }

        except Exception as exc:
            logger.exception("[Browser] JavaScript error")
            return {"ok": False, "error": str(exc)}

    # ────────────────────────────────────────────────────────────────
    # Search
    # ────────────────────────────────────────────────────────────────

    async def search_google(self, query: str) -> dict:
        """Search Google."""
        result = await self._ensure_browser()
        if not result["ok"]:
            return result

        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Searching Google for: %s", query)

            # Navigate to Google
            await page.goto("https://www.google.com", wait_until="domcontentloaded")

            # Find search box and type
            await page.fill('input[name="q"]', query)

            # Press Enter to search
            await page.press('input[name="q"]', "Enter")

            # Wait for results
            await page.wait_for_selector("#search", timeout=10000)

            # Extract results
            results_data = await page.evaluate(
                """() => {
                    const results = [];
                    document.querySelectorAll('#search > div').forEach((div, i) => {
                        if (i < 10) {
                            const h3 = div.querySelector('h3');
                            const a = div.querySelector('a[href]');
                            if (h3 && a) {
                                results.push({
                                    rank: results.length + 1,
                                    title: h3.innerText || '',
                                    url: a.href || '',
                                    href: a.href || ''
                                });
                            }
                        }
                    });
                    return results;
                }"""
            )

            logger.info("[Browser] Found %d search results", len(results_data))

            return {
                "ok": True,
                "query": query,
                "result_count": len(results_data),
                "results": results_data,
                "url": page.url,
            }

        except Exception as exc:
            logger.exception("[Browser] Google search error")
            return {"ok": False, "error": str(exc)}

    async def extract_structured_data(self) -> dict:
        """Extract structured data (tables, headings, lists) from the page."""
        page = self._active_page()
        if not page:
            return {"ok": False, "error": "No active page"}

        try:
            logger.info("[Browser] Extracting structured data")

            structure = await page.evaluate(
                """() => {
                    const data = {
                        headings: [],
                        tables: [],
                        lists: [],
                        paragraphs: []
                    };

                    // Headings
                    document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach((h, i) => {
                        if (i < 20) {
                            data.headings.push({
                                level: parseInt(h.tagName[1]),
                                text: h.innerText?.trim() || ''
                            });
                        }
                    });

                    // Tables
                    document.querySelectorAll('table').forEach((table, ti) => {
                        if (ti < 5) {
                            const rows = [];
                            table.querySelectorAll('tr').forEach((tr, ri) => {
                                if (ri < 20) {
                                    const cells = Array.from(tr.querySelectorAll('td, th'))
                                        .map(td => td.innerText?.trim() || '');
                                    if (cells.length) rows.push(cells);
                                }
                            });
                            if (rows.length) data.tables.push(rows);
                        }
                    });

                    // Lists
                    document.querySelectorAll('ul, ol').forEach((list, li) => {
                        if (li < 5) {
                            const items = Array.from(list.querySelectorAll('li'))
                                .slice(0, 15)
                                .map(li => li.innerText?.trim() || '');
                            if (items.length) {
                                data.lists.push({
                                    type: list.tagName.toLowerCase(),
                                    items: items
                                });
                            }
                        }
                    });

                    // Paragraphs
                    document.querySelectorAll('p').forEach((p, pi) => {
                        if (pi < 10) {
                            const text = p.innerText?.trim() || '';
                            if (text.length > 20) data.paragraphs.push(text.substring(0, 200));
                        }
                    });

                    return data;
                }"""
            )

            logger.info("[Browser] Extracted structured data")

            return {
                "ok": True,
                "url": page.url,
                "title": await page.title(),
                "structure": structure,
                "summary": f"Headings: {len(structure.get('headings', []))}, "
                           f"Tables: {len(structure.get('tables', []))}, "
                           f"Lists: {len(structure.get('lists', []))}",
            }

        except Exception as exc:
            logger.exception("[Browser] Extract structured data error")
            return {"ok": False, "error": str(exc)}


# Singleton instance
browser_service = BrowserManager()
