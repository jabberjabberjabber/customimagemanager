# Desktop app

A native window (DearPyGui) onto a customimagemanager server. It is a front end
only: the library, metadata, models and modules all stay in the server, and the
desktop app talks to the same HTTP API the web page uses.

```
./run_desktop.sh                          # Windows: run_desktop.bat
./run_desktop.sh --url http://nas:8000    # a server on another machine
./run_desktop.sh --keep-server            # leave the local server running after closing
./run_desktop.sh --api-key cim_...        # sign in with a key (Settings > API keys)
```

`run_desktop.sh` installs `requirements-desktop.txt` (dearpygui) into the venv the
first time. The machine showing the window needs only that, Pillow and numpy.

## The automatic server

On start the app looks for a server at the URL (default: the last one used, else
`http://127.0.0.1:8000`):

- one answers: the app attaches to it and leaves it alone when it closes;
- none answers and the URL is this machine: the app starts one, the way `run.sh`
  does (module dep check, stale native build check, `manager.py`), bound to
  127.0.0.1 only (`manager.py --host 127.0.0.1 --port N`), and stops it when the
  window closes (Server > Keep the local server running on exit, or
  `--keep-server`, to keep it). Its output goes to `logs/desktop_server.log`
  (Server > Server log);
- the URL is another machine: the app only connects.

A fresh install has no accounts: the sign-in window says so, and the name and
password entered become the first admin, as on the web login page.

## What is there

- Library: folders, albums and library sections; search (every token the web
  search takes) and the quick-filter chips; paging.
- Gallery grid with thumbnails; click, Ctrl+click, Shift+click selection; bulk
  tag / untag, add to album, delete.
- Viewer: the image, description and tags editor, favourite, star rating, all
  metadata, open the original in the system's default app, full-size view.
- Upload files or a whole folder into the open folder (the same code as
  `upload.py`: chunked sessions, retries, duplicate detection).
- Settings: User settings, every settings page and field modules declare, the
  status / action sections, and the Info page.
- Modules: turn modules on and off; restart the local server to apply.

## How modules show up here

Anything a module declares in Python is drawn by the desktop app with no code of
its own:

| declared with | appears in |
|---|---|
| `host.add_settings_field` / `add_settings_tab` | Settings, on the tab's page (pane `"module"`: a page per module) |
| `host.add_user_setting` | Settings > User settings |
| `host.add_settings_section` | Settings, on its pane's page (status view, actions, polling) |
| `host.add_button(needs="file")` | the viewer's Tools |
| `host.add_button(needs="selection")` | the bulk bar under the search box |
| `host.add_tile_badge` | text under the gallery tile |

So the way to make a feature reach the desktop (and any later front end) is to
declare it through those host calls rather than write a module JS file for it.
`tests/test_desktop.py` fails when a module declares a field kind the desktop
renderer cannot edit.

UI that a module builds in its own JS (`host.add_asset`, `register_*_pane`:
the box / region editor, the music and video players, comic reader, the model
picker, map, pipeline graph, ...) has no desktop equivalent yet; Server > Open
the web app opens the same server in the browser for those.

## Layout of the code

| file | what | GUI? |
|---|---|---|
| `client.py` | session (cookie + CSRF, or API key), JSON / bytes helpers, bulk job follow-up | no |
| `server.py` | find, start, stop the local server | no |
| `schema.py` | API payloads -> widget and status specs | no |
| `imaging.py` | image bytes -> texture buffers | no |
| `app.py` | the DearPyGui window | yes |

Only `app.py` imports DearPyGui. A different toolkit (or a phone-sized layout)
reuses the other four as they are.