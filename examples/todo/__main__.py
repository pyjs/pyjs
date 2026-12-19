import argparse
import gzip
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from wsgiref.simple_server import make_server


def serve():
    try:
        import django
    except ModuleNotFoundError as error:
        if error.name == "django":
            raise SystemExit(
                'Tasks needs Django. Install it with: python -m pip install "pyjs-examples[todo]"'
            ) from None
        raise

    from django.conf import settings
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application

    os.environ["DJANGO_SETTINGS_MODULE"] = "pyjs_examples.todo.settings"
    django.setup()
    Path(settings.DATABASES["default"]["NAME"]).parent.mkdir(parents=True, exist_ok=True)
    call_command("migrate", run_syncdb=True, interactive=False, verbosity=0)
    with TemporaryDirectory() as assets:
        settings.STATIC_ROOT = assets
        from .urls import application

        script, _ = application.build(Path(assets))
        source = script.read_bytes()
        print(f"JavaScript: {len(source):,} bytes ({len(gzip.compress(source)):,} gzipped)")
        port = int(os.environ.get("PYJS_PORT", "8000"))
        with make_server("127.0.0.1", port, get_wsgi_application()) as server:
            print(f"http://127.0.0.1:{server.server_port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the shared Tasks example.")
    parser.add_argument("--android", action="store_true", help="Build and launch on an emulator")
    if parser.parse_args().android:
        from .android_build import run_android

        run_android()
    else:
        serve()
