import asyncio
import os
import subprocess
import sys

from pyjs.tooling import stop_process
from pyjs.tooling.browser import Browser, free_port, wait_for_http


async def synchronize(page, expected="No pending changes."):
    await page.click("[data-slot=card-action] button")
    await page.wait_for_text("[role=status]", expected)


def test_offline_completion_and_rename_survive_sync(tmp_path):
    async def run():
        port = free_port()
        url = f"http://127.0.0.1:{port}/"
        environment = dict(os.environ, PYJS_PORT=str(port), PYJS_TODO_DB=str(tmp_path / "todo.db"))
        server = subprocess.Popen([sys.executable, "-m", "pyjs_examples.todo"], env=environment)
        try:
            await wait_for_http(url, timeout=120)
            async with Browser() as browser:
                desktop = await browser.new_page(url)
                await desktop.wait_for_text("[role=status]", "Sync to fetch tasks.")
                await desktop.fill("[name=title]", "Buy milk")
                await desktop.click("button[type=submit]")
                await synchronize(desktop)

                # Different origins give each client its own local storage.
                other_url = f"http://localhost:{port}/"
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
        finally:
            stop_process(server)

    asyncio.run(run())
