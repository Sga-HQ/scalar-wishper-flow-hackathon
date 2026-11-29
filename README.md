# Nagar Sahayak — civic intake agent

## Hackathon Docker startup check

From a fresh checkout, with Docker Desktop or Docker Engine running:

```sh
docker compose up --build
```

Open http://localhost:3000. The main screen and sample preview must work without
creating `.env`. Live AI features should display a missing-key message. Stop the
app with Ctrl+C, then run `docker compose down`.

The GitHub Actions workflow **Docker startup without API keys** performs this
check on a fresh Linux runner: builds the image, starts Compose, verifies the
main screen and UI/audio assets, and checks missing-key responses for voice and
text. It uses no repository secrets and makes no AI requests.
See the [workflow runs](https://github.com/Sga-HQ/scalar-wishper-flow-hackathon/actions/workflows/docker-startup.yml).
The [first verification run](https://github.com/Sga-HQ/scalar-wishper-flow-hackathon/actions/runs/46168967076)
passed on 28 November 2026: clean checkout, Docker image build, Compose startup,
main screen/assets and missing-key responses. Docker is not installed on the
development laptop; this result was verified on a GitHub-hosted Linux runner.
Public hosting is optional under the supplied hackathon rules; this check does
not deploy a live website. The app accepts localhost and its configured deployment hostname.

## Connected website

Run `.\.venv\Scripts\python.exe run_agent.py voice --port 4180` and open
`http://127.0.0.1:4180`. The citizen UI now connects directly to ADK:

- Opening microphone → Namaste → language and conversation mode.
- Native Gemini Live audio, streaming user/assistant transcripts, continuous
  microphone input and interruption-aware playback. Audio goes to Google.
- Validated tool state drives the form; rejected answers never become UI fields.
- Corrections and confirmation are agent turns. The browser never invents a
  receipt or writes directly into validated state.
- Independent spoken and screen languages. Auto mode detects speech and asks
  whether the screen should match; explicit reading preferences take priority.
  English/Hindi/Telugu product strings and every catalogue field label are localised.
  Model-generated display translations are bound to exact accepted source values;
  they never overwrite intake facts. Names, addresses and original user quotations
  preserve their supplied wording. Other-language accuracy is not guaranteed.
- Accepted partial answers are read back for confirmation before the next question.
- Porcelain & Plum and Graphite Dusk palettes, available in Language & appearance.
  Only the appearance choice is remembered locally; language choices are session-local.
- Type instead uses the existing Google/Groq/optional xAI text provider router.
  It is a separate session mode, not native-audio failover. Provider errors do
  not silently switch modes or copy private drafts to another session.
- Explore sample preview works without keys and is explicitly simulated.
  It must be selected explicitly: a failed backend/status request never activates
  sample playback. Sample playback is disabled by default, including if the live
  module fails to initialize.

`docker compose up --build` serves the same connected app on port 3000. The main
screen starts without `.env` or keys; AI actions explain which key is missing.
Compose 2.24+ loads `.env` only when present. Never commit real keys. The actual
image build and keyless startup passed the GitHub Docker check linked above.

Microphone permission is requested only after selecting a live voice language.
Use localhost or HTTPS. The current server accepts localhost and configured deployment hostnames, allows one
session at a time and ends it after ten minutes. Restart/disconnect deletes the
server session. On failure, the browser retains its visible snapshot for reading;
refreshing clears it. There is no municipal submission or persistent storage.

The older standalone visual server is for sample UI development only. The
connected app should be started with the Python command above.

## What is implemented

- 24 complaint and 15 application-preparation templates with source URLs.
- Local-language conversational instructions in `civic_agent/instructions.txt`.
- Mandatory/optional field definitions in `civic_agent/catalog.py`.
- Deterministic validation, session-local intake, corrections and review.
- Confirmation is required in a new user turn after review; edits invalidate it.
- No photos, file uploads, identity scans, payments or municipal submission.
- Connected citizen interface with native Gemini Live microphone capture,
  voice-activity detection and interruption-aware audio playback.
- Application templates prepare information only: official documents remain
  outside this prototype. All templates are prototype requirements, not verified
  nationwide government forms. A `DEMO-` reference is never a municipal number.

## Run on this laptop

An existing ADK 2.11.0 installation was found in the workshop environment. This
workspace's ignored `.venv` points to its packages without modifying the workshop.

```powershell
.\.venv\Scripts\python.exe run_agent.py check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe run_agent.py web
```

Open `http://127.0.0.1:8000` and select `civic_agent`. This is the ADK developer
interface for testing, not the final citizen UI. It can open without credentials;
AI conversations need a configured key. Do not enter personal data in test runs.

Create a root `.env` from `.env.example` and set `GOOGLE_API_KEY` and/or
`GROQ_API_KEY` locally. Optional `XAI_API_KEY` is for xAI Grok, a separate provider.
Do not put keys in chat, source control or browser code. Configuration is loaded
from this project's `.env`, not the workshop's credentials. The default model is
`gemini-flash-latest` for Google text/tool testing, `openai/gpt-oss-20b` for Groq,
and `grok-4.7` for optional xAI;
access depends on your provider accounts. Both model IDs are configurable.

## Fresh installation elsewhere

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_agent.py web
```

The ADK requirement is pinned to the version inspected on this laptop. This
environment's package download failed, so a fresh online installation has not
been verified here. The local workshop package link is not portable or committed.

## Tools and field policy

`list_services`, `get_requirements`, `update_intake`, `clear_answer`,
`get_intake_status`, `prepare_review`, `finalize_prototype`, and `reset_intake`
are attached to the agent. `update_intake` batches supplied fields into one call
and returns a review when complete. It uses `select_service` and `record_answer`
internally, preserving per-field validation without a model round trip per field.

Every intake requires name, state, city/town, locality, exact issue/premises
location, description, and its selected category's required fields. PIN, phone,
email and duration are optional. Follow-up requires a prior reference. An unknown
required field blocks completion; optional fields can be omitted. Names allow
Unicode scripts, initials and a single name. Phone and PIN formats accept local
decimal digits. PIN locality, identity, ownership and factual accuracy are NOT
independently verified. The model assesses answer relevance; code enforces shape,
required fields and review state. No prompt can guarantee perfect semantic checks.

## Provider availability and fallback

`AI_PROVIDER_ORDER=groq,gemini` chooses the priority on this laptop. Only providers with configured
keys are eligible; either one works alone. No requests are made just to check
credit balances. On an authentication/access error, exhausted quota, timeout or
service error, the router tries the other configured provider. The failing
provider cools down for 60 seconds before becoming eligible again. Each provider
attempt has a 45-second outer limit. SDK retries are disabled; the Groq adapter
honours short provider-supplied 429 refill delays (seconds or milliseconds), up
to two retries with a maximum 20-second wait each, within the outer timeout.
Malformed requests and programming errors do not trigger fallback. Safety
refusals are not retried with another model. A complete model output is buffered
before being handed back to ADK to avoid executing a partial failed tool call.

The same conversation, tools and instructions go to the fallback, so configured
Google, Groq and optional xAI services may receive conversation data. There is no key or
account pool, and no quota-bypassing rotation. Intake state belongs to ADK rather
than either provider. If all providers are unavailable, the error callback returns
a generic message without deleting the intake or leaking exception contents.

## Native voice development test

```powershell
.\.venv\Scripts\python.exe run_agent.py voice --port 8000
```

Open `http://127.0.0.1:8000`, start the microphone, then speak. Set a Google key
locally and `CIVIC_LIVE_MODEL` to a compatible model available to your project
(default `gemini-3.8-live`). The microphone mode uses native Gemini, NOT the text-provider
router, and makes no claim of Grok audio failover. Type instead selects the text
provider router through the same citizen interface. It allows one local connection at a time and ends it after ten minutes.

ADK BIDI mode keeps audio flowing both ways. Automatic voice-activity detection
uses START_OF_ACTIVITY_INTERRUPTS. The microphone does not stop while the model
speaks. On an interrupted event, the browser stops current and queued audio.
Echo cancellation is requested; headphones may improve the test environment.
Actual acoustic accuracy, latency and model access require a live microphone test.

Tools use finished server-side input transcription events as evidence for live
audio. Partial speech and assistant output cannot supply field evidence. Live
user turns have distinct identities even inside one long ADK invocation, allowing
a later spoken confirmation while rejecting reuse of an earlier 'yes'. An
interrupted review requires a fresh summary before confirmation. Raw audio with
no finished transcript cannot store fields. No transcription is fabricated.

The local harness checks WebSocket origin and exposes no API keys to the browser.
Audio is sent to Google while connected; it is not saved by this server. Sessions
are in memory and deleted on disconnection, including their draft. Resumption and
native-audio provider failover are not implemented. The text provider router
remains available through the standard `web`/`chat` commands.

Run playback/worklet tests with `node --test tests/playback.test.mjs`.

## Data and failure behaviour

The web launcher uses in-memory sessions and artifacts: drafts and conversation
history disappear when it stops. No custom database, export or permanent complaint
storage is implemented. Other ADK launch commands may retain conversation events
locally; clearing intake does not delete that history.
Never expose ADK web publicly as the citizen app. Authentication, session isolation
at the HTTP boundary, request limits and consent controls belong in that app.
Provider errors give a generic message without embedding credentials. Gemini/xAI
fallback is implemented and tested offline; native audio fallback is not. Live
checks confirmed Groq text generation and Gemini Live audio generation. A later
full tool-driven Groq case exposed an ADK/LiteLLM reasoning-history incompatibility,
fixed by `groq_model.py`. Testing the replacement GPT-OSS 20B then reached the
account's 8,000-token-per-minute limit; Groq full-conversation cases have not passed.
Gemini text checks returned 503. No successful end-to-end microphone interruption
test is claimed.

## Live verification

Observed successful Gemini Live cases are saved in `verification/voice/`:
complete draft + explicit confirmation, invalid answers, name/location correction,
Hindi field capture, English-to-Hindi switching, refusing to skip required fields,
and actual synthesized-audio input with a mid-response interruption and correction.
The ordinary workflow cases send synthetic text into the native Live session and
check generated audio plus ADK state; the audio case sends generated PCM and checks
input transcription and an interruption event. No real microphone/accent quality,
all-language accuracy, load reliability or all 39 templates is claimed verified.
The invalid-answer file records an earlier observed run; other files are written
by the test scripts. An earlier Hindi run found a rejected quote and redundant
state question; the stricter saved run captured all required fields after fixing
the evidence guidance. The language-switch case recovered from a rejected quote.

These are opt-in, real API tests and may consume provider quota:

```powershell
.\.venv\Scripts\python.exe live_voice_cases.py --live --case complete_and_confirm
.\.venv\Scripts\python.exe live_audio_case.py --live
```

References: [ADK LiteLLM connector](https://adk.dev/agents/models/litellm/),
[xAI connector](https://docs.litellm.ai/docs/providers/xai),
[xAI models](https://docs.x.ai/developers/models).

## Connected UI verification (28 November 2026)

59 offline agent/server tests and two Node audio tests passed. Tests include
keyless startup, private-file protection, same-origin WebSockets, forged-state
rejection, intermediate Live completion markers and revision-bound confirmation.
`verification/integration.json` records a real native Gemini WebSocket run:
seven required fields, Ravi → Anu correction, new review and explicit confirmation,
with 134 audio chunks. Input was fictional typed fixtures into the native voice
transport; this does not verify physical microphone/accent quality. The browser's
real text mode was also checked for capture, review and server-confirmed receipt. Docker was not available.

To repeat the API smoke test against port 4180 (consumes provider quota):
`python live_integration_check.py --live`.

## Preference and visual polish verification

The latest suite covers independent language controls, current-user evidence for
screen changes, stale or incomplete display translations, all 89 catalogue field
labels in three interface languages, and the read-back step. The opt-in native
voice test `python live_preferences_check.py --live` passed Hindi speech with
English display, explicit Hindi display switching, translated field coverage and
read-back confirmation. Results are in `verification/language-preferences.json`.
UI captures under `ui_preview/screenshots/` compare the actual implemented palettes
using a clearly labelled sample conversation. Mobile Hindi layout was checked at
390px wide without horizontal overflow. Physical microphone quality and Docker
image execution still require hands-on verification.

Final polish checks: 66 offline tests and 2 audio tests passed. The bilingual live
check also verified the read-back confirmation question before the next field.

`set_language_preferences` and `update_display` bridge spoken choices to the UI.
Provider failures use localisable status codes rather than untranslated replies.


## Civic flow repairs (28 November 2026)

Natural reading preferences such as “Hindi mein dikhao” and “I cannot read
English” (with an established Hindi preference) can change the interface without
a prescribed command. Speech and reading preferences remain independent; the
interface currently supports English, Hindi and Telugu.

City and optional PIN lookups use a bounded, cached third-party postal API.
Suggestions need a fresh user confirmation; postal districts never silently
replace city/locality. The PIN is asked once and can be skipped. Lookup failure
falls back to asking manually. Postal areas do not verify municipal jurisdiction.
See [postal API documentation](https://www.postalpincode.in/Api-Details).

The receipt is an explicit simulated submission, with a likely functional
department and no government transmission. Actual local routing is unverified;
functional examples follow [GCC complaints](https://chennaicorporation.gov.in/gcc/complaints/).
Unchanged answers and repeated reviews are idempotent. Programming requests are
redirected to civic intake.

Native audio is buffered until its transcription substantially matches the
approved spoken reply. A bounded repair and exact-text Google speech fallback
can add latency and API cost. If unavailable, unverified speech is withheld and
the visible draft remains. This is a similarity check, not a guarantee that every
spoken detail is correct. Browser interruption stops queued audio; microphone
capture continues while speech plays. CIVIC_TTS_MODEL selects the fallback model.
See [Google speech generation](https://aistudio.google.com/docs/speech-generation).

84 offline tests and 2 Node audio tests passed, including exact-text fallback,
keyless startup, scope restrictions, implied preferences, postal confirmation and
simulated routing. Live checks use fictional typed turns in the native voice
transport, not a physical microphone. Run `python live_civic_fixes.py --live`
against port 4180 to repeat them (uses configured API quota). Earlier live runs
also exposed intermittent tool omissions; successful individual cases do not
establish production reliability. Docker execution remains unverified locally.


## Render deployment

Deploy this repository as a Docker Web Service. Render automatically supplies
`RENDER_EXTERNAL_HOSTNAME`, which the app adds to its exact hostname allowlist.
No manual hostname setting is needed for the default Render URL. For a custom
domain, set `ALLOWED_HOSTS` to comma-separated exact domain names, without a
scheme, port, path or wildcard. Cross-origin WebSocket requests stay blocked.
Do not set Render's automatic hostname variable to the blank local example value.

The container listens on `0.0.0.0` and the runtime `PORT` environment variable.
Docker Compose still sets port 3000; Render can supply its own port. Leave the
Docker command override empty so the image's startup command is used. Use `/`
for the health check. Add API keys only in the Render dashboard environment
settings; the main screen also starts without keys. One active session per
process and the ten-minute session limit still apply.


## Read-back, receipts and measured latency (29 November 2026)

Collection replies use saved accepted facts for read-back before asking another
missing question. Completed review responses include all accepted values and
require a fresh confirmation. A confirmed demo produces its real `DEMO-` token,
the intended functional department and a thank-you message, explicitly stating
that no government submission occurred.

In voice mode, answer text is queued until approved speech arrives. While waiting,
the interface says it is preparing a voice reply. This fixes premature text display;
it does not make model/audio generation instant. A stalled turn now fails visibly
after 45 seconds rather than waiting indefinitely. A speech mismatch goes directly
to exact-text fallback, without a redundant native regeneration attempt.

After closing audio finishes, the interface clears the current conversation and
returns home for the next person. The home screen's demo receipt history stores
up to 20 reference/department/time records on the device, without names or addresses.
Receipt history is not a municipal tracking system.

90 Python tests and 8 Node tests passed. The retained implementation passed ten
real API turns, including eight name corrections, with correction audio starting
in 4.08–4.80 seconds. A warm hosted baseline showed approximately four seconds
between answer text arriving and audio arriving. Complete-review and closing
responses remain slower: the final local real-API completion run recorded 18.64
and 15.66 seconds to first audio respectively. This is still a latency limitation.
The two-minute report was not reproduced; it is not dismissed as normal.

Evidence: `verification/latency-after.json`, `verification/latency-hosted-before.json`,
`verification/completion-real-api.json`, and the opt-in real API test
`python scripts/live_latency.py --live --extra-corrections 6`. These tests use
fictional typed input in the native voice transport. Synthesized-audio input and
interruption also passed separately. No physical microphone/noise quality or
many-user load capacity is claimed; the service still permits one active session.
An immediate-speech experiment failed correction/interruption checks and was
removed; its failure remains in `verification/latency-exact-speech.json`. Browser
automation was unavailable for the final visual check; text/audio gating, receipt
history and return-home timing were checked with actual controller code in Node.
