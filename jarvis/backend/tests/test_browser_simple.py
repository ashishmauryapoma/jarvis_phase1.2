"""
Simple synchronous test suite for browser tools.

Run with:
  pytest tests/test_browser_simple.py -v
"""

import asyncio
from app.services.browser import browser_service
from app.services.tools import dispatch


def reset_state():
    """Reset browser state."""
    browser_service._current_url = None
    browser_service._current_soup = None


class TestStubs:
    """Test stub/simulated tools (always work)."""

    def test_click_stub(self):
        """Test click (stub implementation)."""
        result = asyncio.run(browser_service.click("button"))
        assert result["ok"] is True

    def test_type_text_stub(self):
        """Test type_text (stub implementation)."""
        result = asyncio.run(browser_service.type_text("input", "test"))
        assert result["ok"] is True
        assert result.get("typed") == "test"

    def test_press_key_stub(self):
        """Test press_key (stub implementation)."""
        result = asyncio.run(browser_service.press_key("Enter"))
        assert result["ok"] is True

    def test_scroll_stub(self):
        """Test scroll (stub implementation)."""
        result = asyncio.run(browser_service.scroll("down", 500))
        assert result["ok"] is True

    def test_screenshot_unsupported(self):
        """Test screenshot (not supported in HTTP mode)."""
        result = asyncio.run(browser_service.screenshot())
        assert result["ok"] is False
        assert "not supported" in result["error"].lower()

    def test_execute_javascript_unsupported(self):
        """Test execute_javascript (not supported in HTTP mode)."""
        result = asyncio.run(browser_service.execute_javascript("1+1"))
        assert result["ok"] is False
        assert "not supported" in result["error"].lower()


class TestBrowserStatus:
    """Test browser status."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_browser_status_closed(self):
        """Test browser status when closed."""
        reset_state()
        result = asyncio.run(browser_service.browser_status())
        assert result["ok"] is True
        assert result.get("browser_open") is False

    def test_open_browser(self):
        """Test opening browser."""
        reset_state()
        result = asyncio.run(browser_service.open_browser())
        assert result["ok"] is True


class TestNavigation:
    """Test browser navigation."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_navigate_example(self):
        """Test navigating to example.com."""
        result = asyncio.run(browser_service.navigate("https://example.com"))
        assert result["ok"] is True
        assert "example.com" in result["url"]
        assert result.get("title") is not None
        assert result.get("status_code") == 200

    def test_navigate_without_scheme(self):
        """Test that navigate prepends https:// automatically."""
        result = asyncio.run(browser_service.navigate("example.com"))
        assert result["ok"] is True
        assert "https" in result["url"]

    def test_navigate_invalid_url(self):
        """Test navigating to invalid URL."""
        result = asyncio.run(browser_service.navigate("https://invalid-xyz-nonexistent.com"))
        assert result["ok"] is False
        assert "error" in result

    def test_reload(self):
        """Test reloading current page."""
        # Navigate first
        asyncio.run(browser_service.navigate("https://example.com"))
        
        # Reload
        result = asyncio.run(browser_service.reload())
        assert result["ok"] is True
        assert "example.com" in result["url"]

    def test_reload_no_page(self):
        """Test reload when no page loaded."""
        reset_state()
        result = asyncio.run(browser_service.reload())
        assert result["ok"] is False


class TestPageInspection:
    """Test page inspection tools."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_get_page_text(self):
        """Test extracting page text."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.get_page_text())
        assert result["ok"] is True
        assert result.get("text") is not None
        assert len(result["text"]) > 0
        assert "example" in result["text"].lower()

    def test_get_page_text_no_page(self):
        """Test get_page_text when no page loaded."""
        reset_state()
        result = asyncio.run(browser_service.get_page_text())
        assert result["ok"] is False
        assert "error" in result

    def test_get_page_title(self):
        """Test getting page title."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.get_page_title())
        assert result["ok"] is True
        assert result.get("title") is not None
        assert result.get("url") is not None

    def test_get_links(self):
        """Test extracting all links."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.get_links())
        assert result["ok"] is True
        assert "count" in result
        assert "links" in result
        assert result["count"] >= 0

    def test_find_elements(self):
        """Test finding elements by CSS selector."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.find_elements("a"))
        assert result["ok"] is True
        assert result["count"] >= 0
        assert isinstance(result.get("elements"), list)

    def test_find_elements_no_match(self):
        """Test finding non-existent selector."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.find_elements(".nonexistent-xyz"))
        assert result["ok"] is True
        assert result["count"] == 0


