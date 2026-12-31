# Claw flow

Skills-only grading for the GDE Claw plugin. `deck_engine/studio/gdeclaw_plugin/harness.py` is the same pass bar the studio repair loop is judged by. It imports neither the engine nor the network. No private originals are required.

1. Install. Double-click `deck_engine\studio\gdeclaw_plugin\install-claw.cmd`. It uses GDE Claw's own Python, copies the plugin, skills and style list into `%USERPROFILE%\.gdeclaw\plugins\deck-studio`, and records `DeckStudio.exe` when that file sits beside the command or in Downloads. Quit Claw and open it again, then press Deck. Paste the key into the environment on that PC. This repo's developers can instead run `.venv\Scripts\python.exe -m deck_engine studio`.
2. Connect. Run the probe in `docs/CONNECT-OUTSIDE.md` before a model run. `vpn_or_dns` or `mismatch` is fixed there. Do not start a deck until the probe is ready or you accept the no-model layout.
3. Skills-only run. No zip of originals. Use `skills_only_request()`. The studio lays the deck out. Customer files stay off the public DeepSeek API.
4. Grade. Pass the studio report dict to `grade()`, or POST it to `/api/deck-studio/grade` as `{"report", "minutes", "text"}`. GET `/api/deck-studio/harness` returns the skills-only brief and the gates. A deck passes only when `pass` is true (0 fails, 0 untraced, 0 leaks, score >= 80, no `{{` left, under 10 minutes).
5. Record. Keep the grade JSON (states and numbers only). That is the measurement. Do not upload originals with NetieUploader. Originals stay on the tailnet library.
6. Plugin update. On every Claw start the plugin re-hooks the console and copies a newer source from the deck-engine tree. A Claw update can wipe the injected page; the next start puts the Deck button back. If the copy is locked, restart Claw.
