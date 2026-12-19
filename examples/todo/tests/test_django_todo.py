import asyncio
import os
import subprocess
import sys
from contextlib import asynccontextmanager

from pyjs.tooling import stop_process
from pyjs.tooling.browser import Browser, free_port, wait_for_http


@asynccontextmanager
async def running_todo(tmp_path):
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    environment = dict(os.environ, PYJS_PORT=str(port), PYJS_TODO_DB=str(tmp_path / "todo.db"))
    server = subprocess.Popen([sys.executable, "-m", "pyjs_examples.todo"], env=environment)
    try:
        await wait_for_http(url, timeout=120)
        async with Browser() as browser:
            yield browser, url
    finally:
        stop_process(server)


async def add_task(page, title):
    await page.fill("[name=title]", title)
    await page.click("button[type=submit]")


async def synchronize(page, expected="No pending changes."):
    await page.click("[data-slot=card-action] button")
    await page.wait_for_text("[role=status]", expected)


def test_offline_completion_and_rename_survive_sync(tmp_path):
    async def run():
        async with running_todo(tmp_path) as (browser, url):
            desktop = await browser.new_page(url)
            await desktop.wait_for_text("[role=status]", "Sync to fetch tasks.")
            await add_task(desktop, "Buy milk")
            await synchronize(desktop)

            # Different origins give each client its own local storage.
            other_url = url.replace("127.0.0.1", "localhost")
            other = await browser.new_page(other_url)
            await other.wait_for_text("[role=status]", "Sync to fetch tasks.")
            await synchronize(other)
            await other.set_offline()
            await other.click("[type=checkbox]")
            await synchronize(other, "Sync failed.")
            await other.set_offline(False)

            await desktop.click("[data-slot=item-actions] button:first-child")
            await desktop.fill("[name=title]", "Buy oat milk")
            await desktop.click("button[type=submit]")
            await synchronize(desktop)

            restored = await browser.new_page(other_url)
            await restored.wait_for_text("[role=status]", "1 change waiting to sync")
            await synchronize(restored)
            # Retry the original batch as if the first response was lost.
            await synchronize(other)
            await synchronize(desktop)
            for page in (desktop, restored):
                assert await page.evaluate(
                    "JSON.parse(localStorage.getItem('todo-journal')).history.length"
                ) == 3
                await page.wait_for_count("[type=checkbox]", 1)
                assert await page.evaluate("document.querySelector('[type=checkbox]').checked")
                assert await page.text("[data-slot=item-title]") == "Buy oat milk"
                assert not page.exceptions

    asyncio.run(run())


def test_back_keeps_edits_from_a_later_visit(tmp_path):
    async def run():
        async with running_todo(tmp_path) as (browser, url):
            page = await browser.new_page(url)
            await page.wait_for_text("[role=status]", "Sync to fetch tasks.")
            await add_task(page, "first")
            await page.navigate("about:blank")
            await page.navigate(url)
            await page.wait_for_text("[role=status]", "1 change waiting")
            await add_task(page, "second")
            await page.evaluate("window.secondVisit = true; history.go(-2)")
            await page.wait_for(
                "!window.secondVisit && document.querySelector('[data-slot=item-title]') !== null",
                "the first visit to return",
            )
            assert await page.texts("[data-slot=item-title]") == ["first", "second"]
            await add_task(page, "third")
            await page.navigate(url + "?reload")
            await page.wait_for_text("[role=status]", "3 changes waiting")
            await synchronize(page)
            assert await page.texts("[data-slot=item-title]") == ["first", "second", "third"]
            assert not page.exceptions

    asyncio.run(run())


def test_late_sync_cannot_overwrite_restored_edits(tmp_path):
    async def run():
        async with running_todo(tmp_path) as (browser, url):
            page = await browser.new_page(url)
            await page.wait_for_text("[role=status]", "Sync to fetch tasks.")
            await add_task(page, "first")
            await page.evaluate("""
                const send = window.fetch;
                window.fetch = async (...args) => {
                    const response = await send(...args);
                    window.fetch = send;
                    await new Promise(resolve => { window.release = resolve; });
                    return response;
                };
                true
            """)
            await page.click("[data-slot=card-action] button")
            await page.wait_for("!!window.release", "Django to accept the first edit")
            # Browsers may evict pages with pending requests instead of caching them.
            await page.evaluate("""
                dispatchEvent(new PageTransitionEvent("pagehide", {persisted: true}));
                dispatchEvent(new PageTransitionEvent("pageshow", {persisted: true}));
            """)
            await add_task(page, "second")
            await page.evaluate("window.release()")
            await page.wait_for_frames()
            assert await page.text("[role=status]") == "2 changes waiting to sync"
            await page.navigate(url + "?reload")
            await page.wait_for_text("[role=status]", "2 changes waiting")
            await synchronize(page)
            assert await page.texts("[data-slot=item-title]") == ["first", "second"]
            assert not page.exceptions

    asyncio.run(run())
