import os
from pathlib import Path

from pyjs.tooling.android import AndroidSDK
from pyjs.tooling.android_jvm import AndroidJVMApplication, AndroidJVMBuilder


def application() -> AndroidJVMApplication:
    source = Path(__file__).with_name("android.py")
    return AndroidJVMApplication(
        source, "pyjs_examples.todo.android", "org.pyjs.todo", "TodoActivity", "Tasks",
        compile_sdk=35, min_sdk=24,
        permissions=("android.permission.INTERNET",),
        resources=(source.with_name("res"),),
        network_security_config="@xml/network_security_config",
    )


def run_android() -> None:
    sdk = AndroidSDK()
    app = application()
    package = AndroidJVMBuilder(sdk).build(app, Path("build/android-todo"))
    device = sdk.ensure_emulator(os.environ.get("PYJS_ANDROID_AVD"))
    sdk.install(device, package)
    sdk.launch(device, app.app_id, app.android_activity)
