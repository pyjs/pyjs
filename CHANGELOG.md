# Changelog

## Unreleased

- JavaScript, JVM and LLVM raise catchable `AttributeError` at lookup on a
  missing optional receiver. WebAssembly traps on a null reference.
  Stored-field guards account for aliases and intervening calls. Capture
  a checked value in a local if the field might change before you use it.

- JavaScript builds report the call path to incompatible host dependencies
  such as terminal input in a browser or `window` in a Node entry.

- Android gesture handlers can read the system touch-and-hold delay with
  `long_press_timeout()`, invoke a view's native `performLongClick()`, and
  cancel queued gestures through the native pending-input lifecycle.

- Run a terminal application with Node, LLVM or the JVM. All three
  support `input()`, catchable EOF and inclusive `random.randint()`.
  Pass `input` directly as a `Callable[[str], str]` callback.
  JVM and LLVM executables select a named entry with `--entry` (default
  `main`). Build a runnable JAR with `pyjs build --target jvm`.
  **Breaking change:** LLVM no longer wraps top-level statements in files
  or `-m` modules automatically. Move them into a function named `main` or
  select a function with `--entry`. Bare snippets still work with `-c` or
  standard input.

- In generated Tailwind stylesheets, enabled buttons and other action
  controls use a pointing-hand cursor. Text inputs keep their editing cursor,
  and cursor utilities can still override the default for dragging or resizing.

- Read-only web diagrams fit their container when it resizes or reopens.
  Editable diagrams retain the user's pan and zoom.
- A tooltip can describe an existing interactive control. Pass the control
  as its first argument and use `anchor=` for a button inside a composite
  widget. After mounting, `tooltip.anchor` is the native element. Its
  accessible description remains available when the tooltip closes.
- Popup links inside a navigation layout use its client-side navigation.
  A modal dialog still owns popups opened inside it.
- Subclass `RemoteCombobox` and implement `load_options(query, signal)` for
  asynchronous suggestions. The control waits for committed input and
  discards superseded requests. Each result list follows the loader's order
  and keeps the editing caret in place. A loader may reuse its choice items.
  Plain comboboxes keep local filtering.
- Server-rendered widgets in a shadow root resolve element references within
  that root. Searchable choices preserve the active field's draft when
  the user switches browser tabs before hydration finishes.
- Code-split JavaScript pages can extend a class from an earlier bundle of
  the same Python module.

- Select, Combobox and MultiCombobox accept labelled `ChoiceItem` options.
  Pass `name` to submit selected keys with a native form. Required fields,
  fieldset disabling, reset and browser history restoration work across all
  three controls. Refreshing choices with `replace_items` keeps the keyboard
  highlight on the same key while it remains visible and enabled.
  Dismissing a single Combobox restores the submitted choice’s label.
  Retyping that label preserves its key when labels repeat.
- ModelForm supports typed custom controls. `ComboboxField` binds a
  searchable picker to a string field.
- Nested tab groups retain independent selections. Arrow keys move between
  menu-bar triggers and between open menus. Escape closes a navigation
  disclosure and restores focus to its trigger.
- Tabs, accordions and disclosures preserve the panel's layout and inline
  styles when opened or closed.
- NativeSelect returns the HTMLSelectElement directly, including its native
  picker, value and change event.
- Toggle exposes its native button as `.control` and supports clicks after
  server rendering. Arrow keys move focus among enabled buttons in a
  ToggleGroup without changing which buttons are pressed.
- DatePicker displays the selected day after server rendering. Selecting
  a day closes the popup and returns focus to its trigger.

- Android browser tests restart Chrome within their dedicated, leased AVD
  while retaining its profile. Keyboard waits can include settled page
  geometry, and failure artifacts retain filtered native keyboard logs.

- Command and Combobox share reusable `ListNavigation` and attribute filtering.
  Navigation state lives at `.navigation` instead of `.items` and `.selected`;
  highlighting stays separate from the Combobox's selected values.
- Floating panels share portable `place_floating` geometry, flip and constrain
  to the visible viewport, follow scrolling and resizing, and stay interactive
  inside native modal dialogs. Open-time observers and listeners are released
  on removal or closing the dialog. `place_floating` replaces
  `calculate_floating_position`; reusable geometry lives in `pyjs.ui.floating`.

- Android apps can display and edit portable diagrams on a native Canvas,
  with node dragging, panning, pinch zoom and cancellable drag previews.

- JVM and Android model JSON validators reuse fixed schema pattern tables
  across records instead of decoding them on every validation.

- Type guards no longer narrow subsequent `@property` accesses, which invoke
  the getter again and may return different values. This applies consistently
  to None checks, `isinstance`, truthiness and literal comparisons, including
  assertions and early-return guards. Capture the result in a local before
  narrowing it; ordinary field narrowing remains supported.

- JavaScript virtual calls preserve supplied operands when subclass overrides
  change required/defaulted parameter layouts. Runtime defaults remain owned
  by the selected override, with receiver and operand evaluation performed
  once. Known receivers also preserve keyword evaluation order. Calls through
  `super()` resolve parent static and class methods on the constructor.
  Native iterable conversions apply only to the selected host method. PyJS
  diagnoses unbound instance method references, ambiguous layouts, calling
  convention changes for bound methods and virtual calls that mix instance
  methods with class or static methods.

- JavaScript augmented assignments call application `__iadd__` and related
  in-place methods before ordinary binary operators. Mutating methods preserve
  aliases, and their return values are written back to locals, attributes and
  items, including record fields. Reached subclasses can introduce the
  protocol through a base-typed receiver. Unsupported method descriptors and
  incompatible override signatures report compilation errors. Existing
  collection-field restrictions remain unchanged.

- Release tooling prints absolute npm archive paths so publication treats them
  as local files rather than GitHub repository shorthand. Read-only jobs
  check that the public npm tarballs match the tested archives and that the
  published launcher runs before the GitHub release is created.

## 0.5.0

Release highlights and installation instructions are in
[the 0.5.0 release notes](releases/0.5.0.md).

- The standalone npm launcher archive includes the project's license text.

- Browser frame/event waits, Node sleeps, and xterm writes now use typed,
  Python-authored native Promise adapters and can be passed as function values.
  Registration remains immediate. `next_frame()` exposes the native floating
  timestamp; Node sleeps and xterm writes resolve to `None`. xterm completion
  no longer crosses a redundant async-wrapper adoption boundary.
  `wait_for_event()` accepts keywords and explicit `trigger=None`, requires a
  synchronous trigger, and removes its listener if that trigger throws.
  Synchronous trigger return values are ignored; lambda triggers now execute
  instead of leaving the wait pending. Converting a known named function's
  optional signature to a typed `Callable` view requiring those arguments now
  receives a compilation diagnostic rather than silently dropping arguments.
  Call these functions directly when supplying optional arguments.
  Native methods and inline APIs with positional value implementations, such
  as `fetch`, retain their supported callback forms.
  This does not implement general calling-convention adaptation; defaulted
  lambdas and opaque `Callable[..., T]` views remain outside this diagnostic.
  Argument evaluation errors raise synchronously; registration and trigger
  errors reject the Promise. Browser lock acquisition is also Python-authored,
  preserving ordered handoff and the separate host-side asyncio implementation.

- JVM and Android workers and instrumentation tests can pause with
  `pyjs.java.concurrent.sleep(milliseconds)` instead of busy polling. Native
  interruption remains catchable as `pyjs.java.errors.InterruptedException`.

- JVM diagnostics for invalid `__bool__` results point to the original source
  line, including branch, loop, assertion and conditional-expression uses.

- JVM and Android JSON model decoding validates skipped strings without
  constructing their decoded values, reducing temporary allocations while
  indexing nested fields. Escape validation and error positions are unchanged.
  Scalar scanning also avoids temporary lookahead strings for whitespace,
  digits and single-unit punctuation; skipped values dispatch from their first
  character. Token wrappers and decoded values still allocate normally.

- Branch and loop conditions short-circuit each truth test without re-testing
  the selected object. Mixed collection/boolean guards compile on JVM without
  requiring a stored union value; stateful truth methods keep Python behavior.

- JavaScript model validation avoids constructing speculative exceptions for
  valid optional fields, reducing bulk validation work while preserving
  coercion and invalid-input diagnostics.

- JVM and Android JSON decoding avoids builders for unescaped strings,
  including field names. Escaped strings still share a single builder;
  validation, Unicode handling and diagnostic positions are unchanged.

