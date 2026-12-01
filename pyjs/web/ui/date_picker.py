from pyjs import js
from pyjs.web.domx import ref
from pyjs.web.events import Event
from pyjs.web.ui.calendar import Calendar
from pyjs.web.ui.popover import Popover, PopoverContent, PopoverTrigger


@js
class DatePicker(Popover):
    def __init__(self, calendar: Calendar, placeholder: str = "Pick a date"):
        super().__init__(PopoverTrigger(calendar.selected_day() or placeholder),
                         PopoverContent(calendar))
        self.calendar = ref(calendar)
        self.calendar.addEventListener("calendar-select", self.day_selected)
        self.setAttribute("data-slot", "date-picker")

    def selected_day(self) -> str:
        return self.calendar.selected_day()

    def day_selected(self, event: Event):
        self.trigger.element.textContent = self.selected_day()
        self.close(restore_focus=True)
