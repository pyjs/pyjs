from pyjs import js
from pyjs.ui.diagram import Diagram, Edge, Node


@js
def decision_tree() -> Diagram:
    return Diagram(nodes=[
        Node(id="question", label="Approved?", x=200.0, y=20.0, shape="diamond"),
        Node(id="yes", label="Publish", x=20.0, y=200.0),
        Node(id="no", label="Revise", x=380.0, y=200.0),
    ], edges=[
        Edge(id="yes", source="question", target="yes", label="Yes", routing="orthogonal"),
        Edge(id="no", source="question", target="no", label="No", routing="orthogonal"),
    ])
