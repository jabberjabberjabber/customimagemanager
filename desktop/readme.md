# Desktop app

The web page's layout in a native window (DearPyGui), onto a customimagemanager
server. It is a front end only: the library, metadata, models and modules all
stay in the server, and the window talks to the same HTTP API the page uses.

```
./run_desktop.sh                          # Windows: run_desktop.bat
./run_desktop.sh --url http://nas:8000    # a server on another machine
./run_desktop.sh --keep-server            # leave the local server running after closing
./run_desktop.sh --api-key cim_...        # sign in with a key (Settings > API keys)
```

`run_desktop.sh` installs `requirements-desktop.txt` (dearpygui) the first time.
The portable release has it installed already (packaging/README.md).

## The automatic server

On start the app looks for a server at the URL (default: the last one used, else
`http://127.0.0.1:8000`):

- one answers: the app attaches to it and leaves it alone when it closes;
- none answers and the URL is this machine: the app starts one the way `run.sh`
  does (module dep check, stale native build check, `manager.py --host 127.0.0.1
  --port N`), with the install's venv or the portable release's own Python. It
  waits as long as that server runs, showing the last line of its log: a big
  library on a slow disk can take minutes to re-index before the server answers.
  Only the server exiting ends the wait. It stops the server when the window
  closes (Server > Keep the local server running on exit, or `--keep-server`).
  The output goes to `logs/desktop_server.log` (Server > Server log);
- the URL is another machine: the app only connects.

A fresh install has no accounts: the sign-in window says so, and the name and
password entered become the first admin, as on the web login page.

## The window

The same three columns as the web page, resized by dragging the bars between them:

- **Left** (`gallery.py`, templates/partials/left_pane.html): the header, the
  left tabs (Gallery, Albums) and the gallery.
  - Folder breadcrumb with the folder tree and "Include subfolders". A folder
    with no files of its own shows its subfolders' files.
  - Search, with the quick filters.
  - The bulk bar for the selection (tag, untag, album, delete, the modules' bulk
    buttons), upload, and select all.
  - A masonry grid that keeps each picture's shape. It loads page after page as
    you scroll (no 200-per-page stop) and keeps only what is near the screen in
    memory. Click opens, Ctrl+click toggles, Shift+click extends.
- **Centre** (`viewer.py`, _viewer_macro.html): the open file fitted to the pane
  with its region boxes. Click a box to edit it, toggle the boxes, use the
  modules' viewer buttons. Video plays in the system player.
- **Right** (`controls.py`, controls_pane.html): the controls tabs. The Editor
  tab has, in the page's order:
  - the file's actions and its albums, and the flag banner;
  - regions (rename, confirm, delete, region tags and description);
  - tags (confirm the suggested ones) and the description, saved a moment after
    the last edit;
  - the AI picker, the modules' AI tools, and Reconcile.

Keys, as on the page: Left / Right / Home / End move through the gallery (past
the last loaded file the next page loads), Delete deletes the selection or the
open file, Escape clears the selection, F5 reloads.

## How modules show up here

Anything a module declares in Python is drawn with no code of its own:

| declared with | appears in |
|---|---|
| `host.add_settings_field` / `add_settings_tab` | Settings, on the tab's page (pane `"module"`: a page per module) |
| `host.add_user_setting` | Settings > User settings |
| `host.add_settings_section` | Settings, on its pane's page (status view, actions, polling) |
| `host.add_button` | its area: `header_tools`, `editor_actions`, `description_tools`, `ai_tools`, `viewer_toggles`, `gallery_bulk`, `album_tools`; `on_done="show_files"` fills the gallery, a `web_call` button (a module's own web dialog) opens the web app |
| `host.add_tile_badge` | a badge on the gallery tile |
| `register_controls_pane` (tab) | a controls tab |

What a module draws with its own JS (its controls tab's body, the music and
video players, the comic reader, the map, the pipeline graph, the model picker)
has no desktop equivalent yet. Those tabs say so, and Server > Open the web app
opens the same server in the browser.

## Layout of the code

| file | what | GUI? |
|---|---|---|
| `client.py` | session (cookie + CSRF, or API key), JSON / bytes helpers, bulk job follow-up | no |
| `server.py` | find, start, stop the local server | no |
| `schema.py` | API payloads -> widget and status specs | no |
| `layout.py` | masonry, visible tiles, hit tests, arrow-key order, region boxes | no |
| `imaging.py` | image bytes -> texture buffers | no |
| `app.py` | the window: columns, keys, sign-in, Settings, Modules | yes |
| `gallery.py` / `viewer.py` / `controls.py` | the left, centre and right columns | yes |

Tests: `tests/test_desktop.py`, including the window's own code run against the
test app with no screen (the normal suite; it skips when dearpygui is missing).