- IndexedDB open and request-result helpers preserve caller variables named
  `request`, `resolve`, `reject`, `upgrade`, or `validate` instead of shadowing
  them inside generated callbacks. Python-authored request and transaction
  adapters use native Promise bindings without adding suspension points.
  Argument expressions now follow ordinary evaluation rules: their errors
  raise immediately rather than becoming rejected promises. Request and
  transaction failures still reject; optional validators passed as `None`
  disable validation. `transaction_result` now requires native
  `Promise.withResolvers` (Chrome 119 or Safari 17.4 and newer).

- `pyjs.javascript.Promise[T]` exposes native construction, resolution,
  rejection, chaining, cleanup, combinators and resolver objects. Executors
  run immediately; reactions use JavaScript microtasks, not an asyncio loop.
  Nested awaitable result types and Python async returns that JavaScript
  would silently flatten receive compilation diagnostics. Async returns
  erased to `object` check for thenables at the return boundary. CPython use
  of the Promise factory APIs raises explicitly instead of pretending to run.

- Mouse, pointer, wheel and drag event constructors accept floating-point CSS
  coordinates. Their bindings no longer reject fractional positions from
  layout geometry when checking native constructor arguments.

- JVM and Android support dictionary truth tests and `bool(mapping)`, including
  dictionary-valued fields and function results. Empty dictionaries are false;
  the truth of their keys and values does not affect the result.

- Browser tests retain type narrowing from assertions, including optional
  values, compound conditions and literal guards. Assertion reporting no
  longer evaluates `isinstance` arguments a second time. Empty containers
  correctly fail truth assertions. Comparisons that cannot narrow a value
  retain detailed operand reporting.

- Managed-browser readiness checks keep the event loop responsive and allow
  progressively longer probes after socket timeouts, within the remaining
  startup budget. Cancellation joins the pending probe before browser cleanup
  and may wait for its socket timeout; DNS, redirects and trickling headers
  are not bounded by that timeout. Errors retain the last connection failure.

- Packaged Electron hosts can isolate native notifications in a helper
  process so a stalled Linux notification daemon does not block editing or
  other main-process work. The service bounds requests, revokes stale clicks,
  releases expired alerts, and restarts after worker failure without disabling
  sandboxing. Normal app quit allows bounded temporary-profile cleanup.

- Electron hosts can await `session.cookies.flushStore()` to request an
  immediate cookie-store flush. Electron does not reliably report disk write
  failures, so completion is not a durability acknowledgement.

- Android Canvas supports circles and arcs with native paint styles, sweep
  angles and optional center closure for custom controls and diagrams.

- JVM and Android support direct `for` loops over `reversed(list)`, retaining
  item identity, live element updates and Python's initial reverse index.
  Stored reverse iterators and other builtin reverse sources remain unsupported.
  JavaScript reverse-list iterators also retain live items instead of taking a
  detached copy, and capture the starting index when constructed.

- `CheckboxTarget` gives standalone web checkboxes a larger native activation
  area while retaining input focus, keyboard, disabled and form behavior.

- Android exposes localized date/time labels through `format_date_time` and
  `DateFormatFlags`, following the default time zone and device clock setting.

- Android exposes native ripple backgrounds with optional content and mask
  layers. Custom controls can retain platform interaction feedback without
  displaying a default button background. Notes demonstrates card ripples.

- Browser notification permission and action limits are accessible on
  `Notification`, and push encodings on `PushManager`, matching the browser's
  static APIs. Native JavaScript declarations retain annotated reference-valued
  class fields, including empty collection placeholders. Reading capabilities
  does not request permission or display a notification.

- Python-authored Electron hosts can create native desktop notifications,
  observe publication/click/close events and handle publication failures.
  Applications retain ownership of consent, scheduling and retry policy.
  Publication waits have an event timeout, not a hard deadline: Electron's
  Linux notification calls can block the main process on a slow native daemon.

- JVM and Android lower eager list, dictionary and set comprehensions through
  shared loop IR. Nested scopes, filters and outer bindings retain Python
  evaluation order, including deferred errors for unread unbound captures.
  Filters that narrow nullable outer bindings preserve their captures, including
  in LLVM generator expressions.
  Outermost sources must have a supported first-class JVM representation;
  outer `range()` sources and represented numeric items remain unsupported.

- JVM and Android support fixed-signature Python function callbacks and
  non-capturing lambdas, including stable `sorted(..., key=..., reverse=...)`.
  Sorting materializes the source before evaluating each key exactly once.
  Callback defaults, captures, represented numeric signatures and signature
  adaptation remain explicit compilation boundaries.

- Native JVM/Android cookies can be constructed and inspected for explicit
  session restoration. Cookie storage remains in memory unless the app saves
  it. Android exposes its API 21+ no-backup directory for device-bound state;
  applications still own encryption, expiry and account isolation.

- Android views expose native layout-change listeners with previous and current
  bounds, including registration and removal for responsive containers.

- JVM and Android expose platform authenticated ciphers, key generators and
  key stores. Android API 23+ can generate app-scoped, non-exportable AES keys
  with Keystore parameters. Applications own encrypted storage, key lifecycle
  and recovery policy; no password or session persistence is added implicitly.
  Caught native exception subclasses retain inherited method access, including
  exception messages.

- Android's `StaggeredGridDragCallback` stabilizes repeated swaps while
  staggered cards are relaying out, while retaining native target selection
  and scrolling. Guarding a previous swap partner does not hide another
  eligible target, and moving the first visible card no longer anchors its new
  position at the old screen offset. The Notes example uses it for long-press
  reordering.

- JVM and Android support `str.zfill(width)` with sign-aware padding and
  Unicode code-point widths. Negative widths leave text unchanged; widths
  exceeding JVM string capacity raise `MemoryError` before allocation.

- Android SQLite callers can supply a native corruption handler instead of
  accepting the platform default that may delete damaged database files.
  Applications can refuse opening and retain those files for recovery.

- JVM decimal integer parsing avoids regular-expression compilation for ASCII
  digits with an optional sign. Whitespace, underscores and Unicode digits
  retain their existing validation and signed 64-bit overflow behavior.

- JVM positional `min()` and `max()` accept matching floating operands.
  Ties and unordered NaN comparisons retain the earlier operand, preserving
  Python's signed-zero and NaN selection behavior.

- JavaScript `Date.getTime()` exposes epoch milliseconds for local date/time
  inputs and offset-bearing timestamps, with a CPython fallback for valid dates.

- JVM and Android expose native streaming ZIP entries and binary file-input
  streams. Applications can build or read archives with bounded byte buffers
  while retaining ownership of paths, size limits and I/O failure handling.

- Android exposes alarm scheduling, notification channels and publication,
  system-service lookup, and runtime permission requests with native callbacks.
  Applications retain control of timing policy, permissions and persistence.
  Compiled Android tests can use `pyjs_android_robolectric` for shadow-based
  checks that must not enter device builds.

- Android date/time picker dialogs expose native selection and cancellation
  callbacks. JVM zoned-time bindings preserve epoch milliseconds and expose
  daylight-saving gap adjustment and repeated-time offset choices.

- Electron sessions expose typed permission check and request handlers for
  Python-authored host policies. Callers can inspect requesting frame details
  and explicitly allow selected capabilities while denying others.

- Dropdown keyboard navigation follows current item order after items are
  added, removed or moved. Activation stays with the focused item instead of
  a stale index, including inside open submenus.

- Locals declared after type-narrowing guards remain available when their
  enclosing control-flow region joins, including after `try/finally` cleanup.
  Their storage types are retained without leaking conditional field proofs.
  Guarded branches also participate in type and numeric-representation joins;
  incompatible combinations previously accepted can now produce diagnostics.

- JVM locals read after a potentially skipped assignment now verify correctly.
  Successful assignments retain their values; a missing assignment raises
  `UnboundLocalError`, including after a suppressed context-manager exception
  or an empty loop, instead of producing invalid bytecode or a default value.

- JVM numeric `and` and `or` expressions return the selected operand and
  short-circuit unused operands. Integer operands must share integer storage;
  floating operands must share floating storage.

- Android broadcast receivers can retain a delivery with `go_async()` while a
  short background task runs, then release it with `finish()` on the pending
  result. Context bindings support app-scoped dynamic and ordered broadcasts.

- Android apps can share large files through restricted AndroidX
  `FileProvider` content URIs, URI `ClipData`, and temporary Intent grants.
  Cache-directory and Java file-output bindings support preparing copies
  without placing their contents in Binder extras. APK packaging rejects
  generated providers missing from the compiled classes or requiring Python
  initialization, instead of producing an app that cannot start correctly.

