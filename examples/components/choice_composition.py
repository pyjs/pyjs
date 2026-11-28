"""Rich choices and asynchronous feedback using the ordinary Python widget API."""

from pyjs import js
from pyjs.web.domx import div, ref, span, tag, tw
from pyjs.web.events import Event
from pyjs.web.ui import Widget
from pyjs.web.ui.button import Button
from pyjs.web.ui.choice import ChoiceGroup, ChoiceItem
from pyjs.web.ui.combobox import Combobox
from pyjs.web.ui.dialog import Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger


@js
class ProjectChoice(ChoiceItem):
    def __init__(self, value: str, label: str, status: str, detail: str,
                 *, disabled: bool = False):
        super().__init__(value, label,
            div(tw("flex items-center justify-between gap-6"),
                div(span(tw("block font-medium"), label),
                    span(tw("block text-xs text-slate-500"), detail)),
                span(tw("rounded-full bg-slate-100 px-2 py-0.5 text-xs"), status)),
            disabled=disabled)


@js
def project_groups():
    return [
        ChoiceGroup("Production",
            ProjectChoice("atlas", "Atlas", "Healthy", "12.4k requests today"),
            ProjectChoice("willow", "Willow", "Maintenance", "Temporarily unavailable",
                          disabled=True)),
        ChoiceGroup("Experiments",
            ProjectChoice("cedar", "Cedar", "Healthy", "A private preview")),
    ]


@js
class ProjectPicker(Combobox):
    def __init__(self):
        super().__init__(*project_groups(), label="Project", name="project",
                         placeholder="Find a project...")

    def loading(self, event: Event):
        self.set_status(span("Refreshing projects…"), busy=True)

    def failed(self, event: Event):
        retry = Button("Retry", variant="outline", size="sm")
        retry.setAttribute("aria-label", "Retry loading projects")
        retry.on_click(self.loaded)
        self.set_status(div(tw("grid justify-items-center gap-2"),
                            span("Could not refresh projects."), retry))

    def loaded(self, event: Event):
        self.replace_items(*project_groups())
        self.set_status()


@js
class ChoiceComposition(Widget):
    def __init__(self):
        super().__init__()
        self.picker = ref(ProjectPicker())
        self.load = ref(Button("Loading", variant="outline", size="sm"))
        self.load.on_click(self.picker.loading)
        self.fail = ref(Button("Failure", variant="outline", size="sm"))
        self.fail.on_click(self.picker.failed)
        self.dialog = ref(Dialog(DialogTrigger("Choose project"),
            DialogContent("Project settings",
                DialogHeader(DialogTitle("Switch project")),
                tag("p", tw("text-sm text-slate-500"),
                    "Choose an active project. Its stable key is submitted, not its label."),
                self.picker,
                div(tw("flex flex-wrap items-center gap-2"),
                    span(tw("text-xs text-slate-500"), "Preview request states:"), self.load, self.fail),
                scrollable=True)))
        self.add(tw("mx-auto grid max-w-3xl gap-6 p-6 text-slate-950"),
                 tag("h1", tw("text-2xl font-semibold"), "Choice composition"),
                 tag("p", tw("text-sm text-slate-500"),
                     "Grouped options, rich content and recoverable loading errors."),
                 self.dialog)

    def initialize(self):
        self.setAttribute("data-ready", "")


@js
def choice_page():
    return ChoiceComposition()
