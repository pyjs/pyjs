import pytest
from pyjs.android import Context, View
from pyjs.android.diagram import DiagramView
from pyjs.android.motion import (
    MotionEvent,
    PointerCoords,
    PointerProperties,
    obtain_motion_event,
    obtain_pointer_event,
    uptime_millis,
)
from pyjs.android.testing import (
    NoMatchingViewException,
    ViewAssertion,
    by_id,
    by_text,
    launch,
    recreate,
)
from pyjs.java import JVMArray, f32, i32
from pyjs.ui.diagram import DiagramEditor
from pyjs_examples.components.diagram_android import DiagramActivity

pytestmark = pytest.mark.pyjs_android_jvm


def touch(view: DiagramView, action: i32, x: float, y: float, down: int, elapsed: int) -> bool:
    event = obtain_motion_event(down, down + elapsed, action, f32(x * view.density),
                                f32(y * view.density), 0)
    try:
        return view.dispatchTouchEvent(event)
    finally:
        event.recycle()


class MoveDecision(ViewAssertion):
    def check(self, view: View | None, error: NoMatchingViewException | None) -> None:
        assert error is None and isinstance(view, DiagramView)
        node = view.state.graph.nodes[0]
        x, y = node.x + node.width / 2.0, node.y + node.height / 2.0
        down = uptime_millis()
        assert touch(view, MotionEvent.ACTION_DOWN, x, y, down, 0)
        assert touch(view, MotionEvent.ACTION_MOVE, x + 40.0, y, down, 40)
        assert touch(view, MotionEvent.ACTION_UP, x + 40.0, y, down, 80)
        assert abs(view.state.graph.nodes[0].x - node.x - 40.0) < 0.01
        assert len(view.state.undo_stack) == 1
        assert not view.tracking and not view.state.active


class RebindingCanvas(DiagramView):
    def before_interaction(self) -> None:
        self.configure(DiagramEditor(self.state.graph))


class RebindOnDown(ViewAssertion):
    def check(self, view: View | None, error: NoMatchingViewException | None) -> None:
        assert error is None and isinstance(view, DiagramView)
        canvas = RebindingCanvas(view.getContext())
        previous = DiagramEditor(view.state.graph)
        canvas.configure(previous)
        MoveDecision().check(canvas, None)
        assert canvas.state is not previous
        assert not previous.active and not previous.undo_stack


class SelectionCanvas(DiagramView):
    def __init__(self, context: Context):
        super().__init__(context)
        self.notifications = 0

    def selection_changed(self) -> None:
        self.notifications += 1


class SelectThenDrag(ViewAssertion):
    def check(self, view: View | None, error: NoMatchingViewException | None) -> None:
        assert error is None and isinstance(view, DiagramView)
        canvas = SelectionCanvas(view.getContext())
        canvas.configure(DiagramEditor(view.state.graph))
        node = canvas.state.graph.nodes[0]
        x, y = node.x + node.width / 2.0, node.y + node.height / 2.0
        down = uptime_millis()
        canvas.performClick()
        touch(canvas, MotionEvent.ACTION_DOWN, 4.0, 4.0, down, 0)
        touch(canvas, MotionEvent.ACTION_UP, 4.0, 4.0, down, 20)
        assert canvas.notifications == 0
        down += 600
        touch(canvas, MotionEvent.ACTION_DOWN, x, y, down, 0)
        touch(canvas, MotionEvent.ACTION_UP, x, y, down, 20)
        assert canvas.notifications == 1 and canvas.state.selected_nodes == [node.id]
        down += 80
        touch(canvas, MotionEvent.ACTION_DOWN, x, y, down, 0)
        for step in range(1, 7):
            touch(canvas, MotionEvent.ACTION_MOVE, x, y + step * 12.0, down, step * 10)
        touch(canvas, MotionEvent.ACTION_UP, x, y + 72.0, down, 80)
        assert abs(canvas.state.graph.nodes[0].y - node.y - 72.0) < 0.01
        assert canvas.state.viewport.scale == 1.0 and canvas.notifications == 1


