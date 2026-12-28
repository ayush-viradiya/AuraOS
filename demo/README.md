# Aura OS · Web demo

[Open the standalone file](AuraOS.html) on GitHub and select **Download raw file**. Open the downloaded HTML in a recent desktop browser. Everything needed to render the console is inside the file. The repository's access rules apply to downloads.

Start with **Guided tour**, or type a command into the console.

| Input | Result |
| --- | --- |
| `Run Pilot` | Watch a scripted desktop routine. Take control at any time. |
| `Remember the rehearsal is Friday` | Save a fact for this tab. |
| `What do you remember?` | Show session memory. |
| `Open notes` | Edit a virtual file and optionally export plain text. |
| `Mission control` | Generate a briefing from numbered notes. Pause and resume between steps. |
| `Open GitHub and call it “Orbit”, no “Orbit Studio”` | Preview the last quoted name. |
| `Image Studio` | Recolor a generated wallpaper and export PNG. |

The playground covers 68 plugin names, 22 actions and 22 skill packs. **40 entries** open interactive tools, some of which share the same simulator. **72 entries** present scripted examples. The command router matches phrases locally. There is no generative chat service or Python backend.

The sample CPU and memory readings, face matches, messages and device interactions are synthetic. The app has no connection to AuraOS settings or real accounts. Reload to reset the session. Microphone input requires browser support and permission. Some browsers send speech to a recognition service or disable recognition on local files. Voice output uses the available system voices.

## Development

Edit the modular files and open [index.html](index.html) locally. From the repository root, run `python demo/build.py` to regenerate [AuraOS.html](AuraOS.html) with the CSS, JavaScript, logo and notices embedded. Commit both the sources and the regenerated HTML. No packages are needed for the build.

- [app.js](app.js) — command router, tour, simulators and browser tools
- [catalog.js](catalog.js) — curated examples and mappings to shared tools
- [core.js](core.js) — animated reactor and face projection
- [NOTICE.txt](NOTICE.txt) — project attribution and mesh provenance
- [Apache-2.0.txt](Apache-2.0.txt) — MediaPipe license
