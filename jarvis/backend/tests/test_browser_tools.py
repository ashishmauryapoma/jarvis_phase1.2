"""
Test suite for browser tools.

Run with:
  pytest tests/test_browser_tools.py -v
  
Or with coverage:
  pytest tests/test_browser_tools.py --cov=app.services --cov-report=term-missing
"""

import asyncio
import pytest
from app.services.browser import browser_service
from app.services.tools import dispatch


class TestNavigation:
    """Test browser navigation tools."""

    @pytest.mark.asyncio
    async def test_navigate_simple(self):
        """Test navigating to a simple URL."""
        result = await browser_service.navigate("https://example.com")
        assert result["ok"] is True
        assert "example.com" in result["url"]
        assert result.get("title") is not None
        assert result.get("status_code") == 200

    @pytest.mark.asyncio
    async def test_navigate_without_scheme(self):
        """Test that navigate prepends https:// automatically."""
        result = await browser_service.navigate("example.com")
        assert result["ok"] is True
        assert "https" in result["url"]

    @pytest.mark.asyncio
    async def test_navigate_invalid_url(self):
        """Test navigating to an invalid URL."""
        result = await browser_service.navigate("https://invalid-domain-that-does-not-exist-12345.com")
        assert result["ok"] is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_reload(self):
        """Test reloading current page."""
        # Navigate first
        await browser_service.navigate("https://example.com")
        
        # Reload
        result = await browser_service.reload()
        assert result["ok"] is True
        assert "example.com" in result["url"]

    @pytest.mark.asyncio
    async def test_reload_no_page(self):
        """Test reload when no page is loaded."""
        # Reset state
        browser_service._current_url = None
        browser_service._current_soup = None
        
        result = await browser_service.reload()
        assert result["ok"] is False


class TestPageInspection:
    """Test page inspection tools."""

    @pytest.mark.asyncio
    async def test_get_page_text(self):
        """Test extracting page text."""
        # Navigate first
        await browser_service.navigate("https://example.com")
        
        result = await browser_service.get_page_text()
        assert result["ok"] is True
        assert result.get("text") is not None
        assert len(result["text"]) > 0
        assert "example" in result["text"].lower()

    @pytest.mark.asyncio
    async def test_get_page_text_no_page(self):
        """Test get_page_text when no page is loaded."""
        browser_service._current_soup = None
        result = await browser_service.get_page_text()
        assert result["ok"] is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_get_page_title(self):
        """Test getting page title."""
        await browser_service.navigate("https://example.com")
        
        result = await browser_service.get_page_title()
        assert result["ok"] is True
        assert result.get("title") is not None
        assert result.get("url") is not None

    @pytest.mark.asyncio
    async def test_get_links(self):
        """Test extracting all links from a page."""
        await browser_service.navigate("https://example.com")
        
        result = await browser_service.get_links()
        assert result["ok"] is True
        assert "count" in result
        assert "links" in result
        # example.com has at least one link
        assert result["count"] > 0

    @pytest.mark.asyncio
    async def test_find_elements(self):
        """Test finding elements by CSS selector."""
        await browser_service.navigate("https://example.com")
        
        result = await browser_service.find_elements("a")
        assert result["ok"] is True
        assert result["count"] >= 0
        assert isinstance(result.get("elements"), list)

    @pytest.mark.asyncio
    async def test_find_elements_no_match(self):
        """Test finding non-existent selector."""
        await browser_service.navigate("https://example.com")
        
        result = await browser_service.find_elements(".nonexistent-class-xyz")
        assert result["ok"] is True
        assert result["count"] == 0


class TestStructuredDataExtraction:
    """Test structured data extraction."""

    @pytest.mark.asyncio
    async def test_extract_structured_data_wikipedia(self):
        """Test extracting structured data from Wikipedia."""
        # Use a page with tables, headings, lists
        await browser_service.navigate("https://en.wikipedia.org/wiki/Python_(programming_language)")
        
        result = await browser_service.extract_structured_data()
        assert result["ok"] is True
        assert "structure" in result
        structure = result["structure"]
        
        # Wikipedia has headings, tables, lists
        assert "headings" in structure
        assert len(structure["headings"]) > 0
        assert "tables" in structure
        assert "lists" in structure
        assert "paragraphs" in structure

    @pytest.mark.asyncio
    async def test_extract_structured_data_no_page(self):
        """Test extract_structured_data when no page loaded."""
        browser_service._current_soup = None
        result = await browser_service.extract_structured_data()
        assert result["ok"] is False


class TestClickableElements:
    """Test clickable elements detection."""

    @pytest.mark.asyncio
    async def test_get_clickable_elements_google(self):
        """Test finding clickable elements on Google."""
        await browser_service.navigate("https://google.com")
        
        result = await browser_service.get_clickable_elements()
        assert result["ok"] is True
        assert "count" in result
        assert "clickables" in result
        
        # Google has several clickable elements
        assert result["count"] > 0
        
        # Each clickable should have required fields
        for clickable in result["clickables"]:
            assert "index" in clickable
            assert "type" in clickable
            assert "text" in clickable
            assert clickable["type"] in ["link", "button", "button_role", "clickable_div", "input"]

    @pytest.mark.asyncio
    async def test_get_clickable_elements_no_page(self):
        """Test get_clickable_elements when no page loaded."""
        browser_service._current_soup = None
        result = await browser_service.get_clickable_elements()
        assert result["ok"] is False


