import asyncio
from playwright.async_api import async_playwright


async def main():
    print("Starting Playwright...")

    async with async_playwright() as p:
        print("Launching Chromium...")

        browser = await p.chromium.launch(headless=False)

        print("Chromium launched!")

        page = await browser.new_page()

        print("Opening YouTube...")
        await page.goto("https://www.youtube.com", wait_until="domcontentloaded")

        print("Page title:", await page.title())
        print("Current URL:", page.url)

        await asyncio.sleep(5)

        await browser.close()

        print("Browser closed.")


if __name__ == "__main__":
    asyncio.run(main())