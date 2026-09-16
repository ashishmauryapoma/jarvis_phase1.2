"""
Phase 6 — Gemini tool schemas + dispatch registry.

Two responsibilities:
  1. SCHEMAS  — build the list of google.genai types.Tool objects that get
                registered in the LiveConnectConfig so Gemini knows what it
                can call.
  2. DISPATCH — given a tool name + args dict from a LiveServerToolCall,
                call the correct BrowserService method and return the result
                dict.

Adding a new browser capability = add one _decl() entry + one line in
DISPATCH_TABLE.  Nothing else needs to change.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from google.genai import types

from app.services.browser import browser_service

logger = logging.getLogger("jarvis.tools")


# ─────────────────────────────────────────────────────────────────────────
#  Schema helpers
# ─────────────────────────────────────────────────────────────────────────

def _str(desc: str) -> types.Schema:
    return types.Schema(type="STRING", description=desc)

def _int(desc: str) -> types.Schema:
    return types.Schema(type="INTEGER", description=desc)

def _bool(desc: str) -> types.Schema:
    return types.Schema(type="BOOLEAN", description=desc)

def _decl(
    name: str,
    description: str,
    required: list[str] | None = None,
    props: dict[str, types.Schema] | None = None,
) -> types.FunctionDeclaration:
    params: dict[str, Any] = {"type": "OBJECT"}
    if props:
        params["properties"] = props
    if required:
        params["required"] = required
    return types.FunctionDeclaration(
        name=name,
        description=description,
        parameters=types.Schema(**params) if props or required else None,
    )


# ─────────────────────────────────────────────────────────────────────────
#  Function declarations (what Gemini sees)
# ─────────────────────────────────────────────────────────────────────────

_DECLARATIONS: list[types.FunctionDeclaration] = [

    # ── Browser lifecycle ────────────────────────────────────────────────
    _decl(
        "browser_open",
        "Open the browser window. No-op if the browser is already open. "
        "Always call this before any other browser tool if you are unsure "
        "whether the browser is open.",
    ),
    _decl(
        "browser_close",
        "Close the browser window and release all resources.",
    ),
    _decl(
        "browser_status",
        "Return the current state of the browser: whether it is open, "
        "the active URL, and the list of open tabs.",
    ),

    # ── Navigation ───────────────────────────────────────────────────────
    _decl(
        "browser_navigate",
        "Navigate the active browser tab to a URL. "
        "Automatically prepends https:// if the scheme is missing. "
        "Returns the final URL and page title after loading.",
        required=["url"],
        props={"url": _str("The URL to navigate to, e.g. 'https://youtube.com' or 'google.com'.")},
    ),
    _decl(
        "browser_back",
        "Go back one step in the browser history.",
    ),
    _decl(
        "browser_forward",
        "Go forward one step in the browser history.",
    ),
    _decl(
        "browser_reload",
        "Reload the current page.",
    ),

    # ── Page inspection ──────────────────────────────────────────────────
    _decl(
        "browser_get_page_text",
        "Extract and return the visible text content of the current page. "
        "Useful for reading articles, search results, or any page content. "
        "Text is truncated to 8000 characters.",
    ),
    _decl(
        "browser_get_page_title",
        "Return the current page URL and title without fetching the full content.",
    ),
    _decl(
        "browser_find_elements",
        "Find all elements matching a CSS selector and return their text, "
        "href, and aria-label. Returns up to 20 elements.",
        required=["selector"],
        props={"selector": _str(
            "CSS selector to match, e.g. 'a', 'h3', 'button', '#search-results li'."
        )},
    ),
    _decl(
        "browser_get_links",
        "Return all hyperlinks on the current page (up to 50), each with "
        "link text and href URL.",
    ),
    _decl(
        "browser_get_form_fields",
        "List all input fields, textareas, and select elements on the "
        "current page — useful before filling in a form.",
    ),

    # ── Interaction ──────────────────────────────────────────────────────
    _decl(
        "browser_click",
        "Click an element on the page identified by a CSS selector or "
        "Playwright locator string (e.g. 'button:has-text(\"Sign in\")', "
        "'a[href*=\"youtube\"]', '#submit-btn'). "
        "Waits for the element to be visible before clicking.",
        required=["selector"],
        props={"selector": _str("CSS / Playwright locator for the element to click.")},
    ),
    _decl(
        "browser_type",
        "Type text into an input field or textarea identified by a CSS "
        "selector. Clears the field first by default.",
        required=["selector", "text"],
        props={
            "selector": _str("CSS selector of the input/textarea to type into."),
            "text":     _str("The text to type."),
            "clear_first": _bool(
                "Whether to clear the field before typing. Defaults to true."
            ),
        },
    ),
    _decl(
        "browser_press_key",
        "Press a keyboard key, e.g. 'Enter', 'Tab', 'Escape', 'ArrowDown'. "
        "Useful for submitting search forms after typing.",
        required=["key"],
        props={"key": _str("Key name as understood by Playwright, e.g. 'Enter'.")},
    ),
    _decl(
        "browser_select_option",
        "Select an option in a <select> dropdown by value or visible label.",
        required=["selector", "value"],
        props={
            "selector": _str("CSS selector of the <select> element."),
            "value":    _str("The option value or visible label to select."),
        },
    ),
    _decl(
        "browser_scroll",
        "Scroll the current page. direction can be 'up', 'down', 'top', "
        "or 'bottom'. amount is the number of pixels to scroll (default 500).",
        props={
            "direction": _str("Scroll direction: 'up', 'down', 'top', or 'bottom'."),
            "amount":    _int("Pixels to scroll for 'up'/'down'. Default 500."),
        },
    ),

    # ── Waiting ──────────────────────────────────────────────────────────
    _decl(
        "browser_wait_for_element",
        "Wait until an element matching a CSS selector appears on the page. "
        "Useful after triggering an action that causes dynamic content to load.",
        required=["selector"],
        props={
            "selector":   _str("CSS selector to wait for."),
            "timeout_ms": _int("Maximum wait in milliseconds. Default 10000."),
        },
    ),

    # ── Search ───────────────────────────────────────────────────────────
    _decl(
        "browser_search_google",
        "Open Google and search for the given query. Returns the top 10 "
        "search result titles and URLs without opening any of them.",
        required=["query"],
        props={"query": _str("The search query to send to Google.")},
    ),

    # ── Tabs ─────────────────────────────────────────────────────────────
    _decl(
        "browser_new_tab",
        "Open a new browser tab and switch focus to it.",
    ),
    _decl(
        "browser_list_tabs",
        "List all open browser tabs with their index, URL, and title.",
    ),
    _decl(
        "browser_switch_tab",
        "Switch the active tab to the one at the given 0-based index.",
        required=["index"],
        props={"index": _int("0-based index of the tab to activate.")},
    ),
    _decl(
        "browser_close_tab",
        "Close a browser tab. Closes the current tab if no index is given.",
        props={"index": _int("0-based index of the tab to close. Omit to close the active tab.")},
    ),

    # ── Screenshot ───────────────────────────────────────────────────────
    _decl(
        "browser_screenshot",
        "Take a screenshot of the current page viewport. "
        "Returns the page URL, title, and image size. "
        "Use this to visually verify the current state of the browser.",
    ),

    # ── JavaScript ───────────────────────────────────────────────────────
    _decl(
        "browser_execute_js",
        "Execute JavaScript code in the current page context and return the "
        "result as a string. Use sparingly for tasks that have no other tool.",
        required=["code"],
        props={"code": _str("JavaScript expression or statements to evaluate.")},
    ),
]

# The single Tool object passed to LiveConnectConfig
BROWSER_TOOL = types.Tool(function_declarations=_DECLARATIONS)


# ─────────────────────────────────────────────────────────────────────────
#  Dispatch table  tool_name → (service_method, kwarg_map)
# ─────────────────────────────────────────────────────────────────────────
#
# kwarg_map:  mapping from Gemini arg name → BrowserService method kwarg name.
# Most are identity (name matches), listed explicitly for clarity / safety.
# Tools with no parameters just call the method with no kwargs.
#
# To protect against prompt injection / accidental exposure of internals,
# ONLY tools listed here can be invoked.  Any tool_call for an unknown name
# returns an error without touching the browser.

async def dispatch(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """
    Execute the browser tool named `tool_name` with `args` from Gemini.
    Returns a plain dict suitable for wrapping in a FunctionResponse.
    """
    logger.info("[Tools] Dispatch: %s  args=%s", tool_name, args)

    table: dict[str, Any] = {
        # lifecycle
        "browser_open":           (browser_service.open_browser,       {}),
        "browser_close":          (browser_service.close_browser,       {}),
        "browser_status":         (browser_service.browser_status,      {}),
        # navigation
        "browser_navigate":       (browser_service.navigate,            {"url": "url"}),
        "browser_back":           (browser_service.go_back,             {}),
        "browser_forward":        (browser_service.go_forward,          {}),
        "browser_reload":         (browser_service.reload,              {}),
        # inspection
        "browser_get_page_text":  (browser_service.get_page_text,       {}),
        "browser_get_page_title": (browser_service.get_page_title,      {}),
        "browser_find_elements":  (browser_service.find_elements,       {"selector": "selector"}),
        "browser_get_links":      (browser_service.get_links,           {}),
        "browser_get_form_fields":(browser_service.get_form_fields,     {}),
        # interaction
        "browser_click":          (browser_service.click,               {"selector": "selector"}),
        "browser_type":           (browser_service.type_text,           {
                                        "selector":    "selector",
                                        "text":        "text",
                                        "clear_first": "clear_first",
                                  }),
        "browser_press_key":      (browser_service.press_key,           {"key": "key"}),
        "browser_select_option":  (browser_service.select_option,       {"selector": "selector", "value": "value"}),
        "browser_scroll":         (browser_service.scroll,              {"direction": "direction", "amount": "amount"}),
        # waiting
        "browser_wait_for_element":(browser_service.wait_for_element,   {"selector": "selector", "timeout_ms": "timeout_ms"}),
        # search
        "browser_search_google":  (browser_service.search_google,       {"query": "query"}),
        # tabs
        "browser_new_tab":        (browser_service.new_tab,             {}),
        "browser_list_tabs":      (browser_service.list_tabs,           {}),
        "browser_switch_tab":     (browser_service.switch_tab,          {"index": "index"}),
        "browser_close_tab":      (browser_service.close_tab,           {"index": "index"}),
        # screenshot / js / extraction
        "browser_screenshot":              (browser_service.screenshot,                   {}),
        "browser_execute_js":              (browser_service.execute_javascript,           {"code": "code"}),
        "browser_extract_structured_data": (browser_service.extract_structured_data,      {}),
        "browser_get_clickable_elements":  (browser_service.get_clickable_elements,       {}),
    }

    if tool_name not in table:
        logger.warning("[Tools] Unknown tool requested: %s", tool_name)
        return {"ok": False, "error": f"Unknown tool: {tool_name}"}

    method, kwarg_map = table[tool_name]

    # Build kwargs: only include keys that were actually provided by Gemini
    # and are in our explicit mapping (prevents injection of unexpected args).
    kwargs: dict[str, Any] = {}
    for gemini_key, method_key in kwarg_map.items():
        if gemini_key in args:
            kwargs[method_key] = args[gemini_key]

    try:
        result = await method(**kwargs)
        logger.info("[Tools] %s completed: ok=%s", tool_name, result.get("ok"))
        return result
    except Exception as exc:
        logger.exception("[Tools] %s raised an exception", tool_name)
        return {"ok": False, "error": str(exc)}
