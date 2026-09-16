"""
Pytest configuration for JARVIS tests.
"""

import pytest
import asyncio
from pathlib import Path
import sys

# Add parent directory to path so imports work
sys.path.insert(0, str(Path(__file__).parent.parent))


# Mark all tests as async
pytestmark = pytest.mark.asyncio


@pytest.fixture
async def reset_browser():
    """Reset browser state before each test."""
    from app.services.browser import browser_service
    
    # Reset to clean state BEFORE test
    browser_service._current_url = None
    browser_service._current_soup = None
    
    yield
    
    # Cleanup after test
    browser_service._current_url = None
    browser_service._current_soup = None