- Compiled Android device tests can run in sequential bounded batches with
  `--pyjs-android-batch-size`, reusing one compilation and APK installation.
  Each batch has its own timeout, and earlier results survive a later failure.

- JVM `for` loops can traverse native `JVMArray` values directly, including
  primitive and nested arrays, while retaining their element representation.
  Unsupported iterator-based membership reports a located diagnostic instead
  of an internal compiler error. Wrapped iterator loop diagnostics retain the
  source location.

- JVM list equality and inequality compare values in matching integer,
  boolean and string storage, including nullable strings. Comparisons use
  logical length rather than spare backing capacity. Unsupported item domains
  receive a located diagnostic instead of falling through scalar lowering.

- Android Activities can return a result code and optional Intent to their
  caller, supporting configuration and selection flows with explicit
  cancellation.

- Android `Context.start_activity()` can launch an Intent from an application
  context, subject to Android's task flags and background-launch restrictions.

- Generated web and Django documents request layout resizing when the software
  keyboard opens, keeping viewport-sized editors and fixed actions above it
  in supporting browsers. Browsers that ignore `interactive-widget` retain
  their native keyboard policy.

- `pyjs.web.sharing` exposes native Web Share data and navigator methods.
  Android's `create_chooser()` wraps an Intent for the platform chooser.
  Applications still handle capability checks, cancellation and URI grants.

- Android browser tests tap the visible part of oversized or scroll-clipped
  controls, rejecting hidden or obstructed targets instead of touching elsewhere.
  Touch targeting follows browser clipping for fixed and top-layer content and
  accounts for panning within a zoomed visual viewport.

- JVM string `startswith()` and `endswith()` accept positional start/end
  bounds for a string prefix or suffix. Bounds count Unicode code points,
  including negative offsets and empty-needle edge cases.

- Floating menus, popovers, tooltips and comboboxes use the browser's popover
  layer and remain interactive inside native modal dialogs. Closing or
  removing a containing dialog dismisses its floating controls. Dropdown
  keyboard activation now invokes item callbacks like pointer activation.
  Floating panels retain theme styling and remain above rapidly reopened
  dialogs; pre-reserved root scrollbar gutters are not reserved twice.
  These controls require browser support for the Popover API.

- Modal `DialogPanel` editors hide the background page scrollbar through CSS
  tied to native modal state, including nested panels and direct removal.
  Opening a panel retains an existing page gutter without adding one to short
  pages; narrow editors fill the viewport. Standalone panels do not mutate
  inline page overflow styles; CSS `:has()` is required.
  `Browser(hide_scrollbars=False)` retains native scrollbars for layout tests.

- `Input.set_value()` and `Textarea.set_value()` now include initial values in
  server-rendered HTML. Client updates still change only the live value, not
  the form-reset default. Multiline values retain leading blank lines.

- Standalone `DialogPanel` editors contain wheel/touch scroll chaining over
  their fixed controls and backdrops without changing page overflow styles.
  Browsers must support containment on non-scrolling containers; older
  browsers retain native modal focus containment but may scroll the page.

- JVM `list(text)` constructs independent, mutable lists of Unicode code points
  using the existing string iterator, without repeated prefix indexing.

- `DialogPanel` provides native modal editors with fixed headers and footers,
  a scrolling body, and a full-viewport layout on small screens.

- JVM JSON decoding accepts required dictionaries containing integer, float,
  and Boolean values, including nested mappings. Generated codec annotations
  now use the same storage rules as ordinary typed dictionaries.

- Android artifact downloads fall back to Google's Maven Central mirror when
  both Central endpoints return 404 or remain rate-limited after bounded
  retries, retaining locked checksum verification.

- Android text controls expose native input filters and `LengthFilter` for
  bounding future edits without rewriting existing text. Limits count UTF-16
  units and preserve complete surrogate pairs when truncating inserted text.

- Android text views expose API 35's glyph-bounds width policy, allowing
  applications to select advance-based layout for expensive long lines
  without modifying their contents.

- Android tests can measure serialized Bundle bytes with `saved_state_size()`
  to detect oversized saved state without attempting a Binder transaction.
  Native views expose `scroll_to()` for explicit viewport restoration.

- Android tests synchronize window/input transactions after `resume()` on
  API 29+, preventing a temporary Activity's input sink from dropping the
  next Espresso tap. Application-specific loading still needs its own wait.

- Android Activities expose `onRestoreInstanceState`, allowing asynchronous
  screens to defer native view restoration until their controls exist.
  Bundles support typed nested bundles for retaining pending saved state.

- Locked Android artifacts try Maven Central's other supported HTTPS endpoint
  after a 404 or exhausted rate-limit retries. Downloads require the same pinned
  checksum; local storage failures and authentication errors do not trigger
  endpoint fallback.

- AndroidX window-insets controls expose software-keyboard show/hide requests
  and attached-root visibility snapshots. Activities expose their native
  window and decor view for finishing editing tasks without leaving the
  keyboard over the next screen.

- Android supports anchored native popup menus with stable item identifiers,
  enabled/visible entries, selection callbacks and dismissal notifications.
  Menus can be updated or cleared, and listeners can be detached explicitly.

- Android text controls accept native styled text as well as strings.
  Spannable strings and builders support UTF-16 style ranges, copying,
  endpoint flags and type-filtered span queries; bold/italic, strike-through
  and typeface spans use Android's own rendering. Native JVM class literals
  can be passed to native APIs requiring a Java Class without constructing
  an instance first. Separate bindings for the same native class retain their
  declared interface compatibility regardless of discovery order.
  Text unions work through ordinary Python helpers, fields and collections;
  queried span objects support native type narrowing. String operations after
  union narrowing retain verifier-safe storage, including arguments and
  returns. Unsupported builtin class filters report a located compilation
  error, including generic containers.

- Android Intents can carry and read parcelable extras, including shared image
  URIs through `EXTRA_STREAM`. Inspect the returned native type and URI scheme
  before opening untrusted shares; URI permissions remain Android-managed.

- JavaScript assertions apply Python truth checks,
  including empty containers and custom truth methods. Empty list and mapping
  literals are false in both assertions and conditional statements.
  Short-circuit assertions consume each operand's truth only when reached,
  without repeating stateful truth methods after selecting an operand.

- Android text previews support native ellipsizing without changing their
  source text. RecyclerView adapters expose attach, detach, and recycle
  callbacks for managing resources associated with reused cards.
  Compiled Android tests can select views by exact content description with
  `by_description()`, including image and icon controls without visible text.
  Native clickability controls let noninteractive overlays pass touch input
  to their parent card while retaining a listener for later retry states.
  Assigning a click listener makes the view clickable again; disable
  clickability after assigning or replacing a listener when appropriate.

- Compiled Android device tests retain completed results when instrumentation
  times out. Unfinished tests report the last started test and bounded output;
  the runner stops its test packages on the selected device. A timeout during
  teardown remains a suite failure even if every test body reported success.

- Python assertions execute in development-server modules and split page
  bundles without depending on a bundle-global helper. Assertion messages
  remain lazy and failed checks raise the Python-compatible assertion type.

- `ImagePreview` loads visible image blobs on demand and releases displayed
  URLs when it leaves the viewport. Bound thumbnail dimensions, contain/cover
  fitting, accessible loading/error states, and retry are built in. Share an
  `ImagePreviewQueue` to serialize gallery reads and decoding; bind loaders
  during client initialization, including after server rendering. Animated
  sources display a still frame and originals remain unchanged.

- Browser `fetch()` accepts an existing `Request`, both directly and as a
  callback. Forward request bodies and headers without rebuilding the request;
  explicit fetch options retain the browser's normal override behavior.
  `navigator.serviceWorker.ready` is awaitable and resolves to the active
  registration.

- Managed browser tests can restart their owned Chrome process while retaining
  the temporary profile with `await browser.restart()`. New pages can verify
  durable storage and offline startup across process boundaries; leaving the
  browser context normally removes its profile. Context exit requests graceful
  shutdown before falling back to termination, avoiding late profile writes
  on normal shutdown. Forced termination can still leave temporary files.

- `DialogContent(scrollable=True)` keeps long modal content and actions
  reachable within the dynamic viewport. Scrolling is opt-in; existing
  overflow-visible dialogs and their popup compositions remain unchanged.

- JVM and Android expose bounded native character reads and strict byte-stream
  decoding. Read caller-sized UTF-16 chunks without silently replacing invalid
  input, and copy character-array ranges into strings.

