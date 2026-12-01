"""! @file
@brief The desktop front end: a DearPyGui window onto a customimagemanager server.

The desktop app holds no library logic of its own. It talks to the same HTTP API
the web page uses, and starts a private server on 127.0.0.1 when none is running
(server.py). What modules declare in Python (settings fields, settings sections,
buttons; modules/host.py) arrives as data from /api/modules and /api/module_ui and
is drawn here by one generic renderer (schema.py turns it into widget specs,
app.py and its panes draw them), so a module that only declares its UI shows up in the desktop
app with no desktop-specific code.

Layers, so the GUI toolkit can be swapped without touching the rest:
    client.py   HTTP session (cookie + CSRF, or an API key); no GUI
    server.py   find, start and stop the local server; no GUI
    schema.py   API payloads -> plain widget / status specs; no GUI
    layout.py   gallery masonry, hit tests, arrow-key order, region boxes; no GUI
    imaging.py  image bytes -> RGBA pixel buffers for textures; no GUI
    app.py      the DearPyGui window: the web page's three columns, keys, sign-in,
                Settings, Modules; gallery.py / viewer.py / controls.py are the
                left, centre and right columns
"""