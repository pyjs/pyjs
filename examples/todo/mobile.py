from pyjs.java.net import CookieManager
from pyjs.server.jvm import JVMTransport

from .sync import Journal, TodoAPI, synchronize


async def sync_with_server(journal: Journal, origin: str) -> Journal:
    transport = JVMTransport(cookies=CookieManager())
    response = await transport.get(origin + "/csrf/", 5000)
    if not response.ok:
        raise ValueError("Could not start a session")
    transport.headers.append(("X-CSRFToken", response.body))
    api = TodoAPI(origin + "/api", transport=transport, timeout_ms=5000)
    return await synchronize(journal, api)