- Client model validation enforces field-level numeric bounds and text or
  collection length limits in JavaScript and JVM JSON decoding. Unicode text,
  nested models, inherited field overrides, optional values and omitted
  defaults retain their schema behavior. Grouped annotations and constrained
  aliases preserve their bounds; duplicate JSON model fields validate their
  final value. Nonnumeric bounds remain server-side. This is not full Pydantic
  validation.

- Client string fields validate a portable subset of `Field(pattern=...)`
  consistently in JavaScript and JVM JSON decoding, including Unicode text
  and strict end anchors. Unsupported regex syntax is rejected at compilation;
  matching avoids backtracking on overlapping repetitions. Repeated states
  share character tables, and JVM codecs load compact bounded constants
  instead of emitting large table-construction methods.

- Horizontal fields support `FieldAccessory` slots for controls beside the
  first line of a growing textarea. `FieldContent` can shrink around those
  controls without forcing long content outside the row.

- JVM dictionary item views support insertion-ordered iteration, tuple
  unpacking and list construction. Views remain live and repeatable; yielded
  tuples retain their values when dictionary entries are later updated.
  Materialized lists preserve fixed-width key and value representations.

- `Textarea(auto_size=True)` grows and shrinks with wrapped content and
  available width, starting at a touch-friendly row. Native field sizing
  avoids measuring on each input; older browsers keep native scrolling and
  vertical resizing. The Components profile form demonstrates this option.

- Android exposes `HorizontalScrollView` for native horizontal overflow,
  including viewport filling and bounded scrolling. `View.getScrollX()`
  reports the horizontal offset.

- `FilePasteController` offers clipboard files to existing controls through
  a cancelable `files-paste` event. Unaccepted files and ordinary text retain
  native paste behavior; nested accepting controls own their paste operation.
  Offers expose clipboard types so consumers can prefer text or HTML over an
  accompanying image representation.
  Toast containers no longer intercept clicks outside visible notifications.

- Shared chat page/panel layouts and compact `PromptInput` composition own
  responsive sizing and preserve actions during keyboard focus changes.
  Public attachment/action slots support SSR and hydration. `Stylesheet`
  preserves CSS selectors when embedding trusted component styles in SSR.

- Input group start addons render before the control without requiring callers
  to put them first in DOM order.

- Augmented assignment to literal TypedDict and JSONObject fields preserves
  static field lookup and evaluates the receiver and right-hand side once.
  List-valued field `+=` and `*=` receive an unsupported-operation diagnostic
  until their in-place semantics are supported; use `extend()` for addition.
  Set-valued field `|=`, `-=`, `&=` and `^=` also receive a diagnostic; use
  set mutation methods to preserve aliases, or ordinary assignment to replace
  the field value.

- Markdown supports application-defined link routing and image-reference
  observers for authorized galleries, while keeping local links and media
  disabled by default. `decodeURIComponent` decodes UTF-8 URI components with
  catchable `ValueError` failures in Python and JavaScript.

- Web diagram editing provides rectangle and diamond nodes, labeled edges,
  boundary ports, selection, drag/pan/zoom and bounded undo/redo. Portable
  snapshot models and explicit tree layout are independent of persistence.
  Components includes a decision-tree editor; static documentation shares
  boundary and arrowhead geometry while retaining its DSL and sketch styling.
  Orthogonal routing uses midpoint elbows, not obstacle avoidance.
  A separate read-only viewer excludes editing code and supports accessible
  node activation; static SVG needs no client script. Views and editors can
  render custom HTML node content, including ordinary widget subclasses,
  while retaining shared geometry and preserving content across redraws.
  Graph updates retain native input focus; keyboard deletion keeps undo
  reachable. Custom elements can handle atomic DOM moves with `moved()`
  without disconnect/reconnect cleanup.

- Server-rendered `HTMLElement.hidden` reflects the HTML attribute, including
  `until-found`, so hidden controls stay hidden before browser hydration.

- Android browser acceptance can use a dedicated Chrome AVD with owned tabs,
  automatic emulator cleanup, touch, real IME checks and failure artifacts.
  Browser pages reuse desktop CDP tooling; native Android tests remain
  separate. Android command tools follow sdkmgr's discovered directory.

- Native Java `OutputStream.write(buffer, offset, length)` supports binary
  range writes, including Android document-provider streams. Buffer streams
  inherit the same operation; native range and I/O errors propagate unchanged.

- Android exposes bounds-only and sampled bitmap decoding, bitmap dimensions
  and lifetime, and ImageView bitmap assignment. URI input streams and Java
  byte-buffer extraction support importing binary documents without text
  conversion. Callers retain responsibility for size limits and stream cleanup.

- Android host tests can wait for accessibility descriptions and focus
  together while retrying transient UI-tree failures. Cross-app waits may
  explicitly disable the target-process check; ordinary waits still report
  early application exits. Timeout messages retain empty and false selectors.

- JavaScript typed arrays support Python iteration, including empty arrays,
  shared-buffer views and changes to elements during iteration.

- JVM and Android support `str.find()` and `str.rfind()` with positional
  integer bounds, negative offsets and Unicode character indices. Empty
  substrings and out-of-range bounds follow Python semantics.

- JVM and Android expose native byte-array Base64 encoding/decoding and
  incremental message digests, including digest reset/reuse and catchable
  platform failures. Base64 requires Android API 26 or newer and follows
  Java's decoding rules, not strict canonical-format validation.

- Android testing honors `--pyjs-android-avd` even when another emulator is
  running. A newly started AVD is selected by name rather than accepting an
  unrelated ready device. An unidentifiable running emulator prevents an
  uncertain duplicate launch. Offline emulators are identified through their
  console before waiting for ADB readiness; automatic unnamed selection does
  not require console authentication.

- JVM and Android JSON encoding streams escaped strings into a native buffer
  instead of retaining a fragment list for every escaped code unit. Large
  non-ASCII values use less temporary memory while preserving ASCII escapes,
  supplementary characters and lone surrogates.

- JVM and Android JSON string decoding uses a native output buffer and scans
  UTF-16 units directly, reducing temporary memory and work on large escaped
  values without changing validation or decoded content.

- JVM `bool()` accepts lists, using their current length without testing
  individual items or evaluating the argument more than once.
  JavaScript truth conversions retain their grouping inside negation and
  comparisons, including collections, strings and floating-point values.

- JVM lists support shallow slicing with omitted, negative and optional
  integer bounds, positive or negative steps, and a `ValueError` for zero
  steps. Slices preserve item representations and own their list storage.
  Slice assignment, deletion and first-class slice objects remain unsupported.

- Android text controls expose horizontal wrapping, the current text layout's
  width and widening operation, and in-place `Editable.replace()` with native
  UTF-16 offsets. Wrapping and layout changes preserve the field's contents;
  replacement edits its existing buffer. These use Android framework
  operations, including native exceptions for invalid widths or offsets.

- JVM Pydantic models support empty list/dictionary defaults and the built-in
  `list`/`dict` default factories. Construction and JSON decoding create fresh
  collections per model, including inherited fields. Nullable lists and
  reference-valued dictionaries distinguish missing fields from explicit null.
  Model fields containing primitive-valued dictionaries, including nested
  containers, decode when the field is non-nullable with an empty default.
  Required fields and nullable fields or items containing those dictionaries
  remain unsupported. Existing non-nullable API-result decoding is unchanged.
  Custom factories and non-empty collection defaults remain unsupported.

- Android exposes incoming Activity intents, new-intent callbacks, MIME types,
  subjects and styled text extras. Android tests can launch an explicit intent
  through `launch_intent()`; Notes demonstrates text-share previews and
  configuration changes without treating preview text as saved note content.
  `finish()` and `is_finishing()` support explicit Activity completion;
  the application remains responsible for waiting for durable storage.
  Resumed Notes windows share order and save status, including safe retries
  from an older view. A separate unsaved-preview label stays above clipped
  share content without hiding the board.

- JVM lists support `left + right` when both operands have matching item
  storage. Concatenation creates independent list storage, retains shallow
  item identity and evaluates both operands before copying either list.
  List `+=` remains unsupported and receives a focused diagnostic; use
  `extend()` for in-place mutation.

- JVM lists support `extend()` from another list with matching item storage,
  including self-extension, empty inputs and shallow reference preservation.
  Other iterable shapes receive an explicit unsupported-operation diagnostic.

- Android resources support name lookup with `Resources.get_identifier()`.
  `RemoteViews.apply()` can inflate a widget layout for native previews and
  rendering tests, including layouts from the platform resource package.

