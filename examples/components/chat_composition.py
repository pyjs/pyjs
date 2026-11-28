from pyjs import js
from pyjs.web.domx import div, ref, tag, tw
from pyjs.web.events import Event
from pyjs.web.ui import Widget
from pyjs.web.ui.attachment import (
    Attachment,
    AttachmentAction,
    AttachmentActions,
    AttachmentContent,
    AttachmentDescription,
    AttachmentGroup,
    AttachmentMedia,
    AttachmentTitle,
)
from pyjs.web.ui.bubble import Bubble, BubbleContent
from pyjs.web.ui.chat import ChatBody, ChatFooter, ChatHeading, ChatHistory, ChatPanel, ChatView
from pyjs.web.ui.input_group import InputGroupButton, InputGroupTextarea
from pyjs.web.ui.message import Message, MessageContent, MessageFooter, MessageHeader
from pyjs.web.ui.prompt_input import PromptInput


@js
class ChatComposer(Widget):
    def __init__(self):
        super().__init__()
        self.add(tw('contents'))
        self.field = ref(InputGroupTextarea('Write a message'))
        self.field.setAttribute('aria-label', 'Message')
        self.field.setAttribute('rows', '1')
        self.send = ref(InputGroupButton('↑', label='Send message'))
        self.send.setAttribute('type', 'submit')
        self.remove_button = ref(AttachmentAction('Remove image', '×'))
        self.description = ref(AttachmentDescription('128 KB · PNG'))
        self.attachment = ref(Attachment(
            AttachmentMedia('▧'),
            AttachmentContent(AttachmentTitle('preview.png'), self.description),
            AttachmentActions(self.remove_button),
        ))
        self.retry = ref(InputGroupButton('↻', label='Retry image upload'))
        self.retry.hidden = True
        self.prompt = ref(PromptInput(self.field, self.send, self.retry, compact=True))
        self.prompt.set_attachments(AttachmentGroup(self.attachment))
        self.prompt.show_attachments(True)
        self.form = ref(tag('form', self.prompt))
        self.add(self.form)

    def initialize(self):
        self.remove_button.addEventListener('click', self.remove_image)
        self.retry.addEventListener('click', self.retry_image)
        self.form.addEventListener('submit', self.submit)
        self.addEventListener('upload-error', self.upload_failed)
        self.setAttribute('data-ready', '')

    def upload_failed(self, event: Event):
        self.attachment.setAttribute('data-state', 'error')
        self.description.textContent = 'Upload failed · Retry'
        self.retry.hidden = False
        self.prompt.prepend_action(self.retry)

    def retry_image(self, event: Event):
        self.attachment.setAttribute('data-state', 'done')
        self.description.textContent = '128 KB · PNG'
        self.retry.hidden = True

    def remove_image(self, event: Event):
        self.prompt.show_attachments(False)
        self.retry.hidden = True
        self.setAttribute('data-removed', '')

    def submit(self, event: Event):
        event.preventDefault()
        self.setAttribute('data-sent', self.field.value)


@js
def conversation_history(label: str):
    return ChatHistory(*[
        Message(MessageContent(
            MessageHeader('You' if index % 2 else 'Assistant'),
            Bubble(BubbleContent(
                'Please review this file.' if index % 2 else
                'I checked the change in /' + 'segment/' * 30 + 'view.py.' if index == 18 else
                'The focused checks passed. I also checked keyboard navigation and attachment removal.'),
                variant='tinted' if index % 2 else 'muted'),
            MessageFooter(str(20 - index) + ' minutes ago'),
        ), align='end' if index % 2 else 'start')
        for index in range(20)
    ], label=label)


@js
def chat_page():
    return div(tw('flex'),
        ChatView(ChatHeading('Project workspace', 'Review changes and plan the next step'),
                 ChatBody(conversation_history('Project conversation'), ChatFooter(ChatComposer()))),
        ChatPanel(div('Assistant'), ChatBody(
            conversation_history('Assistant conversation'), ChatFooter(ChatComposer()))))
