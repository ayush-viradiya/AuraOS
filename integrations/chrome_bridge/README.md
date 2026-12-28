# JARVIS Chrome Bridge (Windows)

This optional Manifest V3 extension lets JARVIS inspect **tab titles and URLs**,
close or navigate a specific tab, and inspect or click page controls on request.
With tab access it can also read labeled checkboxes for a task draft. The app
binds its temporary authenticated bridge to `127.0.0.1`. Chrome
Native Messaging restricts the host to the extension ID entered during setup.

For an existing unpacked install, reload the extension after updating its
source. Focus the intended regular Chrome tab and click the extension icon
to grant access before asking AuraOS to scroll through the checklist.
The reader starts at the current position, checks up to five overlapping
views, and tries to restore the scroll position if the page is still focused
and unchanged. It skips nested frames and cannot scroll inner panels.
The packaged CRX does not include these source changes.

## Install

1. In Chrome, open `chrome://extensions` and enable **Developer mode**.
2. Select **Load unpacked** and choose this `chrome_bridge` folder.
3. Copy the extension ID displayed by Chrome.
4. If PyInstaller is not already in JARVIS's Python environment, install it:
   `python -m pip install pyinstaller`
5. From the repository root, run:
   `python integrations\chrome_bridge\setup_host.py`
6. Paste the extension ID when prompted and type `INSTALL` to register the
   per-user Native Messaging host. Restart Chrome and JARVIS.

The host executable and its manifest are written under
`%LOCALAPPDATA%\AuraOS\JarvisChromeBridge`, not into the repository.
JARVIS reports the bridge as unavailable rather than pretending it can inspect
tabs when Chrome or the extension is disconnected.

## Limitations

- The extension sees the Chrome profile where it is installed; other profiles
  do not share its tab inventory. Use one profile at a time; the bridge keeps
  one active Native Messaging connection.
- Incognito tabs are excluded.
- Tab metadata is read on demand. Page content remains available only through
  JARVIS's existing foreground screen inspection.