- JavaScript `Date` exposes no-argument `toLocaleString()` and
  `toLocaleTimeString()`, with local date/time formatting for Python rendering.
  Python uses the process's time locale (C unless the application changes it)
  and local time zone; JavaScript uses the runtime's locale and time zone.
  Localized strings are not a portable serialization format.

- Browser tests default to isolated headless Chrome, which closes with the
  test daemon. Opening the user's normal browser requires the explicit
  `--pyjs-browser=system` option.

- Values initialized under compound guards remain narrowed after the branches
  join, including `if value is None or stale: value = make_value()`. Every
  continuing path must establish the required type, including nested `if`/`elif`
  branches. Partially initialized paths or a later incompatible write still
  require a new check.
  Optional scalar numeric initialization requires the runtime kind promised
  by the annotation: use `0.0`, not `0`, for `float | None`, and an integer, not
  a Boolean, for `int | None`. Previously accepted promoted writes could
  select incorrect numeric lowering. Call-result receivers and exception
  target rebinding do not establish a post-branch initialization proof.
  Existing early-exit and assertion narrowing of call results is unchanged;
  these guards do not establish that repeated calls are pure or stable.
  Container item promotion retains its existing behavior.

- JavaScript comprehension filters use Python truth rules for collections and
  objects with `__bool__()` or `__len__()`, including empty collections.

- Direct WebAssembly compiles a larger typed subset. Fixed tuples lower to
  immutable GC structs, with constant indexing, `len()`, nested destructuring
  and tuple object fields. `T | None` lowers to a nullable GC reference for
  lists, tuples and application objects. Lists gain truth tests, independent
  copies, concatenation and nested or filtered comprehensions, including their
  fixed-width item formats.
- Direct WebAssembly iterates `range()` with positive and negative steps, and
  composes lists and ranges through `enumerate()` and `zip()`, including
  `strict=True`. A zero step, a strict length mismatch and index overflow trap.
  Simultaneous assignments such as matrix row swaps evaluate the right side
  first.
- Direct WebAssembly lowers positional `min()` and `max()`, `math.sqrt()`,
  overflow-safe `math.hypot()`, `math.radians()`, imported immutable scalar
  constants and short-circuiting `and`, `or` and `not` on booleans. Negative
  square roots trap. `math.sin()` and `math.cos()` become imports from the
  `math` module, which the host must provide. Transcendental results follow
  the host math implementation rather than guaranteeing CPython bit parity;
  `sin()` and `cos()` on infinity follow the host behavior.
- `transpile_webassembly()` accepts an ordered `exports` tuple and emits every
  named function into one module, so calls can share state. Reached code can use
  the new `pyjs.webassembly` linear-memory API, which exports one memory and has
  a CPython reference implementation for tests.
- `pyjs.javascript` declares `WebAssembly.instantiate()` with its module,
  instance and memory results, plus 32-bit `DataView` accessors that also work
  under CPython. Typed array `slice()` and `subarray()` keep their concrete
  type, so a `Uint8Array` view stays a `Uint8Array`.

- A narrowed value now stays narrowed after an `if` branch that reassigns it
  and then leaves through `return`, `raise`, `break` or `continue`, because
  that write cannot reach the next statement. A write that can reach a later
  read, on the next loop iteration, after the loop, in `finally`, through a
  caught exception or past a suppressing context manager, still requires a
  new check.

- Agent UI compositions cover tool activity, public reasoning summaries, plans,
  confirmations, citations, context usage, and prompt inputs. Conversation
  Markdown renders through pinned browser parser and sanitizer packages.
  Conversation scrollers follow the latest message when their viewport resizes,
  while preserving older reading positions. Keyboard following requires the
  application to resize the scroller when the keyboard opens. Collapsing a
  panel to zero height preserves its reply anchor for reopening.
  Markdown rendering policy is written in typed Python over browser-library
  bindings. `Element.innerHTML` is available in browser code; CPython rejects
  it explicitly, and server-rendered conversation Markdown stays escaped text.
  JavaScript inline methods preserve compound receivers, including
  `(value or '').lower()` when filtering mixed-case HTTP/HTTPS links.

- JavaScript source maps limit function-name labels to the function's opening
  parenthesis, so browser debuggers retain parameter and local variable names.
  Scope names also retain their correct indices across bundled Python modules.

- Language snapshots preserve located compiler and syntax diagnostics,
  including source ranges, error codes, related locations and repair guidance.
  Compiler locations follow Python's physical lines even when source contains
  form feeds or Unicode line separators inside strings and comments.

- Editor clients can request compiler-backed completions and call signatures
  for valid Python buffers, including unsaved imports, inferred members and
  generic call types. Custom queries analyze the cursor's function and its
  dependencies without replacing full-module snapshots.

- Document editing commands expose typed arguments and success results for
  native text insertion and undo history where the browser supports them.

- Generator expressions inside instance methods preserve their receiver,
  including nested expressions and deferred attribute reads.

- Existing xterm terminals expose typed font, scrollback and cursor options
  that can be updated without replacing their emulator or input subscription.

- Electron hosts can defer native window closes and send string messages to
  removable preload subscriptions without exposing Electron events to renderers.

- Browser `fetch` can be passed as an asynchronous callback, retaining its
  optional request options and dictionary conversion. Direct calls also honor
  keyword URL and request options.

- Browser tests execute as modules, supporting managed npm dependencies and
  their stylesheets in each isolated test frame. Error stacks retain Python
  source locations.

- JavaScript `JSON.stringify` accepts primitive values and arrays of
  primitives as well as object records. Ordinary Python dictionaries remain
  excluded because their JavaScript representation is a `Map`. Implicit and
  bare Python returns serialize as `null`, including in callback use.
  BigInt-backed `int64` values receive a compilation diagnostic; convert them
  explicitly to strings or safe-range integers. Named `value=` arguments
  serialize the value directly, without an extra object wrapper.

- Add typed xterm.js and FitAddon browser bindings for terminal output, input,
  fitting and disposal.
- Bundle self-contained package CSS through managed npm imports, preserving
  stylesheet identity across development and packaged applications.

- Hydrated proxy references retain their client helpers and imported type
  names without retaining unused browser construction paths.

- Rust benchmarks match Cargo's Linux release defaults, removing inherited
  standard-library debug information from the measured executable size.

- The performance page uses a sticky metric button bar, keeping comparisons
  switchable while scrolling through workloads without covering column labels.
  Explanations sit above the controls; the color key stays on the desktop bar.

- Performance source views fold generated runtime and module scaffolding while
  keeping algorithm instructions visible. Code-size figures count complete
  runnable artifacts, including support code, in a dedicated code-size view
  with secondary gzip figures for JavaScript.

- JVM compiles integer-keyed dictionaries and `math.sqrt()`, enabling the
  Histogram, Spectral norm and N-body benchmarks without rewriting their
  algorithms. Negative square roots raise catchable Python exceptions.
  Float conversion also accepts Boolean values.

- The performance comparison uses full-page scrolling instead of a nested
  table viewport, with inline source comparisons and a compact machine/toolchain
  footer. Repeated baseline labels and diagnostic details are omitted from the
  presentation; raw measurements remain in harness output. All workloads and
  runtime columns stay visible, with handwritten and transpiled targets paired.
- A category heatmap summarizes benchmark ratios and links to static workload
  sections, with equal workload weighting and no repeated coverage counters.

- JVM supports `list.pop()` with default, positive, negative and boolean
  indices, preserving item identity and numeric representation. Invalid
  indices raise `IndexError` without changing the list.
- JVM supports `list(mapping)` and `list(mapping.keys())` to snapshot keys
  in insertion order before changing a dictionary, and `del mapping[key]`
  with a catchable `KeyError` for absent keys.

- Reduce cold compiler analysis time and memory use by reusing flow write
  summaries, avoiding redundant annotation analysis, and allocating
  reachability sets only when needed. Finalized
  functions are reused during dependency scheduling.
- Preserve complete source spans for the first assignment to an instance field.

- Add `pyjs lsp` for versioned compiler type snapshots, source definitions,
  unsaved module batches, background indexing and persistent caches. An
  optional project interpreter keeps service and execution environments apart.
  Workspace imports preserve interpreter startup modules, and source positions
  follow Python physical lines, including comments containing Unicode
  separators and unsaved buffers with mixed line endings.

- JVM supports `math.isfinite()`, first-match `list.remove()` for strings,
  integers and booleans, same-storage list unpacking, reference-valued
  `set(iterable)`, and `dict.setdefault(key, default)`. Unsupported item
  domains and implicit `setdefault` defaults remain explicit boundaries.
