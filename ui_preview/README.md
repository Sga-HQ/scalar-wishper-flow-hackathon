# Interactive visual preview

Run `node ui_preview/server.mjs` and open `http://127.0.0.1:4173`.
No install, API key, microphone access, remote font or model call is needed.

The opening shows only a muted-plum microphone. Clicking starts a brief Namaste
animation, then a simulated conversation. The microphone shrinks into graphite as
the transcript appears, and captured fields progressively occupy the right side.
On mobile, details follow the persistent transcript. Pause, skip a sample reply,
type a reply, edit a field, change language, review and confirm the sample draft.

English, Hindi and Telugu preview strings are bundled locally. Language switching
preserves transcripts and captured data; labels and sample field values localize.
Manually edited values are retained as written. Typed replies populate the current
question's visual field without AI interpretation. The current simulation is
intentionally separate from `voice_server.py` and the real ADK agent.

`docker compose up --build` serves this preview on port 3000. A `.env` file is
not required and no keys are loaded into the preview container.
