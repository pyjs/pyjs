import asyncio
import base64
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

CHROME_STDERR_TAIL_LINES = 40
PAGE_CONNECT_ATTEMPTS = 3
PAGE_CONNECT_RETRY_DELAY = 0.1


class BrowserLaunchError(RuntimeError):
    def __init__(
        self,
        reason: str,
        executable: str,
        arguments: Sequence[str],
        exit_code: int | None,
        devtools_url: str,
        stderr: str,
    ):
        self.reason = reason
        self.executable = executable
        self.arguments = tuple(arguments)
        self.exit_code = exit_code
        self.devtools_url = devtools_url
        self.stderr = stderr
        details = [
            f"Chrome failed to start: {reason}",
            f"executable: {executable}",
            f"arguments: {shlex.join(arguments[1:])}",
            f"exit code: {exit_code if exit_code is not None else 'still running'}",
            f"DevTools endpoint: {devtools_url}",
        ]
        if stderr:
            details.extend(("Chrome stderr:", stderr))
        super().__init__("\n".join(details))


def browser_executable() -> str:
    from sdkmgr import Manager, SDKError

    try:
        browser = Manager(interactive=False).find_browser()
    except SDKError as error:
        raise RuntimeError(str(error)) from error
    if browser is not None:
        return str(browser.executable())
    raise RuntimeError(
        "Chrome or Chromium was not found. Run sdkmgr browser install, "
        "or set CHROME_BIN to its executable."
    )


def free_port() -> int:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def request(url: str, method: str = "GET") -> bytes:
    with urlopen(Request(url, method=method), timeout=2) as response:
        return response.read()


def request_json(url: str, method: str = "GET") -> dict[str, Any]:
    return json.loads(request(url, method))


async def wait_for_http(url: str, timeout: float = 15) -> None:
    """Poll without blocking the event loop, allowing longer probes after timeouts.

    Cancellation joins the current probe and can wait for its socket timeout.
    Socket timeouts do not bound DNS, redirects or trickling response headers.
    """
    deadline = time.monotonic() + timeout
    stopped = threading.Event()
    waiting = asyncio.create_task(asyncio.to_thread(
        _wait_for_http, url, deadline, stopped,
    ))
    cancelled = None
    while not waiting.done():
        try:
            # Cancellation cannot stop urllib's worker. Join it before browser
            # cleanup, including when the caller cancels more than once.
            await asyncio.wait((waiting,))
        except asyncio.CancelledError as error:
            cancelled = error
            stopped.set()
    try:
        waiting.result()
    except BaseException as error:
        if cancelled is not None:
            raise cancelled from error
        raise
    if cancelled is not None:
        raise cancelled


def _wait_for_http(url: str, deadline: float, stopped: threading.Event) -> None:
    last_error = None
    probe_timeout = 0.5
    while not stopped.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            with urlopen(url, timeout=min(probe_timeout, remaining)) as response:
                if response.status < 400:
                    return
        except (OSError, URLError) as error:
            last_error = error
            if isinstance(error, HTTPError):
                error.close()
            if isinstance(error, TimeoutError) or (
                    isinstance(error, URLError) and isinstance(error.reason, TimeoutError)):
                probe_timeout *= 2
        stopped.wait(max(0, min(0.1, deadline - time.monotonic())))
    if not stopped.is_set():
        raise TimeoutError(f"Timed out waiting for {url}") from last_error