- JVM module-qualified function calls use their static target rather than
  attempting to load the module as a runtime receiver.
- Typed Android drawing APIs expose Canvas, Paint, pointer events and native
  pinch-scale recognition, with View drawing/touch callbacks. Reference-valued
  native class fields retain their declared type when their Python placeholder
  is `None` or omitted.
- JVM retains Java-invoked callbacks inherited through native superclasses,
  such as an Android TextView subclass overriding View's drawing callback.
- Tuple class-check diagnostics retain the original subject's source location.

- DOM render assertions use explicit integer pixel extents for fractional
  element sizes, avoiding browser-dependent screenshot dimension rounding.

- JavaScript Pydantic model decoding honors `extra="forbid"`, including
  nested, inherited and empty models. Explicit `extra="ignore"` overrides
  remain supported. Strict models no longer coerce integer value strings;
  JSON object keys still decode to their declared numeric key types.
  Union key schemas retain that conversion without relaxing value validation.
  Unsupported `extra="allow"` models now fail compilation instead of losing
  their dynamic fields.
  This does not add the full Pydantic validator or configuration surface.

- JVM class checks accept literal tuples, including nested and empty tuples.
  The checked expression runs once; existing native and emitted-class
  restrictions remain unchanged.
- The same single-evaluation lowering also supports application-defined
  `__round__()` dispatch on JVM.
- JVM integer `min()` and `max()` accept three or more positional arguments.
  Iterable and key-function forms remain unsupported.

- JVM list membership supports strings and nullable strings with value
  equality, preserving ordinary `in` evaluation order and explicit
  `__contains__` calls. Other mixed item domains remain unsupported.

- Android `Handler.postDelayed()` schedules callbacks on a message loop without
  relying on an attached View. Delays are milliseconds; callbacks still need
  lifecycle guards when their owning screen or account changes.

- Node hosts can perform bounded descriptor reads, inspect symlinks and file
  identity, flush descriptors, and publish hard links without replacing an
  existing destination. Incremental directory handles avoid materializing a
  whole directory. Unsupported requested open flags fail explicitly.

- Node descriptor writes and SHA-256 hashing accept `Uint8Array` alongside
  text. Byte views retain their offset and length without UTF-8 conversion;
  existing string inputs continue to use UTF-8. Base64 helpers expose Node's
  permissive Buffer decoding and padded encoding for byte views.

- Python Electron hosts can use partitioned Chromium sessions, protocol
  handlers, cookie-aware fetch, request/navigation guards, controlled popup
  handling, and native menus. Window preferences default to sandboxing and
  isolation; hosts can retain a server origin without exposing Node to pages.

- JavaScript chained comparisons can await any operand without generating
  invalid synchronous arrow functions. Operands still run once, in order,
  and later operands are skipped after a failed comparison. Only source
  `await` expressions suspend execution; comparison plumbing adds no pauses.

- IndexedDB `transaction_result()` waits for the transaction to commit,
  propagates aborts and request failures, and rolls back when the supplied
  operation fails. This supports atomic local saves across related records.

- Write Electron hosts and sandboxed preloads in Python, compiled with source
  maps during application builds. Typed Node/Electron bindings support host
  services without shipping Python at runtime. Standalone `--target node`
  builds and `pytest --pyjs-target=node` run Python-authored services and tests
  in Node, while existing CommonJS hosts remain supported.

- Android application builds merge AAR manifests with Android's official
  merger, retaining library components, provider metadata and permissions.
  Explicit application overlays resolve conflicts without dropping library
  declarations. SDK incompatibilities and unresolved placeholders fail early.
- Android clients can use typed SQLite database, cursor and prepared-statement
  APIs for transactional local storage, with parameter binding and catchable
  native database exceptions.
- Android shared-preference editors expose `clear()`, retaining native
  deferred commit and chaining semantics for local-storage cleanup.
- JVM native function bindings can call static interface methods with
  `interface=True`, including factories used by AndroidX callback APIs.
- Fresh browser/Android test imports preserve dependencies installed in a
  project-local virtual environment, keeping pytest session fixtures usable
  after compiled tests run. Registered Django models, loaded admin modules and
  their parent packages retain identity while client children reload without
  stale package bindings or duplicate admin registration. Host imports are
  restored after each build, including failures, so server views and model
  methods remain callable after compiling their clients.

- Package Python UI entries with stock Electron using
  `pyjs build my_app --target electron -o dist/my-app`. Builds include Python
  source maps and a sandboxed renderer; optional app-owned Node hosts provide
  desktop services. Outputs are host-platform application directories, not
  signed installers. Browser and desktop pages with managed npm imports now
  load their generated JavaScript as a module.

- The local Stripe simulator supports explicit and clock-driven checkout
  expiry, blocks payment after expiry, and supports invoice retrieval and
  customer/status-filtered forward pagination through the official SDK.

- Django queryset pagination preserves timestamp and time microseconds in
  cursor boundaries and query fingerprints, avoiding skipped or repeated rows
  when ordered values fall within the same millisecond.

- Java and Android clients can use native ISO calendar dates, device-local
  today, time zones and fixed clocks through `pyjs.java.time`. Android requires
  API 26 or newer; calendar failures remain catchable native exceptions.

- JVM method receivers and arguments retain class refinements from type guards
  even when their local slot has a broader declared type. Reference casts are
  inserted where a typed consumer requires them, not on base-compatible uses
  of locals that may have copied stale attribute refinements. Overridden
  methods and properties keep their base declarations reachable; JVM virtual
  dispatch and inherited field access use compatible declaring owners.
  Keyword/default binding checks stay within the stored receiver's hierarchy,
  excluding unrelated siblings of an inherited method's declaring class.
  This is not a general mutable-field flow-analysis repair: compiler-generated
  indexed/chained assignment temporaries can still retain stale refinements.
- JVM fixed tuples can be unpacked into local names, including nested tuples,
  swaps and repeated targets. Nested tuple iteration uses the same assignment
  rules. Ordinary unpacked values clear earlier inferred numeric formats,
  avoiding unintended fixed-width truncation. Variable-length unpacking remains
  unsupported, with an explicit diagnostic for starred targets.
- JVM dictionaries support `pop`, including eager defaults, nullable values,
  missing-key errors, and iterator invalidation after removal. Shallow `copy`
  preserves insertion order without sharing key-set mutations.
- JVM programs support stable `sorted()` over ordinary lists, strings and hash
  keys, shallow `list.copy()`, and basic reference-valued sets. Sorting leaves
  source containers unchanged; unsupported callbacks and represented items
  receive explicit compilation errors.

- Dictionary `pop(key, default)` accepts a fallback outside the stored value
  type, matching `get()`, including `None` for non-nullable reference values.
- `pyjs.java.uuid` exposes Java UUID generation, parsing and string conversion
  on JVM and Android. Native `IllegalArgumentException` is catchable through
  `pyjs.java.errors`; UUID parsing retains the platform's acceptance rules.
- Immediately awaited objects preserve instance fields, properties, methods,
  and represented numeric fields across JavaScript, JVM, and LLVM lowering.
- Empty list and dictionary branches inherit an unambiguous sibling's storage
  type before conditional lowering, including nested fresh empty lists and
  fixed-width items. Nested fresh empties in list, tuple and dictionary
  literals also inherit sibling storage. Existing container aliases keep
  their storage and identity.
- JVM clients generate typed remote operations from ordinary API declarations
  without including server bodies. Nested model results and structured errors
  are decoded on the client. Generated codecs alias their builtin bindings;
  existing source-analysis restrictions still apply, including string Literal
  annotations beside parameters named `str`. Malformed numeric statuses retain
  the normal operation-error fallback. This does not add cancellation, streams,
  resource relationships, or nonblocking execution.
- Pydantic client models support `model_dump_json()` and
  `model_validate_json(text)` in JavaScript and JVM programs, reusing typed
  client schemas for local persistence. JVM codecs cover the existing finite,
  acyclic API schema subset; full Pydantic validation stays on the server.
  Invalid JSON reports `ValueError` on both targets. JavaScript rejects
  ambiguous date/datetime JSON output and non-finite numbers rather than
  silently shifting dates or replacing numbers with null.
- JVM transports support isolated in-memory cookie sessions, GET bootstrap,
  and UTF-8 form submission for Django login/logout. CSRF headers remain
  explicit; credential persistence and lifecycle handling stay with the app.
- JVM list and application-length truth tests reject negative lengths even
  under negation while preserving boolean length results as zero or one.
  Explicit-separator string splitting supports bounded splits
  and preserves trailing empty fields; whitespace splitting remains unsupported.