class InterruptedDrag(ViewAssertion):
    def check(self, view: View | None, error: NoMatchingViewException | None) -> None:
        assert error is None and isinstance(view, DiagramView)
        state = view.state
        graph = state.graph
        node = graph.nodes[0]
        x, y = node.x + node.width / 2.0, node.y + node.height / 2.0
        for replace in [False, True]:
            down = uptime_millis()
            assert touch(view, MotionEvent.ACTION_DOWN, x, y, down, 0)
            assert touch(view, MotionEvent.ACTION_MOVE, x + 30.0, y, down, 40)
            assert state.preview is not graph
            if replace:
                view.configure(DiagramEditor(graph))
            else:
                assert touch(view, MotionEvent.ACTION_CANCEL, x + 30.0, y, down, 60)
            touch(view, MotionEvent.ACTION_UP, x + 30.0, y, down, 80)
            assert state.preview is graph and not state.active
            assert view.state.graph is graph and not view.state.undo_stack
            assert not view.state.selected_nodes


class PanIntoPinch(ViewAssertion):
    def check(self, view: View | None, error: NoMatchingViewException | None) -> None:
        assert error is None and isinstance(view, DiagramView)
        down = uptime_millis()
        touch(view, MotionEvent.ACTION_DOWN, 2.0, 2.0, down, 0)
        touch(view, MotionEvent.ACTION_MOVE, 62.0, 2.0, down, 40)
        pan = view.state.viewport.x
        assert abs(pan - 60.0) < 0.01
        fingers = JVMArray[PointerProperties](2)
        points = JVMArray[PointerCoords](2)
        for i in range(2):
            finger = PointerProperties()
            finger.id = i32(i)
            finger.toolType = MotionEvent.TOOL_TYPE_FINGER
            fingers[i] = finger
            point = PointerCoords()
            point.x = f32((62.0 + 100.0 * i) * view.density)
            point.y = f32(2.0 * view.density)
            points[i] = point
        # The high byte names the finger that just went down.
        event = obtain_pointer_event(down, down + 60, i32(MotionEvent.ACTION_POINTER_DOWN + 256),
                                     2, fingers, points, 0, 0, f32(1.0), f32(1.0), 0, 0, 0x1002, 0)
        try:
            assert view.dispatchTouchEvent(event)
            assert not view.state.active and view.state.viewport.x == pan
        finally:
            event.recycle()
            touch(view, MotionEvent.ACTION_CANCEL, 62.0, 2.0, down, 80)


class DecisionPosition(ViewAssertion):
    def __init__(self, x: float):
        self.x = x

    def check(self, view: View | None, error: NoMatchingViewException | None) -> None:
        assert error is None and isinstance(view, DiagramView)
        assert abs(view.state.graph.nodes[0].x - self.x) < 0.01
        assert view.state.graph.nodes[0].shape == "diamond"
        assert len(view.state.graph.edges) == 2


def test_native_decision_tree_move_undo_redo_and_recreation() -> None:
    launch(DiagramActivity)
    by_id(i32(701)).check(DecisionPosition(96.0))
    by_id(i32(701)).check(InterruptedDrag())
    by_id(i32(701)).check(MoveDecision())
    by_text("Undo").click()
    by_id(i32(701)).check(DecisionPosition(96.0))
    by_text("Redo").click()
    by_id(i32(701)).check(DecisionPosition(136.0))
    recreate()
    by_id(i32(701)).check(DecisionPosition(136.0))


def test_refreshing_editor_before_touch_still_drags_the_current_node() -> None:
    launch(DiagramActivity)
    by_id(i32(701)).check(RebindOnDown())


def test_rapid_drag_after_selecting_a_node_moves_it_without_zooming() -> None:
    launch(DiagramActivity)
    by_id(i32(701)).check(SelectThenDrag())


def test_placing_a_second_finger_preserves_the_live_pan() -> None:
    launch(DiagramActivity)
    by_id(i32(701)).check(PanIntoPinch())