class CDPSession:
    def __init__(self, connection: ClientConnection):
        self.connection = connection
        self.next_id = 1
        self.pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.listeners: dict[str, list[Callable[[dict[str, Any]], None]]] = {}
        self.reader = asyncio.create_task(self._read_messages())

    @classmethod
    async def open(cls, url: str) -> CDPSession:
        return cls(await connect(url, max_size=None, open_timeout=5))

    async def _read_messages(self) -> None:
        try:
            async for raw_message in self.connection:
                message = json.loads(raw_message)
                message_id = message.get("id")
                if isinstance(message_id, int):
                    future = self.pending.pop(message_id, None)
                    if future is None:
                        continue
                    if error := message.get("error"):
                        future.set_exception(RuntimeError(error.get("message", str(error))))
                    else:
                        future.set_result(message.get("result", {}))
                    continue
                for listener in self.listeners.get(message.get("method", ""), ()):
                    listener(message.get("params", {}))
        except ConnectionClosed:
            pass
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError("Chrome DevTools connection closed"))
            self.pending.clear()

    async def send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        message_id = self.next_id
        self.next_id += 1
        future = asyncio.get_running_loop().create_future()
        self.pending[message_id] = future
        await self.connection.send(
            json.dumps({"id": message_id, "method": method, "params": params or {}})
        )
        return await future

    def listen(self, method: str, callback: Callable[[dict[str, Any]], None]) -> None:
        self.listeners.setdefault(method, []).append(callback)

    def unlisten(self, method: str, callback: Callable[[dict[str, Any]], None]) -> None:
        callbacks = self.listeners.get(method)
        if callbacks is not None and callback in callbacks:
            callbacks.remove(callback)

    async def close(self) -> None:
        await self.connection.close()
        await self.reader