- JVM lists support in-place `reverse()`, retaining aliases, element identities
  and fixed-width numeric representations without allocating a replacement list.

- JVM nullable integers and floats retain `None` through calls, fields, and
  collections, with exact numeric equality and Python-compatible truth tests.
  Ordinary scalar method signatures keep their primitive ABI.

- JVM conditions can short-circuit mixed string, integer and Boolean operands
  without materializing an incompatible result union. Value-returning mixed
  unions retain their existing storage restrictions. Nullable strings preserve
  their empty/missing false values in conditions and fallback expressions.

- Android application packages can declare permissions and reference an
  app-owned network-security XML resource. Defaults still request no network
  access and retain the existing cleartext policy.

- Plain Pydantic models can be constructed as typed JVM field containers with
  inherited defaults and nested values. Server validation stays server-side;
  unsupported model hooks and configurations receive explicit diagnostics.
  Redeclared inherited fields share their original storage, including reads
  and writes through base-typed references; incompatible redeclarations fail
  compilation instead of creating shadow fields.

- String `Literal` values retain ordinary string storage and operations in
  JVM code, including containers and iteration. Native iteration also accepts
  string literals without losing their declared value constraints.
  Aliased `Literal` imports now work in local annotations across backends.
- JVM dictionary iteration preserves insertion order and supports live key
  views. Key-set changes during iteration raise a Python `RuntimeError`.

### Changed

- JVM application calls support keyword and keyword-only arguments, including
  defaults, inherited methods, and constructors, without reordering argument
  evaluation. Native Java calls continue to require positional arguments.
  Keyword-only overrides with incompatible binding contracts are rejected.
  Virtual calls using ordinary keywords or omitted defaults also reject
  incompatible override binding instead of silently swapping arguments or
  choosing the wrong default. Fully supplied positional calls retain support
  for renamed override parameters.
- JVM and Android clients can read schema-directed JSON tokens and quote JSON
  strings without an additional runtime dependency. Unknown values are
  validated with bounded nesting. Typed number readers reject signed-integer
  and finite-double overflow.
- JVM chained comparisons retain Python short-circuiting and single operand
  evaluation. String ordering compares Unicode code points, and `chr()`
  supports the full Unicode range with Python-compatible range errors.

- JVM API transport can POST UTF-8 JSON through the existing client transport
  interface, retaining error bodies with bounded response size and explicit
  connect/read timeouts. Native calls require a worker thread on Android;
  lifecycle integration remains application-owned.
- JVM Python property getters now preserve inherited virtual dispatch and
  declared numeric representations, including shared response properties.

- Tailwind provisioning and Clang/browser discovery delegate to sdkmgr 0.3.
  Tailwind selects the exact supported release; explicit custom commands are
  retained. Browser discovery never downloads implicitly and reports setup
  instructions for pinned Chrome for Testing when no browser is installed.
  Invalid `CHROME_BIN` overrides, including empty values, now fail instead of
  silently falling back. Unset the variable to enable automatic discovery.
- `LLVM.version` and the native CLI's JSON `compilation.compiler` field now
  report sdkmgr's numeric compiler version rather than the full vendor banner.
- Android build tools use host-correct executable suffixes, and locked JAR/AAR
  downloads use sdkmgr's checksum-addressed cache. Cached artifact bytes are
  reverified; the previous coordinate-based cache is left untouched.
- Node discovery skips its shared cache when the working directory is no
  longer accessible, while retaining relative-path cache isolation.
- LLVM integer dictionary/set lookup hoists key loading and equality dispatch
  out of its dense scan, retaining full-width equality and first-match order.
- LLVM keeps non-suspending range-loop cursors in function-local storage and
  reuses checked list/tuple indices instead of repeating normalization and
  bounds checks. Negative indexing, catchable errors and suspended-generator
  state retain their existing behavior.
- JVM-generated functions compute operand-stack bounds from control flow,
  avoiding oversized declarations that prevented HotSpot JIT compilation.
- JavaScript lowers direct builtin `range()` loops to counted loops, retaining
  argument evaluation order, independent loop-target assignment and loop-else
  behavior without a generator/iterator allocation.
- Node provisioning delegates to sdkmgr's mise/nvm providers instead of
  downloading archives into PyJS's own cache. Explicit executable selections
  remain supported; configure custom download mirrors through the provider.
- Android tooling uses sdkmgr's SDK-root and JDK 21 discovery. Existing SDKs
  remain usable without installing a new management CLI, and missing tools
  produce setup instructions without starting installers during tests.
  Automatic discovery requires JDK 21: other `JAVA_HOME` versions are skipped,
  and Android Studio's bundled JBR is no longer searched implicitly. Set
  `JAVA_HOME` to its JDK 21 directory to reuse it.
- Tests wait for Android boot completion before reusing an existing emulator,
  rather than treating ADB connectivity as installation readiness.

### Added

- `pyjs.web.async_lock.AsyncLock` serializes asynchronous browser operations
  in acquisition order, with a matching CPython implementation for tests.
  Release it in `finally` to preserve progress after request failures.
- Native `async def` and nested `await` use managed suspension frames, including
  custom await iterators, async callbacks and methods, exception propagation,
  and explicit close through `finally`. Synchronous host drivers can use the
  coroutine's `__await__` iterator; native entry points remain synchronous.
  An event loop, `asyncio`, and async generators are not included.
  Custom awaitables use concrete class annotations; `Awaitable[T]` storage is
  reserved for coroutine results, and `Awaitable` subclasses receive a diagnostic.
- Native compiler and LLVM tooling entry points accept per-compilation
  `library_mappings` for host interface implementations. Custom resolvers
  preserve native builtins and do not replace the default resolver, including
  during nested compilations or after a failed compilation.
- JVM strings support `replace`, code-point iteration, unit-step slices,
  `ord`, and signed `hex`. Scalar dictionary values can be stored and read
  through subscription or `get` with a matching default; optional scalar
  results and primitive dictionary keys remain unsupported.
- Android document export can use `ContentResolver.open_output_stream` and
  `Intent.EXTRA_TITLE`, Java output/character writers, and Android's streaming
  `JsonWriter`. Applications retain ownership of closing streams and handling
  provider failures.
- JVM class emission bounds conservative operand-stack sizes by method size,
  avoiding spurious stack overflows at JIT transitions for small methods.
- Android Notes saves detached card-order snapshots on background threads.
  Completed drops coalesce behind a single writer; newer edits remain dirty
  until their own acknowledgement. Save failures retain retry diagnostics
  through Activity recreation. Native `AtomicBoolean` safely publishes worker
  results; the example's main-thread polling recovers them when posting a
  callback is rejected.
- Android packages can declare a process-scoped `Application` owner.
  Framework-created Activities and Applications reject inherited Python
  initializers as well as direct ones; initialize state in `onCreate`.
  Native threads, main-loop callbacks, synchronous preference commits and
  Activity destruction callbacks support coordinated background work.
  Compiled tests discover an unambiguous Application owner and can run
  main-thread callbacks without launching an Activity.
  Notes uses that owner to retain unsaved order and retry diagnostics across
  Activity recreation; process termination still loses unpersisted changes.
- Ordinary Python methods named `notify`, `notifyAll`, `wait` or `getClass`
  no longer collide with Java's final Object methods. Explicit native
  callback names retain their declared ABI.
- JVM `list(existing_list)` makes a detached shallow copy, including empty,
  nested and represented-item lists with matching storage. Native callback
  owners reached only through casts retain their fields and lifecycle
  methods, supporting framework-created Application state.
  Assigning an incompatible list layout to a Python-owned field is diagnosed
  during compilation rather than failing JVM class verification.

- Android Notes saves card order after completed drags and restores it on
  launch. Save failures preserve the previous snapshot and provide a retry
  action; invalid saved orders block automatic overwrites. Native Java file
  bindings and app-private file-directory access support the example's
  bounded, single-writer storage path, with preserved exception diagnostics.

- Managed JVM exceptions expose read-only `.args`, retaining original
  positional values and missing dictionary keys independently of messages.
  Reinitialization replaces the tuple without changing saved references.
  Existing custom numeric and reference payloads remain supported; erased
  numeric comparisons preserve Boolean/integer equality and mixed floating
  precision. Native exceptions reject Python argument inspection. Erased
  numeric and reference-array dictionary keys raise `TypeError` until
  Python-compatible hashing is supported.