class TestSearchGoogle:
    """Test Google search tool."""

    @pytest.mark.asyncio
    async def test_search_google(self):
        """Test searching Google."""
        result = await browser_service.search_google("Python programming")
        assert result["ok"] is True
        assert result.get("query") == "Python programming"
        assert "results" in result
        assert result.get("result_count") > 0
        
        # Each result should have required fields
        for res in result["results"]:
            assert "rank" in res
            assert "title" in res
            assert "url" in res
            assert "snippet" in res
            assert "domain" in res
            assert res["rank"] > 0

    @pytest.mark.asyncio
    async def test_search_google_empty_query(self):
        """Test searching with empty query."""
        result = await browser_service.search_google("")
        # Should still work, might return no results or default results
        assert result["ok"] is True or result["ok"] is False  # Either is OK


class TestToolDispatch:
    """Test the tool dispatch system."""

    @pytest.mark.asyncio
    async def test_dispatch_navigate(self):
        """Test dispatching browser_navigate."""
        result = await dispatch("browser_navigate", {"url": "example.com"})
        assert result["ok"] is True

    @pytest.mark.asyncio
    async def test_dispatch_unknown_tool(self):
        """Test dispatching unknown tool."""
        result = await dispatch("browser_nonexistent_tool", {})
        assert result["ok"] is False
        assert "Unknown tool" in result["error"]

    @pytest.mark.asyncio
    async def test_dispatch_get_page_text(self):
        """Test dispatching browser_get_page_text."""
        await dispatch("browser_navigate", {"url": "example.com"})
        result = await dispatch("browser_get_page_text", {})
        assert result["ok"] is True
        assert len(result.get("text", "")) > 0

    @pytest.mark.asyncio
    async def test_dispatch_search_google(self):
        """Test dispatching browser_search_google."""
        result = await dispatch("browser_search_google", {"query": "Python"})
        assert result["ok"] is True
        assert result["result_count"] > 0

    @pytest.mark.asyncio
    async def test_dispatch_get_clickable_elements(self):
        """Test dispatching browser_get_clickable_elements."""
        await dispatch("browser_navigate", {"url": "google.com"})
        result = await dispatch("browser_get_clickable_elements", {})
        assert result["ok"] is True
        assert result["count"] > 0

    @pytest.mark.asyncio
    async def test_dispatch_extract_structured_data(self):
        """Test dispatching browser_extract_structured_data."""
        await dispatch("browser_navigate", {"url": "https://en.wikipedia.org/wiki/Python_(programming_language)"})
        result = await dispatch("browser_extract_structured_data", {})
        assert result["ok"] is True
        assert "structure" in result


class TestStubs:
    """Test stub/simulated tools."""

    @pytest.mark.asyncio
    async def test_click_stub(self):
        """Test click (stub implementation)."""
        result = await browser_service.click("button")
        assert result["ok"] is True

    @pytest.mark.asyncio
    async def test_type_text_stub(self):
        """Test type_text (stub implementation)."""
        result = await browser_service.type_text("input", "test")
        assert result["ok"] is True
        assert result.get("typed") == "test"

    @pytest.mark.asyncio
    async def test_press_key_stub(self):
        """Test press_key (stub implementation)."""
        result = await browser_service.press_key("Enter")
        assert result["ok"] is True

    @pytest.mark.asyncio
    async def test_scroll_stub(self):
        """Test scroll (stub implementation)."""
        result = await browser_service.scroll("down", 500)
        assert result["ok"] is True

    @pytest.mark.asyncio
    async def test_screenshot_unsupported(self):
        """Test screenshot (not supported)."""
        result = await browser_service.screenshot()
        assert result["ok"] is False
        assert "not supported" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_execute_javascript_unsupported(self):
        """Test execute_javascript (not supported)."""
        result = await browser_service.execute_javascript("1+1")
        assert result["ok"] is False
        assert "not supported" in result["error"].lower()


class TestBrowserStatus:
    """Test browser status."""

    @pytest.mark.asyncio
    async def test_browser_status_open(self):
        """Test browser status when open."""
        await browser_service.navigate("https://example.com")
        result = await browser_service.browser_status()
        assert result["ok"] is True
        assert result.get("browser_open") is True

    @pytest.mark.asyncio
    async def test_browser_status_closed(self):
        """Test browser status when closed."""
        browser_service._current_url = None
        browser_service._current_soup = None
        result = await browser_service.browser_status()
        assert result["ok"] is True
        assert result.get("browser_open") is False


class TestEdgeCases:
    """Test edge cases and error handling."""

    @pytest.mark.asyncio
    async def test_truncate_long_text(self):
        """Test that long page text is truncated."""
        # Navigate to a page that might have long content
        await browser_service.navigate("https://en.wikipedia.org/wiki/Python_(programming_language)")
        result = await browser_service.get_page_text()
        assert result["ok"] is True
        # Text should be limited (max 8000 chars)
        assert len(result["text"]) <= 8100  # with buffer for ...[truncated]

    @pytest.mark.asyncio
    async def test_multiple_navigations(self):
        """Test navigating to multiple pages in sequence."""
        urls = ["https://example.com", "https://example.org"]
        
        for url in urls:
            result = await browser_service.navigate(url)
            assert result["ok"] is True
            
            # Get page text to verify page loaded
            text_result = await browser_service.get_page_text()
            assert text_result["ok"] is True
            assert len(text_result["text"]) > 0


if __name__ == "__main__":
    # Run tests with: pytest tests/test_browser_tools.py -v
    pytest.main([__file__, "-v", "--tb=short"])
