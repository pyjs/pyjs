"""A native view of the decision-tree example; no backend or storage needed."""
from pyjs.android import Activity, Bundle, Button, LinearLayout, OnClickListener, View
from pyjs.android.diagram import DiagramView
from pyjs.java import i32
from pyjs.ui.diagram import Diagram, DiagramEditor
from pyjs.ui.diagram_layout import tree_layout

from .decision_tree import decision_tree


class DiagramCommand(OnClickListener):
    def __init__(self, view: DiagramView, command: str):
        self.view = view
        self.command = command

    def onClick(self, view: View) -> None:
        editor = self.view.state
        if self.command == "Undo":
            editor.undo()
        elif self.command == "Redo":
            editor.redo()
        else:
            editor.commit(tree_layout(editor.graph))
            editor.viewport.fit(editor.graph, float(self.view.getWidth()) / self.view.density,
                                float(self.view.getHeight()) / self.view.density)
        self.view.invalidate()


class DiagramActivity(Activity):
    def onCreate(self, state: Bundle | None) -> None:
        super().onCreate(state)
        graph = tree_layout(decision_tree())
        if state is not None:
            source = state.get_string("diagram")
            if source is not None:
                graph = Diagram.model_validate_json(source)
        self.view = DiagramView(self)
        self.view.configure(DiagramEditor(graph))
        self.view.setId(i32(701))
        self.view.setBackgroundColor(-1)
        root = LinearLayout(self)
        root.setFitsSystemWindows(True)
        root.setOrientation(LinearLayout.VERTICAL)
        controls = LinearLayout(self)
        for title in ["Arrange", "Undo", "Redo"]:
            button = Button(self)
            button.setText(title)
            button.setOnClickListener(DiagramCommand(self.view, title))
            controls.addView(button)
        root.addView(controls)
        root.addView(self.view)
        self.setContentView(root)

    def onSaveInstanceState(self, state: Bundle) -> None:
        state.put_string("diagram", self.view.state.graph.model_dump_json())
        super().onSaveInstanceState(state)


def main() -> int:
    activity = DiagramActivity()
    activity.onCreate(Bundle())
    return 0


def run_example():
    import argparse
    from pathlib import Path

    from pyjs.tooling.android import AndroidSDK
    from pyjs.tooling.android_jvm import AndroidJVMApplication, AndroidJVMBuilder

    parser = argparse.ArgumentParser(description="Run the native diagram example")
    parser.add_argument("--avd", help="Use this named emulator")
    args = parser.parse_args()
    sdk = AndroidSDK()
    app = AndroidJVMApplication(Path(__file__), "pyjs_examples.components.diagram_android",
                                "org.pyjs.diagrams", "DiagramActivity", "PyJS Diagrams",
                                compile_sdk=35)
    apk = AndroidJVMBuilder(sdk).build(app, Path("build/android-diagrams"))
    device = sdk.ensure_emulator(args.avd)
    sdk.install(device, apk)
    sdk.launch(device, app.app_id, app.android_activity)


if __name__ == "__main__":
    run_example()
