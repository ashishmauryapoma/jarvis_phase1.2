#!/usr/bin/env python3
"""
Quick test script to verify real Playwright browser is working.

Run with: python test_browser_real.py

This will:
1. Open a real visible Chromium browser
2. Navigate to example.com
3. Take a screenshot
4. Close the browser
"""

import asyncio
from app.services.browser import browser_service, _PLAYWRIGHT_AVAILABLE


async def test_real_browser():
    """Test that we can actually control a real browser."""

    if not _PLAYWRIGHT_AVAILABLE:
        print("✗ Playwright not available!")
        print("  Fix: Use system Python, not venv:")
        print("  python test_browser_real.py")
        return False

    print("✓ Playwright is available")
    print()

    # Test 1: Open browser
    print("Test 1: Opening browser...")
    result = await browser_service.open_browser()
    print(f"  Result: {result}")
    if not result["ok"]:
        print("✗ Failed to open browser")
        return False
    print("✓ Browser opened (you should see a visible window)")
    print()

    # Test 2: Navigate
    print("Test 2: Navigating to example.com...")
    result = await browser_service.navigate("https://example.com")
    print(f"  Result: {result}")
    if not result["ok"]:
        print("✗ Failed to navigate")
        return False
    print(f"✓ Navigated successfully")
    print(f"  URL: {result['url']}")
    print(f"  Title: {result['title']}")
    print()

    # Test 3: Get page text
    print("Test 3: Reading page content...")
    result = await browser_service.get_page_text()
    print(f"  Result OK: {result['ok']}")
    if result["ok"]:
        text = result["text"][:100] + "..." if len(result["text"]) > 100 else result["text"]
        print(f"  Text: {text}")
        print("✓ Page content read successfully")
    else:
        print("✗ Failed to read page")
        return False
    print()

    # Test 4: Get clickable elements
    print("Test 4: Finding clickable elements...")
    result = await browser_service.get_clickable_elements()
    print(f"  Result OK: {result['ok']}")
    if result["ok"]:
        print(f"  Found {result['count']} clickable elements")
        if result["clickables"]:
            first = result["clickables"][0]
            print(f"  First: {first['type']} - {first['text'][:60]}")
        print("✓ Clickable elements found")
    else:
        print("✗ Failed to find elements")
        return False
    print()

    # Test 5: Screenshot
    print("Test 5: Taking screenshot...")
    result = await browser_service.screenshot()
    print(f"  Result OK: {result['ok']}")
    if result["ok"]:
        size_kb = result["size_bytes"] / 1024
        print(f"  Screenshot taken: {size_kb:.1f} KB")
        print("✓ Screenshot captured")
    else:
        print("⚠ Screenshot not supported (HTTP mode?)")
    print()

    # Test 6: Navigate to another site
    print("Test 6: Navigating to Google...")
    result = await browser_service.navigate("https://google.com")
    print(f"  Result OK: {result['ok']}")
    if result["ok"]:
        print(f"  URL: {result['url']}")
        print(f"  Title: {result['title']}")
        print("✓ Navigation to Google successful")
    else:
        print("✗ Failed to navigate to Google")
        return False
    print()

    # Test 7: Close browser
    print("Test 7: Closing browser...")
    result = await browser_service.close_browser()
    print(f"  Result: {result}")
    if not result["ok"]:
        print("✗ Failed to close browser")
        return False
    print("✓ Browser closed")
    print()

    return True


async def main():
    """Run the test."""
    print("=" * 70)
    print("JARVIS BROWSER TEST — Real Playwright Browser")
    print("=" * 70)
    print()

    success = await test_real_browser()

    print("=" * 70)
    if success:
        print("✓ ALL TESTS PASSED")
        print()
        print("The real Playwright browser is working correctly!")
        print("You should have seen a visible Chromium window open and navigate.")
        print()
        print("To use in JARVIS:")
        print("  cd jarvis\\backend")
        print("  python -m uvicorn app.main:app --reload")
        print()
        print("Then open http://localhost:5173 in your browser.")
    else:
        print("✗ TESTS FAILED")
        print()
        print("Troubleshooting:")
        print("1. Use system Python: python test_browser_real.py")
        print("2. NOT venv: .\\venv\\Scripts\\python.exe (won't work on Windows)")
        print("3. Install Playwright: pip install playwright")
        print("4. Install Chromium: python -m playwright install chromium")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
