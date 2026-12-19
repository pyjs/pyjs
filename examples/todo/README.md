# Tasks

Try renaming a task in the browser while a phone checks it off offline.
Both clients send edits to Django instead of replacing the entire task.

From a checkout with the development dependencies installed, run:

```bash
python -m pyjs_examples.todo
```

Open <http://127.0.0.1:8000/>. For a release installation, use the
`pyjs-examples[todo]` extra. The server prints the generated JavaScript
size and its gzip size, excluding styles and source maps.

In another terminal, with the Android SDK and an emulator configured, run:

```bash
python -m pyjs_examples.todo --android
```

The emulator connects to the host at `10.0.2.2:8000`. The development
build allows cleartext HTTP only for that host.

1. In the browser, add **Buy milk** and press **Sync**. On Android, press
   **Sync** to fetch it.
2. Check the task on Android. Leave that change pending. You can stop the
   server, try syncing, and restart it to see how retries work.
3. In the browser, rename the task to **Buy oat milk** and sync.
4. Sync on Android, then in the browser. Both should show **Buy oat milk**
   checked off.

## How the edits combine

[tasks.py](tasks.py) applies an edit by task ID. A rename changes only the
title. A completion changes only the checkbox. When two edits change the
same field, the later one in server order wins. A late edit to a deleted
task is ignored.

[sync.py](sync.py) defines the typed API, pending edits and replay logic.
[web.py](web.py) uses browser local storage. [android.py](android.py)
uses Android shared preferences. [models.py](models.py) saves a batch in
a Django transaction. Retrying an edit with the same ID does not apply it
again.

This is a local demo with a single shared list and no accounts. Use one
tab per browser profile. Load the page before going offline. Sync is manual
and returns the entire edit history. The SQLite database defaults to
`build/todo/tasks.sqlite3`; set `PYJS_TODO_DB` to choose a different file.

Keep task titles short and sync regularly. The demo sends all pending edits
in a single request. If that request exceeds Django's default 2.5 MiB limit,
sync will keep failing. Deleting a task queues another edit and leaves the
original title in the batch.

## Native replay

With Clang installed, compile the same task logic into a local executable:

```bash
pyjs build --target native pyjs_examples.todo.native -o replay
./replay
```

On Windows, run `.\replay.exe`. [native.py](native.py) replays a fixed set
of edits and prints `[x] Buy oat milk`. It does not contact Django.

## Tests

[The shared checks](tests/test_sync.py) run under CPython, in the browser
and on Android. The native test runs the task checks without the JSON layer.

```bash
pytest -q examples/todo tests/native/test_todo.py
pytest -q examples/todo -m pyjs_web --pyjs-target=web
pytest -q examples/todo -m pyjs_android_jvm \
  --pyjs-target=android --pyjs-android-runtime=robolectric
```
