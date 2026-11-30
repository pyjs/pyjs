"""Native Canvas adapter for portable diagram geometry, in logical pixels."""
from pyjs.android import Context, View, parse_color
from pyjs.android.gestures import OnScaleGestureListener, ScaleGestureDetector
from pyjs.android.graphics import Canvas, Paint, PaintStyle, Path
from pyjs.android.motion import MotionEvent
from pyjs.java import f32, i32
from pyjs.ui.diagram import (
    Diagram,
    DiagramEditor,
    DiagramIndex,
    Point,
    arrow_points,
    route_edge,
)


def draw_polyline(canvas: Canvas, paint: Paint, points: list[Point]) -> None:
    for i in range(1, len(points)):
        a, b = points[i - 1], points[i]
        canvas.drawLine(f32(a.x), f32(a.y), f32(b.x), f32(b.y), paint)


def draw_diagram(canvas: Canvas, paint: Paint, graph: Diagram,
                 selected_nodes: list[str], selected_edges: list[str]) -> None:
    index = DiagramIndex(graph)
    paint.setStrokeWidth(f32(2.0))
    for edge in graph.edges:
        paint.setStyle(PaintStyle.STROKE)
        paint.setColor(parse_color("#d97706" if edge.id in selected_edges else "#94a3b8"))
        points = route_edge(index, edge)
        draw_polyline(canvas, paint, points)
        if edge.directed:
            draw_polyline(canvas, paint, arrow_points(points))
        if not edge.label:
            continue
        middle = len(points) // 2
        a, b = points[middle - 1], points[middle]
        paint.setStyle(PaintStyle.FILL)
        paint.setColor(parse_color("#475569"))
        paint.setTextSize(f32(13.0))
        width = float(paint.measureText(edge.label))
        vertical = a.x == b.x and a.y != b.y
        canvas.drawText(edge.label, f32(a.x + 8.0 if vertical else (a.x + b.x - width) / 2.0),
                        f32((a.y + b.y) / 2.0 - (0.0 if vertical else 8.0)), paint)
    for node in graph.nodes:
        selected = node.id in selected_nodes
        path: Path | None = None
        if node.shape == "diamond":
            path = Path()
            path.moveTo(f32(node.x + node.width / 2.0), f32(node.y))
            path.lineTo(f32(node.x + node.width), f32(node.y + node.height / 2.0))
            path.lineTo(f32(node.x + node.width / 2.0), f32(node.y + node.height))
            path.lineTo(f32(node.x), f32(node.y + node.height / 2.0))
            path.close()
        for stroke in [False, True]:
            paint.setStyle(PaintStyle.STROKE if stroke else PaintStyle.FILL)
            color = ("#d97706" if selected else "#64748b") if stroke else ("#fffbeb" if selected else "#f8fafc")
            paint.setColor(parse_color(color))
            if path is not None:
                canvas.drawPath(path, paint)
            else:
                canvas.drawRoundRect(f32(node.x), f32(node.y), f32(node.x + node.width),
                                    f32(node.y + node.height), f32(12.0), f32(12.0), paint)
        paint.setStyle(PaintStyle.FILL)
        paint.setColor(parse_color("#1e293b"))
        paint.setTextSize(f32(14.0))
        inset = min(node.width / 4.0, 6.0) if path is None else node.width / 4.0
        left, right = node.x + inset, node.x + node.width - inset
        width = float(paint.measureText(node.label))
        saved = canvas.save()
        canvas.clipRect(f32(left), f32(node.y), f32(right), f32(node.y + node.height))
        canvas.drawText(node.label, f32(max(left, (left + right - width) / 2.0)),
                        f32(node.y + node.height / 2.0 + 5.0), paint)
        canvas.restoreToCount(saved)


class _Scale(OnScaleGestureListener):
    def __init__(self, view: DiagramView):
        self.view = view

    def onScaleBegin(self, detector: ScaleGestureDetector) -> bool:
        self.view.cancel_pointer(True)
        return True

    def onScale(self, detector: ScaleGestureDetector) -> bool:
        view = self.view
        view.state.viewport.zoom(float(detector.getScaleFactor()),
                                  float(detector.getFocusX()) / view.density,
                                  float(detector.getFocusY()) / view.density)
        view.invalidate()
        return True

    def onScaleEnd(self, detector: ScaleGestureDetector) -> None:
        pass