class BrowserPage:
    def __init__(self, session: CDPSession, target_id: str = ""):
        self.session = session
        self.target_id = target_id
        self.exceptions: list[str] = []
        self.console: list[dict[str, Any]] = []
        session.listen("Runtime.exceptionThrown", self._record_exception)
        session.listen("Runtime.consoleAPICalled", self._record_console)

    async def initialize(self) -> None:
        await self.session.send("Page.enable")
        await self.session.send("Runtime.enable")
        await self._runtime_evaluate(
            {"expression": "true", "returnByValue": True},
        )

    async def _runtime_evaluate(
        self,
        params: dict[str, Any],
        *,
        timeout: float = 15,
    ) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            try:
                return await self.session.send("Runtime.evaluate", params)
            except RuntimeError as error:
                if "Cannot find default execution context" not in str(error):
                    raise
                if asyncio.get_running_loop().time() >= deadline:
                    raise TimeoutError(
                        "Timed out waiting for the page execution context"
                    ) from error
                await asyncio.sleep(0.05)

    def _record_exception(self, params: dict[str, Any]) -> None:
        detail = params.get("exceptionDetails", {})
        exception = detail.get("exception", {})
        self.exceptions.append(
            exception.get("description") or detail.get("text") or "Unknown error"
        )

    def _record_console(self, params: dict[str, Any]) -> None:
        values = []
        for argument in params.get("args", []):
            values.append(argument.get("value", argument.get("description", "")))
        self.console.append({"level": params.get("type", "log"), "values": values})

    async def evaluate(self, expression: str, *, user_gesture: bool = False) -> Any:
        result = await self._runtime_evaluate(
            {
                "expression": expression,
                "awaitPromise": True,
                "returnByValue": True,
                "userGesture": user_gesture,
            },
        )
        if detail := result.get("exceptionDetails"):
            exception = detail.get("exception", {})
            raise RuntimeError(exception.get("description") or detail.get("text") or expression)
        return result.get("result", {}).get("value")

    async def evaluate_json(self, expression: str) -> Any:
        value = await self.evaluate(f"JSON.stringify({expression})")
        return json.loads(value) if value is not None else None

    async def wait_for(
        self,
        expression: str,
        description: str,
        *,
        timeout: float = 15,
        interval: float = 0.1,
    ) -> None:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if await self.evaluate(expression):
                return
            await asyncio.sleep(interval)
        raise TimeoutError(f"Timed out waiting for {description}")

    async def wait_for_selector(
        self,
        selector: str,
        description: str | None = None,
        *,
        timeout: float = 15,
    ) -> None:
        await self.wait_for(
            f"document.querySelector({json.dumps(selector)}) !== null",
            description or f"selector {selector!r}",
            timeout=timeout,
        )

    async def wait_for_attribute(
        self,
        selector: str,
        name: str,
        value: str,
        description: str | None = None,
        *,
        timeout: float = 15,
    ) -> None:
        await self.wait_for(
            f"document.querySelector({json.dumps(selector)})"
            f"?.getAttribute({json.dumps(name)}) === {json.dumps(value)}",
            description or f"{selector!r} attribute {name!r} to equal {value!r}",
            timeout=timeout,
        )

    async def wait_for_count(
        self,
        selector: str,
        count: int,
        description: str | None = None,
        *,
        timeout: float = 15,
    ) -> None:
        await self.wait_for(
            f"document.querySelectorAll({json.dumps(selector)}).length === {count}",
            description or f"{count} matches for selector {selector!r}",
            timeout=timeout,
        )

    async def wait_for_text(
        self,
        selector: str,
        text: str,
        description: str | None = None,
        *,
        timeout: float = 15,
    ) -> None:
        await self.wait_for(
            f"document.querySelector({json.dumps(selector)})"
            f"?.textContent.includes({json.dumps(text)})",
            description or f"{selector!r} to contain {text!r}",
            timeout=timeout,
        )

    async def click(self, selector: str) -> None:
        selector_source = json.dumps(selector)
        await self.evaluate(
            f"""(() => {{
                const element = document.querySelector({selector_source});
                if (!element) throw new Error('Could not find selector: ' + {selector_source});
                element.click();
            }})()""",
            user_gesture=True,
        )

    async def pointer_position(self, selector: str) -> dict[str, float]:
        """Scroll into view and locate an uncovered point for real mouse/touch input."""
        source = json.dumps(selector)
        await self.evaluate(f"document.querySelector({source}).scrollIntoView({{block:'center'}})")
        await self.wait_for_frames()
        return await self.evaluate(f"""(() => {{
            const element = document.querySelector({source});
            const bounds = element.getBoundingClientRect();
            const viewport = visualViewport;
            let left = Math.max(bounds.left, viewport.offsetLeft);
            let right = Math.min(bounds.right, viewport.offsetLeft + viewport.width);
            let top = Math.max(bounds.top, viewport.offsetTop);
            let bottom = Math.min(bounds.bottom, viewport.offsetTop + viewport.height);
            // Top-layer elements escape their ancestors' overflow clipping.
            for (let node = element; node.parentElement; node = node.parentElement) {{
                if (node.matches(':popover-open, :modal')) break;
                const parent = node.parentElement;
                const rect = parent.getBoundingClientRect();
                const style = getComputedStyle(parent);
                if (style.overflowX !== 'visible') {{
                    left = Math.max(left, rect.left + parent.clientLeft);
                    right = Math.min(right, rect.left + parent.clientLeft + parent.clientWidth);
                }}
                if (style.overflowY !== 'visible') {{
                    top = Math.max(top, rect.top + parent.clientTop);
                    bottom = Math.min(bottom, rect.top + parent.clientTop + parent.clientHeight);
                }}
            }}
            if (right <= left || bottom <= top)
                throw new Error('Pointer target is clipped: ' + {source});
            const x = (left + right) / 2, y = (top + bottom) / 2;
            const hit = document.elementFromPoint(x, y);
            if (!hit || !element.contains(hit))
                throw new Error('Pointer target is covered: ' + {source});
            return {{x, y}};
        }})()""")

    async def pointer_click(self, selector: str) -> None:
        """Send a mouse click to a visible, uncovered part of the element."""
        point = await self.pointer_position(selector)
        for kind in ("mousePressed", "mouseReleased"):
            await self.session.send("Input.dispatchMouseEvent", {
                "type": kind, **point, "button": "left", "clickCount": 1,
            })

    async def drag(
        self,
        source: str,
        target: str,
        *,
        target_x_ratio: float = 0.5,
        target_y_ratio: float = 0.5,
        steps: int = 12,
    ) -> None:
        if steps < 1:
            raise ValueError("steps must be at least 1")
        if not 0 <= target_x_ratio <= 1 or not 0 <= target_y_ratio <= 1:
            raise ValueError("target ratios must be between 0 and 1")

        source_bounds = await self._selector_bounds(source)
        target_bounds = await self._selector_bounds(target)
        source_x = source_bounds["x"] + source_bounds["width"] / 2
        source_y = source_bounds["y"] + source_bounds["height"] / 2
        target_x = target_bounds["x"] + target_bounds["width"] * target_x_ratio
        target_y = target_bounds["y"] + target_bounds["height"] * target_y_ratio

        drag_intercepted = asyncio.get_running_loop().create_future()

        def capture_drag(params: dict[str, Any]) -> None:
            if not drag_intercepted.done():
                drag_intercepted.set_result(params["data"])

        self.session.listen("Input.dragIntercepted", capture_drag)
        await self.session.send("Input.setInterceptDrags", {"enabled": True})
        try:
            try:
                await self.session.send(
                    "Input.dispatchMouseEvent",
                    {"type": "mouseMoved", "x": source_x, "y": source_y},
                )
                await self.session.send(
                    "Input.dispatchMouseEvent",
                    {
                        "type": "mousePressed",
                        "x": source_x,
                        "y": source_y,
                        "button": "left",
                        "buttons": 1,
                        "clickCount": 1,
                    },
                )
                for step in range(1, steps + 1):
                    progress = step / steps
                    await self.session.send(
                        "Input.dispatchMouseEvent",
                        {
                            "type": "mouseMoved",
                            "x": source_x + (target_x - source_x) * progress,
                            "y": source_y + (target_y - source_y) * progress,
                            "button": "left",
                            "buttons": 1,
                        },
                    )
                drag_data = await asyncio.wait_for(drag_intercepted, 2)
            finally:
                await self.session.send("Input.setInterceptDrags", {"enabled": False})
                self.session.unlisten("Input.dragIntercepted", capture_drag)

            for event_type in ("dragEnter", "dragOver", "drop"):
                await self.session.send(
                    "Input.dispatchDragEvent",
                    {"type": event_type, "x": target_x, "y": target_y, "data": drag_data},
                )
        finally:
            await self.session.send(
                "Input.dispatchMouseEvent",
                {
                    "type": "mouseReleased",
                    "x": target_x,
                    "y": target_y,
                    "button": "left",
                    "buttons": 0,
                    "clickCount": 1,
                },
            )

    async def _selector_bounds(self, selector: str) -> dict[str, float]:
        bounds = await self.evaluate_json(
            f"""(() => {{
                const element = document.querySelector({json.dumps(selector)});
                if (!element) throw new Error('Could not find selector: ' + {json.dumps(selector)});
                const bounds = element.getBoundingClientRect();
                return {{x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height}};
            }})()"""
        )
        if not bounds or bounds["width"] <= 0 or bounds["height"] <= 0:
            raise RuntimeError(f"Selector {selector!r} has no visible geometry")
        return bounds

    async def press(self, key: str, *, ctrl: bool = False, shift: bool = False,
                    alt: bool = False, meta: bool = False) -> None:
        """Press and release a key at the current focus, with optional modifiers."""
        special = {"Escape": 27, "Enter": 13, "Tab": 9, "Backspace": 8,
                   "Delete": 46, "ArrowLeft": 37, "ArrowUp": 38,
                   "ArrowRight": 39, "ArrowDown": 40, "Home": 36, "End": 35,
                   "PageUp": 33, "PageDown": 34, "Space": 32}
        text = ""
        if key in special:
            code, virtual = key, special[key]
            if key == "Space":
                key = text = " "
            elif key == "Enter":
                text = "\r"
        elif len(key) == 1 and key.isascii() and key.isalpha():
            code, virtual = "Key" + key.upper(), ord(key.upper())
            shift = shift or key.isupper()
            text = key = key.upper() if shift else key.lower()
        elif len(key) == 1 and key in "0123456789" and not shift:
            code, virtual, text = "Digit" + key, ord(key), key
        else:
            raise ValueError(f"Unsupported browser key: {key!r}")
        modifiers = int(alt) | (int(ctrl) << 1) | (int(meta) << 2) | (int(shift) << 3)
        event = {"key": key, "code": code, "windowsVirtualKeyCode": virtual,
                 "modifiers": modifiers}
        if text and not (ctrl or meta or alt):
            await self.session.send("Input.dispatchKeyEvent", {**event, "type": "keyDown", "text": text})
        else:
            await self.session.send("Input.dispatchKeyEvent", {**event, "type": "rawKeyDown"})
        await self.session.send("Input.dispatchKeyEvent", {**event, "type": "keyUp"})

    async def insert_text(self, text: str) -> None:
        """Insert text at the browser's current selection."""
        await self.session.send("Input.insertText", {"text": text})

    async def fill(self, selector: str, value: str) -> None:
        selector_source = json.dumps(selector)
        await self.evaluate(
            f"""(() => {{
                const element = document.querySelector({selector_source});
                if (!element) throw new Error('Could not find selector: ' + {selector_source});
                element.value = {json.dumps(value)};
                element.dispatchEvent(new Event('input', {{bubbles: true}}));
                element.dispatchEvent(new Event('change', {{bubbles: true}}));
            }})()"""
        )

    async def submit(self, selector: str) -> None:
        selector_source = json.dumps(selector)
        await self.evaluate(
            f"""(() => {{
                const element = document.querySelector({selector_source});
                if (!element) throw new Error('Could not find selector: ' + {selector_source});
                const form = element.closest('form');
                if (!form) throw new Error('Selector is not inside a form: ' + {selector_source});
                form.requestSubmit();
            }})()"""
        )

    async def attribute(self, selector: str, name: str) -> str | None:
        selector_source = json.dumps(selector)
        return await self.evaluate(
            f"""(() => {{
                const element = document.querySelector({selector_source});
                if (!element) throw new Error('Could not find selector: ' + {selector_source});
                return element.getAttribute({json.dumps(name)});
            }})()"""
        )

    async def attributes(self, selector: str, name: str) -> list[str | None]:
        return await self.evaluate_json(
            f"Array.from(document.querySelectorAll({json.dumps(selector)}))"
            f".map((element) => element.getAttribute({json.dumps(name)}))"
        )

    async def text(self, selector: str) -> str:
        selector_source = json.dumps(selector)
        return await self.evaluate(
            f"""(() => {{
                const element = document.querySelector({selector_source});
                if (!element) throw new Error('Could not find selector: ' + {selector_source});
                return element.textContent || '';
            }})()"""
        )

    async def texts(self, selector: str) -> list[str]:
        return await self.evaluate_json(
            f"Array.from(document.querySelectorAll({json.dumps(selector)}))"
            ".map((element) => element.textContent || '')"
        )

    async def navigate(self, url: str, *, timeout: float = 15) -> None:
        await self.session.send("Page.navigate", {"url": url})
        await self.wait_for("document.readyState === 'complete'", url, timeout=timeout)

    async def bring_to_front(self) -> None:
        await self.session.send("Page.bringToFront")

    async def set_viewport(
        self,
        width: int,
        height: int,
        *,
        scale: float = 1,
        mobile: bool = False,
    ) -> None:
        await self.session.send(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": width,
                "height": height,
                "deviceScaleFactor": scale,
                "mobile": mobile,
            },
        )

    async def set_color_scheme(self, color_scheme: str) -> None:
        await self.session.send(
            "Emulation.setEmulatedMedia",
            {
                "features": [
                    {"name": "prefers-color-scheme", "value": color_scheme},
                ]
            },
        )

    async def set_offline(self, offline: bool = True) -> None:
        await self.session.send("Network.enable")
        await self.session.send(
            "Network.emulateNetworkConditions",
            {
                "offline": offline,
                "latency": 0,
                "downloadThroughput": -1,
                "uploadThroughput": -1,
                "connectionType": "none" if offline else "wifi",
            },
        )

    async def clear_viewport(self) -> None:
        await self.session.send("Emulation.clearDeviceMetricsOverride")

    async def grant_permissions(self, origin: str, permissions: list[str]) -> None:
        await self.session.send(
            "Browser.grantPermissions",
            {"origin": origin, "permissions": permissions},
        )

    async def wait_for_frames(self, count: int = 2) -> None:
        if count <= 0:
            return
        await self.evaluate(
            f"""new Promise((resolve) => {{
                let remaining = {count};
                const next = () => {{
                    remaining -= 1;
                    if (remaining <= 0) resolve(true);
                    else requestAnimationFrame(next);
                }};
                requestAnimationFrame(next);
            }})"""
        )

    async def settle(self, timeout: float = 2) -> None:
        milliseconds = round(timeout * 1000)
        await self.evaluate(
            f"""(async () => {{
                if (document.fonts) await document.fonts.ready;
                const images = Array.from(document.images).filter((image) => !image.complete);
                await Promise.all(images.map((image) => new Promise((resolve) => {{
                    image.addEventListener('load', resolve, {{once: true}});
                    image.addEventListener('error', resolve, {{once: true}});
                }})));
                const animations = document.getAnimations().filter((animation) => {{
                    const timing = animation.effect?.getTiming();
                    return timing && timing.iterations !== Infinity;
                }});
                await Promise.race([
                    Promise.all(animations.map((animation) => animation.finished.catch(() => null))),
                    new Promise((resolve) => setTimeout(resolve, {milliseconds})),
                ]);
                await new Promise((resolve) =>
                    requestAnimationFrame(() => requestAnimationFrame(resolve)));
                return true;
            }})()"""
        )

    async def selector_clip(self, selector: str) -> dict[str, float]:
        clip = await self.evaluate_json(
            f"""(() => {{
                const element = document.querySelector({json.dumps(selector)});
                if (!element) throw new Error('Could not find selector: ' + {json.dumps(selector)});
                const bounds = element.getBoundingClientRect();
                return {{
                    x: window.scrollX + bounds.left,
                    y: window.scrollY + bounds.top,
                    width: bounds.width,
                    height: bounds.height,
                    scale: 1,
                }};
            }})()"""
        )
        if not clip or clip["width"] <= 0 or clip["height"] <= 0:
            raise RuntimeError(f"Selector {selector!r} has no visible geometry")
        return clip

    async def screenshot(
        self,
        path: Path,
        *,
        selector: str | None = None,
        clip: dict[str, float] | None = None,
        full_page: bool = False,
    ) -> Path:
        if selector is not None and clip is not None:
            raise ValueError("selector and clip cannot be used together")
        params: dict[str, Any] = {
            "format": "png",
            "captureBeyondViewport": full_page or selector is not None or clip is not None,
        }
        if selector is not None:
            params["clip"] = await self.selector_clip(selector)
        elif clip is not None:
            params["clip"] = clip
        result = await self.session.send("Page.captureScreenshot", params)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(result["data"]))
        return path

    async def screenshot_data_url(self, clip: dict[str, float]) -> str:
        result = await self.session.send(
            "Page.captureScreenshot",
            {
                "format": "png",
                "captureBeyondViewport": True,
                "clip": clip,
            },
        )
        return "data:image/png;base64," + result["data"]

    async def inspect(self) -> dict[str, Any]:
        state = await self.evaluate_json(
            """(() => {
                const describe = (element) => {
                    const bounds = element.getBoundingClientRect();
                    return {
                        tag: element.tagName.toLowerCase(),
                        id: element.id || '',
                        testId: element.getAttribute('data-testid') || '',
                        role: element.getAttribute('role') || '',
                        label: element.getAttribute('aria-label') || '',
                        text: (element.innerText || element.value || '').trim().slice(0, 500),
                        disabled: Boolean(element.disabled),
                        bounds: {
                            x: bounds.x,
                            y: bounds.y,
                            width: bounds.width,
                            height: bounds.height,
                        },
                    };
                };
                return {
                    url: location.href,
                    title: document.title,
                    viewport: {width: innerWidth, height: innerHeight},
                    document: {
                        width: document.documentElement.scrollWidth,
                        height: document.documentElement.scrollHeight,
                    },
                    colorScheme: matchMedia('(prefers-color-scheme: dark)').matches
                        ? 'dark'
                        : 'light',
                    visibleText: (document.body?.innerText || '').trim().slice(0, 20000),
                    elements: Array.from(document.querySelectorAll(
                        'a, button, input, select, textarea, [role], [data-testid]'
                    )).slice(0, 500).map(describe),
                };
            })()"""
        )
        state["exceptions"] = self.exceptions
        state["console"] = self.console
        return state


