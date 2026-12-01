"""Rich resource choices using native radios and a responsive modal surface."""

from pyjs import js
from pyjs.web.domx import div, form, ref, span, tag, tw
from pyjs.web.events import Event
from pyjs.web.ui import Widget
from pyjs.web.ui.chart import LineChart
from pyjs.web.ui.dialog import (
    Dialog,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    DialogTrigger,
    ResponsiveDialogContent,
)
from pyjs.web.ui.radio_group import RadioGroup, RadioGroupItem


@js
class ResourceChoice(RadioGroupItem):
    def __init__(self, value: str, label: str, detail: str, load: list[int],
                 *, disabled: bool = False):
        super().__init__(value,
            div(tw("grid min-w-0 flex-1 grid-cols-[1fr_100px] items-center gap-3"),
                div(span(tw("block font-medium"), label),
                    span(tw("block text-xs text-slate-500"), detail)),
                LineChart(load, label=label + " activity", color="#0891b2")),
            disabled=disabled)
        self.add(tw("rounded-lg border border-slate-200 p-3 "
                    "has-[:checked]:border-cyan-600 has-[:checked]:bg-cyan-50 "
                    "has-[:disabled]:opacity-50"))


@js
class ResourceSelector(Widget):
    def __init__(self):
        super().__init__()
        self.group = ref(RadioGroup(
            ResourceChoice("primary", "Primary database", "Healthy · 42% capacity",
                           [30, 36, 32, 41, 38, 42]),
            ResourceChoice("analytics", "Analytics", "Healthy · 18% capacity",
                           [12, 16, 14, 15, 16, 18]),
            ResourceChoice("archive", "Archive", "Maintenance · unavailable",
                           [6, 5, 5, 4, 3, 2], disabled=True),
            name="resource", value="primary"))
        self.group.setAttribute("aria-label", "Resource")
        self.summary = ref(span("primary"))
        self.dialog = ref(Dialog(DialogTrigger("Choose resource"),
            ResponsiveDialogContent("Choose resource",
                DialogHeader(DialogTitle("Connect a resource"),
                             DialogDescription("Compare recent activity and available capacity.")),
                self.group)))
        self.add(tw("mx-auto grid max-w-3xl gap-6 p-6 text-slate-950"),
                 tag("h1", tw("text-2xl font-semibold"), "Resource composition"),
                 tag("p", tw("text-sm text-slate-500"), "Selected resource: ", self.summary),
                 form(self.dialog))

    def initialize(self):
        self.group.addEventListener("change", self.changed)
        self.setAttribute("data-ready", "")

    def changed(self, event: Event):
        self.summary.textContent = self.group.current_value()
        self.dialog.close()


@js
def resource_page():
    return ResourceSelector()