class DiagramView(View):
    """Native drawing, drag/pan and pinch zoom over an injected editor.

    Override before_interaction, selection_changed and graph_changed to bind
    application controls and persistence. Text controls remain native peers.
    """

    def __init__(self, context: Context):
        super().__init__(context)
        self.state = DiagramEditor(Diagram(nodes=[], edges=[]))
        self.density = float(context.get_resources().get_display_metrics().density)
        self.paint = Paint(Paint.ANTI_ALIAS_FLAG)
        self.scale_detector = ScaleGestureDetector(context, _Scale(self))
        self.scale_detector.setQuickScaleEnabled(False)
        self.pointer = -1
        self.tracking = False
        self.setContentDescription("Diagram: drag nodes to move, background to pan, pinch to zoom")
        self.setFocusable(True)

    def configure(self, state: DiagramEditor) -> None:
        self.end_gesture()
        self.state = state
        self.invalidate()

    def before_interaction(self) -> None:
        pass

    def selection_changed(self) -> None:
        pass

    def graph_changed(self) -> None:
        pass

    def onDraw(self, canvas: Canvas) -> None:
        saved = canvas.save()
        canvas.scale(f32(self.density), f32(self.density))
        viewport = self.state.viewport
        canvas.translate(f32(viewport.x), f32(viewport.y))
        canvas.scale(f32(viewport.scale), f32(viewport.scale))
        draw_diagram(canvas, self.paint, self.state.preview,
                     self.state.selected_nodes, self.state.selected_edges)
        canvas.restoreToCount(saved)

    def intercept(self, disallow: bool) -> None:
        parent = self.getParent()
        if parent is not None:
            parent.requestDisallowInterceptTouchEvent(disallow)

    def cancel_pointer(self, preserve_viewport: bool = False) -> None:
        self.state.cancel(preserve_viewport)
        self.pointer = -1
        self.invalidate()

    def end_gesture(self) -> None:
        self.cancel_pointer()
        if self.tracking:
            self.intercept(False)
            self.tracking = False

    def onDetachedFromWindow(self) -> None:
        self.end_gesture()
        super().onDetachedFromWindow()

    def onTouchEvent(self, event: MotionEvent) -> bool:
        action = event.getActionMasked()
        if action == MotionEvent.ACTION_DOWN:
            if self.tracking:
                self.end_gesture()
            self.before_interaction()
            self.tracking = True
        elif not self.tracking:
            return False
        self.scale_detector.onTouchEvent(event)
        if action == MotionEvent.ACTION_POINTER_DOWN:
            # Cancel before the platform recognizer crosses its pinch threshold.
            self.cancel_pointer(True)
            return True
        if action == MotionEvent.ACTION_CANCEL:
            self.end_gesture()
            return True
        if self.scale_detector.isInProgress():
            return True
        if action == MotionEvent.ACTION_DOWN:
            self.pointer = int(event.getPointerId(0))
            self.intercept(True)
            self.state.begin(float(event.getX()) / self.density, float(event.getY()) / self.density)
        elif self.pointer != -1 and (action == MotionEvent.ACTION_MOVE or action == MotionEvent.ACTION_UP):
            index = event.findPointerIndex(i32(self.pointer))
            if index >= 0:
                x, y = float(event.get_x_at(index)) / self.density, float(event.get_y_at(index)) / self.density
                if action == MotionEvent.ACTION_UP:
                    before = self.state.graph
                    nodes = list(self.state.selected_nodes) if not self.state.dragged else []
                    edges = list(self.state.selected_edges) if not self.state.dragged else []
                    self.state.finish(x, y)
                    self.pointer = -1
                    if self.state.graph is not before:
                        self.graph_changed()
                    elif not self.state.dragged:
                        if nodes != self.state.selected_nodes or edges != self.state.selected_edges:
                            self.selection_changed()
                        self.performClick()
                else:
                    self.state.move(x, y)
            else:
                self.cancel_pointer()
        elif action == MotionEvent.ACTION_POINTER_UP:
            if event.getPointerId(event.getActionIndex()) == self.pointer:
                self.cancel_pointer()
        if action == MotionEvent.ACTION_UP:
            self.end_gesture()
        self.invalidate()
        return True
