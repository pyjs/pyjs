from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from pyjs.javascript.transpiler import bundle
from pyjs.web.ssr import render_html


def write_page(path, entry):
    source, css = bundle(entry, include_main=True, call_main=False)
    path.with_suffix('.js').write_text(source, encoding='utf-8')
    path.with_suffix('.css').write_text(css, encoding='utf-8')
    path.write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1,interactive-widget=resizes-content">'
        f'<link rel="stylesheet" href="{path.stem}.css">' + render_html(entry()) +
        f'<script src="{path.stem}.js"></script>', encoding='utf-8')
    return path


@contextmanager
def serve_directory(path):
    server = ThreadingHTTPServer(('127.0.0.1', 0),
                                partial(SimpleHTTPRequestHandler, directory=str(path)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
