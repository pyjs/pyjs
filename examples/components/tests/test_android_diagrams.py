import pytest
from pyjs.android import View
from pyjs.android.diagram import DiagramView
from pyjs.android.motion import MotionEvent, obtain_motion_event, uptime_millis
from pyjs.android.testing import (
    NoMatchingViewException,
    ViewAssertion,
    by_id,
    by_text,
    launch,
    recreate,
)
from pyjs.java import f32, i32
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