class TestSearchGoogle:
    """Test Google search."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_search_google(self):
        """Test searching Google."""
        result = asyncio.run(browser_service.search_google("Python programming"))
        assert result["ok"] is True
        assert result.get("query") == "Python programming"
        assert "results" in result
        assert result.get("result_count") >= 0
        
        # If results exist, check structure
        if result["result_count"] > 0:
            for res in result["results"]:
                assert "rank" in res
                assert "title" in res
                assert "url" in res
                assert "snippet" in res
                assert "domain" in res


class TestStructuredDataExtraction:
    """Test structured data extraction."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_extract_structured_data_no_page(self):
        """Test extract_structured_data when no page loaded."""
        reset_state()
        result = asyncio.run(browser_service.extract_structured_data())
        assert result["ok"] is False

    def test_extract_structured_data_example(self):
        """Test extracting structured data from example.com."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.extract_structured_data())
        assert result["ok"] is True
        assert "structure" in result
        structure = result["structure"]
        
        # Check all expected fields exist
        assert "headings" in structure
        assert "tables" in structure
        assert "lists" in structure
        assert "paragraphs" in structure
        assert "links" in structure


class TestClickableElements:
    """Test clickable elements detection."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_get_clickable_elements_no_page(self):
        """Test get_clickable_elements when no page loaded."""
        reset_state()
        result = asyncio.run(browser_service.get_clickable_elements())
        assert result["ok"] is False

    def test_get_clickable_elements_example(self):
        """Test finding clickable elements on example.com."""
        asyncio.run(browser_service.navigate("https://example.com"))
        
        result = asyncio.run(browser_service.get_clickable_elements())
        assert result["ok"] is True
        assert "count" in result
        assert "clickables" in result
        
        # Each clickable should have required fields
        for clickable in result["clickables"]:
            assert "index" in clickable
            assert "type" in clickable
            assert "text" in clickable


class TestToolDispatch:
    """Test the tool dispatch system."""

    def setup_method(self):
        """Setup before each test."""
        reset_state()

    def test_dispatch_navigate(self):
        """Test dispatching browser_navigate."""
        result = asyncio.run(dispatch("browser_navigate", {"url": "example.com"}))
        assert result["ok"] is True

    def test_dispatch_unknown_tool(self):
        """Test dispatching unknown tool."""
        result = asyncio.run(dispatch("browser_nonexistent", {}))
        assert result["ok"] is False
        assert "Unknown tool" in result["error"]

    def test_dispatch_get_page_text(self):
        """Test dispatching browser_get_page_text."""
        asyncio.run(dispatch("browser_navigate", {"url": "example.com"}))
        result = asyncio.run(dispatch("browser_get_page_text", {}))
        assert result["ok"] is True
        assert len(result.get("text", "")) > 0

    def test_dispatch_search_google(self):
        """Test dispatching browser_search_google."""
        result = asyncio.run(dispatch("browser_search_google", {"query": "Python"}))
        assert result["ok"] is True

    def test_dispatch_get_clickable_elements(self):
        """Test dispatching browser_get_clickable_elements."""
        asyncio.run(dispatch("browser_navigate", {"url": "example.com"}))
        result = asyncio.run(dispatch("browser_get_clickable_elements", {}))
        assert result["ok"] is True

    def test_dispatch_extract_structured_data(self):
        """Test dispatching browser_extract_structured_data."""
        asyncio.run(dispatch("browser_navigate", {"url": "https://example.com"}))
        result = asyncio.run(dispatch("browser_extract_structured_data", {}))
        assert result["ok"] is True
        assert "structure" in result


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v", "--tb=short"])