- JVM reference-valued variable-length tuples support literals, typed calls
  and fields, identity, length, checked integer indexing and iteration.
  Unsupported tuple operations receive diagnostics; erased reference-array
  equality raises `TypeError` instead of silently comparing array identity.
- JVM applications can render Python-style exception chains with
  `pyjs.java.format_exception()`. Reports select explicit causes or unsuppressed
  context, preserve native frames and suppressed details, and safely handle
  cycles and long chains. Managed exceptions use the same reports for Java
  `printStackTrace()` overloads without changing their stored state.
- JVM exceptions expose read-only implicit context across handlers, helper
  calls and cleanup. Runtime and formatting failures retain the handled error;
  returns and unwinding restore the caller's state, independently per thread.
  Suppressed context remains inspectable, and exception reuse breaks implicit
  cycles. Native Java failures may be retained without mutating their state.
- A source-first performance lab under `perf/` compares shared Python workloads
  on CPython and PyJS JavaScript, LLVM and JVM targets with JavaScript, Rust and Java
  references. Bounded sequential runs retain correctness checks, exact tool
  versions, raw samples, startup and warmed timings, memory and build costs.
  JSON snapshots feed a live PyJS UI exposing source, generated code, failures
  and measurement caveats rather than an aggregate language ranking. Its
  comparison matrix puts workloads in rows and runtimes in columns, with
  a fixed CPython baseline, paired handwritten/transpiled target columns,
  target-group filtering and pinned workload labels. A row-scaled heatmap
  highlights relative costs among non-CPython targets, and clicking a cell
  expands side-by-side Python and selected-runtime source directly beneath its
  row, including on phones. Matching outlines connect selection and code;
  the newest run is clearly identified and history stays under run details. Bounded
  batch calibration, readable per-fork traces and warmup-drift warnings flag
  weak measurements. Optional separate JVM compilation diagnostics expose
  rejected JIT compilation without contaminating the measured timings.
  Fifteen workloads include recursive Fibonacci, heap sort, dictionary counting,
  Unicode scanning, binary trees and Mandelbrot alongside sieve, matrix and
  object traversal, plus N-queens, permutations, Towers of Hanoi, bouncing
  particles, spectral norm and N-body; independent oracles validate every
  measured batch. Comparable algorithms use ordinary language idioms rather
  than per-language benchmark tricks; unsupported targets remain explicit.
- `pyjs serve` and `pyjs docs serve` can open a local URL after startup with
  `--open PATH`. Application factories and explicit docs-server extensions let
  live Python UI share the same local server as documentation.
- JVM supports explicit exception causes and `from None`, with read-only
  cause/suppression state, identity-preserving replacement and Java cause
  reporting. Native failures can be retained as causes without mutating their
  Java state; foreign targets receive a focused diagnostic or `TypeError`.
- Native compilation is available directly from Python files, modules and
  command snippets with `pyjs --target native`. `pyjs build --target native`
  keeps a standalone executable, and `--perf` compares matching CPython/native
  process runs while reporting compilation time separately. Executable entry
  points may return `None`; simple top-level statements can be wrapped automatically.
- JVM custom exception classes support inherited catches, initializers, typed
  fields and retained identity. Default scalar text follows original positional
  arguments; custom string methods preserve virtual dispatch. Python methods
  cannot accidentally override native Throwable methods.
  Java logging preserves the original exception when formatting fails, and
  local `super()` aliases keep lexical parent dispatch. Exceptions crossing
  native calls, fields, views and callbacks retain custom text without Python
  string calls, including exceptions stored in typed maps or cast to object
  and nullable native views. Conditional values keep their common custom
  exception base, including formatting raw union locals, items and catches.
  Unsafe exception-erasing object locals receive a diagnostic without
  rejecting existing non-exception union and collection initializers.
- JVM supports membership in integer/Boolean lists and reference-key
  dictionaries, including nullable keys. Membership syntax evaluates its
  needle before its container; explicit methods retain receiver-first order.
- JVM builtin exceptions can be stored, passed, returned and raised repeatedly
  while preserving identity and messages. Declared native Java constructors
  can also produce owned throwable values.
- JVM builtin exceptions and assertions accept integer and Boolean messages.
  Fixed-width integer values retain their normalized value; Booleans render as
  `True` or `False`. Numeric `KeyError` messages are not quoted.
- JVM missing dictionary keys raise catchable `KeyError`. String keys and
  explicit string messages preserve Python quoting and Unicode escapes,
  including the distinction between no argument and an empty string.
  Printability uses shared, pinned Unicode data across JVM and Android hosts.
- JVM synchronous context managers support nested cleanup, suppression,
  failed entry/binding, and returns or loop exits. Application `bool | None`
  values retain their distinct nullable representation, including `__exit__`
  results. Declared native Java exception classes support typed catches,
  narrowing and forwarding without losing the original throwable.
- JVM compilation supports ordered exception handlers, reraising, lazy
  assertions, and `finally` cleanup across returns and loop exits. Supported
  builtin Python exceptions retain their hierarchy and string messages;
  native Java failures remain catchable through `Exception`/`BaseException`.
- JVM strings support locale-independent `upper()` alongside `lower()`.

- Introduced this changelog. Future releases will record notable features,
  compatibility changes and fixes here.
- Pull-request CI covers Linux, Windows and macOS, including parallel LLVM,
  browser/WebGPU and Android tests, cross-platform package installation, and
  retained failure artifacts. Releases reuse the same validation workflow.
- Experimental native LLVM compilation and execution on Linux, macOS and
  Windows, on x64 and arm64. Shared tests cover executables and Python-loaded
  libraries; the README includes a runnable Python-to-native example.

### Changed

- JVM-controlled bounds, division, shifts, range steps and integer parsing
  now raise catchable Python exception categories. Representation limits use
  `OverflowError` or `MemoryError`; unrelated Java API errors remain native.
- JVM-raised Python exceptions now use generated Python-hierarchy classes,
  replacing the previous Java `RuntimeException`, `IllegalArgumentException`,
  and `AssertionError` mappings. Java callers should catch `Exception` or the
  generated type; Python assertions now extend Java `Exception`, not `Error`.
  Exception class names in JVM stack traces change accordingly.

### Fixed

- JavaScript string slices use Python character offsets rather than UTF-16
  offsets, keeping slices around emoji consistent with indexing and length.
- Typed callbacks whose result is an optional awaitable now accept both
  synchronous and asynchronous functions, including bound methods.
- Native callback invocation declares its storage layout even when no
  concrete callback is constructed, such as in an empty typed registry.
- Suspended native generators and coroutines retain range-loop cursors across
  separate host calls, avoiding early completion or repeated iterations after
  the previous call's temporary arena has been released.
- Native SSR retains reached Python record layouts regardless of package name,
  including navigation responses and dormant live-session fields. Partial
  standard-library models no longer fail on unused unsupported imports, and
  dialog trigger registration does not pull browser callbacks into SSR.
- JVM and LLVM bare reraises in return-path `finally` blocks now use the
  enclosing handler after the departing inner handler has been popped.
- JVM optional exceptions format absent values as `None` without dereferencing
  null. `str()`, f-strings and no-argument `__str__()` preserve present-value
  custom dispatch, single evaluation and implicit string-result validation.
  Python-authored formatters on native Throwable subclasses also participate
  through base views and mixed managed/native unions, without changing Java's
  native message methods.

- JVM nullable-string exception messages render a supplied `None` as Python
  text rather than an empty native message.
- Bare reraises remain valid after handler-local writes and branch narrowing.
- JVM and LLVM context-manager entry results can be optional values without
  crashing shared control-flow analysis.
- JVM executable string results retain UTF-8 encoding on non-UTF-8 consoles.
- Native output preserves UTF-8 and newline bytes across platforms; NaN
  formatting follows Python's sign and percentage rules on macOS too.
- Closing all handles to a native library unloads its code, allowing safe file
  replacement and recompilation without executing an earlier version. Use
  separate output directories for simultaneously loaded revisions.
- Browser test compilation no longer blocks control-connection keepalives;
  disconnected requests release pending results without overlapping builds.
  The runner page is prepared before readiness so cold compilation cannot
  strand the browser on an HTTP timeout page.

### Feature overview

PyJS compiles typed Python to JavaScript for browser applications, with
server-rendered HTML, custom elements, reactive UI and typed client/server APIs.
It also provides WGSL shader generation, JVM/Android tooling and experimental
WebAssembly support.

The upcoming 0.5.0 release introduces the LLVM native target, including compiled
Python data structures, managed memory and native HTML rendering. Target support
covers defined subsets of Python rather than arbitrary CPython programs.