class Browser:
    def __init__(
        self,
        *,
        executable: str | None = None,
        headless: bool = True,
        webgpu: bool = False,
        hide_scrollbars: bool = True,
        extra_arguments: Sequence[str] = (),
    ):
        self.executable = executable or browser_executable()
        self.headless = headless
        self.webgpu = webgpu
        self.hide_scrollbars = hide_scrollbars
        try:
            environment_arguments = shlex.split(
                os.environ.get("PYJS_CHROME_ARGS", "")
            )
        except ValueError as error:
            raise RuntimeError(f"Invalid PYJS_CHROME_ARGS: {error}") from error
        self.extra_arguments = (*environment_arguments, *extra_arguments)
        self.debug_port = free_port()
        self.profile: Path | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self.pages: list[BrowserPage] = []
        self.launch_arguments: list[str] = []
        self.stderr_path: Path | None = None

    @property
    def devtools_url(self) -> str:
        return f"http://127.0.0.1:{self.debug_port}/json/version"

    def _launch_arguments(self, profile: Path) -> list[str]:
        arguments = [self.executable]
        if self.headless:
            arguments.append("--headless=new")
            if self.webgpu and sys.platform.startswith("linux"):
                arguments.extend(
                    [
                        "--enable-features=Vulkan",
                        "--use-angle=swiftshader",
                        "--use-vulkan=swiftshader",
                        "--use-webgpu-adapter=swiftshader",
                        "--disable-vulkan-surface",
                        "--enable-unsafe-webgpu",
                    ]
                )
        arguments.extend(
            [
                f"--remote-debugging-port={self.debug_port}",
                f"--user-data-dir={profile}",
            ]
        )
        if self.hide_scrollbars:
            arguments.append("--hide-scrollbars")
        arguments.extend(self.extra_arguments)
        arguments.append("about:blank")
        return arguments

    async def __aenter__(self) -> Browser:
        self.profile = Path(tempfile.mkdtemp(prefix="pyjs-browser-"))
        await self._start()
        return self

    async def _start(self) -> None:
        if self.profile is None:
            raise RuntimeError("Browser has no active profile")
        self.stderr_path = self.profile / "chrome-stderr.log"
        self.launch_arguments = self._launch_arguments(self.profile)
        try:
            with self.stderr_path.open("wb") as stderr:
                self.process = subprocess.Popen(
                    self.launch_arguments,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr,
                )
            await self._wait_for_startup()
        except asyncio.CancelledError:
            await self.close()
            raise
        except Exception as error:
            process = self.process
            exit_code = process.poll() if process is not None else None
            self._close_process()
            launch_error = BrowserLaunchError(
                str(error),
                self.executable,
                self.launch_arguments,
                exit_code,
                self.devtools_url,
                self._stderr_tail(),
            )
            await self.close()
            raise launch_error from error
        except BaseException:
            await self.close()
            raise

    async def restart(self) -> None:
        """Gracefully restart Chrome, preserving its owned temporary profile.

        Open pages and their DevTools sessions are closed; create new pages
        afterward. Context exit still removes the profile. This is a process
        restart, not a simulated crash or a page reload.
        """
        if self.profile is None:
            raise RuntimeError("Enter the browser context before restarting")
        try:
            await self._close_browser()
            await self._stop()
            await self._start()
        except BaseException:
            self._close_process()
            await self.close()
            raise

    async def _close_browser(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            version = request_json(self.devtools_url)
            async with asyncio.timeout(5):
                session = await CDPSession.open(version["webSocketDebuggerUrl"])
                try:
                    try:
                        await session.send("Browser.close")
                    except ConnectionError, ConnectionClosed:
                        # Chrome can close DevTools before acknowledging shutdown.
                        pass
                finally:
                    await session.close()
            process.wait(timeout=5)

    async def _wait_for_startup(self) -> None:
        waiting = asyncio.create_task(wait_for_http(self.devtools_url, timeout=30))
        try:
            while not waiting.done():
                if self.process is not None and self.process.poll() is not None:
                    raise RuntimeError("Chrome exited before opening DevTools")
                await asyncio.sleep(0.05)
            await waiting
        finally:
            if not waiting.done():
                waiting.cancel()
                try:
                    await waiting
                except asyncio.CancelledError:
                    pass

    def _stderr_tail(self) -> str:
        if self.stderr_path is None:
            return ""
        try:
            lines = self.stderr_path.read_text(
                encoding="utf-8",
                errors="replace",
            ).splitlines()
        except OSError:
            return ""
        return "\n".join(lines[-CHROME_STDERR_TAIL_LINES:])

    async def new_page(self, url: str = "about:blank") -> BrowserPage:
        for attempt in range(PAGE_CONNECT_ATTEMPTS):
            target = request_json(
                f"http://127.0.0.1:{self.debug_port}/json/new?{quote(url, safe='')}",
                method="PUT",
            )
            session = None
            try:
                session = await CDPSession.open(target["webSocketDebuggerUrl"])
                page = BrowserPage(session, target["id"])
                await page.initialize()
            except Exception:
                if session is not None:
                    await session.close()
                try:
                    await asyncio.to_thread(
                        request,
                        f"http://127.0.0.1:{self.debug_port}/json/close/"
                        f"{target['id']}",
                    )
                except OSError, URLError:
                    pass
                if attempt + 1 == PAGE_CONNECT_ATTEMPTS:
                    raise
                await asyncio.sleep(PAGE_CONNECT_RETRY_DELAY * (attempt + 1))
            else:
                self.pages.append(page)
                return page
        raise AssertionError("unreachable")

    async def close_page(self, page: BrowserPage) -> None:
        if page not in self.pages:
            return
        await asyncio.to_thread(
            request,
            f"http://127.0.0.1:{self.debug_port}/json/close/{page.target_id}",
        )
        await page.session.close()
        self.pages.remove(page)

    async def _stop(self) -> None:
        pages, self.pages = self.pages, []
        self._close_process()
        await asyncio.gather(
            *(page.session.close() for page in pages),
            return_exceptions=True,
        )

    async def close(self) -> None:
        try:
            try:
                # SIGTERM can leave a network child recreating profile files.
                await self._close_browser()
            except Exception:
                pass
        finally:
            try:
                await self._stop()
            finally:
                if self.profile is not None:
                    shutil.rmtree(self.profile, ignore_errors=True)
                self.profile = None
                self.stderr_path = None

    def _close_process(self) -> None:
        process = self.process
        self.process = None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        await self.close()
