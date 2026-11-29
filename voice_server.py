"""Citizen UI and same-origin, session-isolated ADK voice/text transport."""
import asyncio
import base64
import json
import os
from pathlib import Path
import re
import secrets
import time

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.runners import Runner
from google.adk.agents.run_config import RunConfig
from google.adk.sessions import InMemorySessionService
from google.genai import types

from civic_agent.voice import build_voice_agent, voice_run_config
from civic_agent.catalog import PROFILES, fields_for
from civic_agent.tools import STATE_KEY
from civic_agent.scope import programming_request, SCOPE_CONTROL, REDIRECT
from civic_agent.voice_protocol import TurnOutputGate, VerifiedSpeechBuffer
from civic_agent.location import LOCATION_KEY
from civic_agent.routing import suggested_department
from civic_agent.tts import synthesize_spoken
from civic_agent.presentation import PREFERENCES_KEY, DISPLAY_KEY, SCREEN_LANGUAGES, SPOKEN_LANGUAGES
from google.adk.events import Event, EventActions

ROOT = Path(__file__).parent
STATIC = ROOT / "voice_client"
UI = ROOT / "ui_preview" / "dist"
REPLY_TIMEOUT_SECONDS = 45
LANGUAGES = {"auto": "the language the resident speaks; ask briefly if unclear",
             "en": "English", "hi": "Hindi", "te": "Telugu"}


def event_messages(event) -> list[dict]:
    if event.interrupted:
        return [{"type": "interrupt"}]
    messages = []
    for kind, transcript in [("user_transcript", event.input_transcription),
                             ("agent_transcript", event.output_transcription)]:
        if transcript and transcript.text:
            messages.append({"type": kind, "text": transcript.text,
                             "finished": bool(transcript.finished)})
    for part in (getattr(event.content, "parts", None) or []):
        if part.text and not part.thought and not event.output_transcription:
            messages.append({"type": "agent_transcript", "text": part.text, "finished": True})
        blob = part.inline_data
        if blob and blob.data and (blob.mime_type or "").startswith("audio/pcm"):
            match = re.search(r"rate=(\d+)", blob.mime_type or "")
            messages.append({"type": "audio", "data": base64.b64encode(blob.data).decode(),
                             "sample_rate": int(match.group(1)) if match else 24000})
    if event.turn_complete:
        messages.append({"type": "turn_complete"})
    return messages


def intake_message(record):
    """Project trusted tool state; never expose review tokens or user evidence."""
    record = record or {}
    profile_id = record.get("profile_id")
    profile = PROFILES.get(profile_id)
    definitions = fields_for(profile_id) if profile else {}
    answers = record.get("answers", {})
    missing = [key for key, field in definitions.items() if field.required and not answers.get(key)]
    receipt = record.get("receipt")
    return {"type": "intake", "profile_id": profile_id,
            "title": profile.title if profile else "",
            "answers": {k: v for k, v in answers.items() if k in definitions},
            "suggested_department":suggested_department(profile_id) if profile else None,
            "pin_decision_pending":not answers.get('pin_code') and record.get('pin_status')!='skipped',
            "fields": [{"key": k, "question": f.question, "required": f.required} for k, f in definitions.items()],
            "missing_required": missing, "revision": record.get("revision", 0),
            "review_ready": bool(profile and not missing and record.get("review")),
            "receipt": {"reference": receipt["reference"], "official_submission": False,
                        "mock_sent":bool(receipt.get('mock_sent')),
                        "suggested_department":receipt.get('suggested_department') or suggested_department(profile_id)} if receipt else None}


def create_voice_app() -> FastAPI:
    from civic_agent.agent import root_agent
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    allowed_hosts = ["localhost", "127.0.0.1", "testserver"]
    # Render supplies this at runtime; never trust a hostname from a request.
    configured_hosts = os.getenv('ALLOWED_HOSTS', '').split(',') + [os.getenv('RENDER_EXTERNAL_HOSTNAME', '')]
    for value in configured_hosts:
        hostname = value.strip().lower()
        if not hostname:
            continue
        if len(hostname) > 253 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in hostname.split('.')):
            raise ValueError('Configure exact hostnames only, without schemes, paths, ports or wildcards')
        if hostname not in allowed_hosts:
            allowed_hosts.append(hostname)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    sessions = InMemorySessionService()
    active = set()

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; worker-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'")
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
        return response

    @app.get("/")
    async def index():
        return FileResponse(UI / "index.html")

    @app.get("/styles.css")
    async def styles():
        return FileResponse(UI / "styles.css")

    @app.get("/app.js")
    async def script():
        return FileResponse(UI / "app.js")

    @app.get("/live.js")
    async def live_script():
        return FileResponse(UI / "live.js")

    @app.get("/locales.js")
    async def locales_script():
        return FileResponse(UI / "locales.js")

    @app.get('/history.js')
    async def history_script():
        return FileResponse(UI / 'history.js')

    @app.get("/status")
    async def status():
        return {"configured": bool(os.getenv("GOOGLE_API_KEY", "").strip()),
                "text_configured": any(os.getenv(k, "").strip() for k in ("GOOGLE_API_KEY", "GROQ_API_KEY", "XAI_API_KEY")),
                "model": os.getenv("CIVIC_LIVE_MODEL", "gemini-3.8-live"),
                "languages": list(LANGUAGES)}

    async def conversation(socket: WebSocket, native_voice: bool):
        host = socket.headers.get("host", "")
        origin = socket.headers.get("origin")
        if origin not in {"http://" + host, "https://" + host} or host.split(":")[0] not in set(allowed_hosts):
            await socket.close(code=1008)
            return
        await socket.accept()
        language = socket.query_params.get("language", "auto")
        screen_language = socket.query_params.get('screen', language if language != 'auto' else 'en')
        if language not in LANGUAGES or screen_language not in SCREEN_LANGUAGES:
            await socket.close(code=1008)
            return
        configured = bool(os.getenv("GOOGLE_API_KEY", "").strip()) if native_voice else any(
            os.getenv(k, "").strip() for k in ("GOOGLE_API_KEY", "GROQ_API_KEY", "XAI_API_KEY"))
        if not configured:
            await socket.send_json({"type": "error", "code":"key_not_set", "text": "Google key not set. Configure it locally before starting voice." if native_voice else "AI key not set. You can explore the sample preview."})
            await socket.close()
            return
        if active:
            await socket.send_json({"type": "error", "code":"busy", "text": "Another local session is active. End it first."})
            await socket.close()
            return
        preferences = {'spoken_language':language,'screen_language':screen_language,
                       'screen_confirmed':language != 'auto' or 'screen' in socket.query_params}
        ident = secrets.token_hex(16)
        active.add(ident)
        queue = LiveRequestQueue()
        output_gate = TurnOutputGate()
        speech_buffer = VerifiedSpeechBuffer()
        speech_retry = 0
        reply_started = None
        tasks = []
        created = False
        try:
            agent = build_voice_agent().model_copy(update={"on_model_error_callback": None}) if native_voice else root_agent
            base_instruction = str(agent.instruction)
            def session_instruction(context):
                current = context.state.get(PREFERENCES_KEY, preferences)
                return base_instruction + '\nCURRENT SESSION LANGUAGE PREFERENCES: ' + json.dumps(current) +                     '\nUse these independently. Never treat a preference or greeting as civic field evidence.'
            agent = agent.model_copy(update={"instruction": session_instruction})
            runner = Runner(agent=agent, app_name="civic_agent", session_service=sessions)
            await sessions.create_session(app_name="civic_agent", user_id=ident, session_id=ident,
                                          state={PREFERENCES_KEY:preferences})
            created = True
            text_turns = asyncio.Queue(maxsize=4)

            async def receive():
                nonlocal speech_retry, reply_started
                while True:
                    message = await socket.receive()
                    if message["type"] == "websocket.disconnect":
                        return
                    raw = message.get("bytes")
                    if raw is not None:
                        if not native_voice or not raw or len(raw) > 32768 or len(raw) % 2:
                            await socket.close(code=1009)
                            return
                        queue.send_realtime(types.Blob(data=raw, mime_type="audio/pcm;rate=16000"))
                    elif message.get("text"):
                        if len(message["text"]) > 8192:
                            await socket.close(code=1009)
                            return
                        payload = json.loads(message["text"])
                        if isinstance(payload,dict) and payload.get('type')=='playback_interrupted':
                            session=await sessions.get_session(app_name='civic_agent',user_id=ident,session_id=ident)
                            invocation=next((e.invocation_id for e in reversed(session.events) if e.invocation_id),'')
                            await sessions.append_event(session,Event(author='user',invocation_id=invocation,interrupted=True))
                            speech_buffer.reset()
                            await socket.send_json({'type':'interrupt'})
                            continue
                        if isinstance(payload, dict) and payload.get('type') == 'preferences':
                            reply_started=time.monotonic()
                            screen_choice=payload.get('screen_language')
                            spoken_choice=payload.get('spoken_language')
                            if (screen_choice is not None and screen_choice not in SCREEN_LANGUAGES) or (spoken_choice is not None and spoken_choice not in SPOKEN_LANGUAGES):
                                await socket.close(code=1008)
                                return
                            session=await sessions.get_session(app_name='civic_agent',user_id=ident,session_id=ident)
                            current=dict(session.state.get(PREFERENCES_KEY,preferences))
                            if screen_choice:
                                current.update(screen_language=screen_choice,screen_confirmed=True)
                            if spoken_choice:
                                current['spoken_language']=spoken_choice
                            await sessions.append_event(session,Event(author='user',actions=EventActions(state_delta={PREFERENCES_KEY:current,DISPLAY_KEY:{}})))
                            await socket.send_json({'type':'preferences',**current})
                            control='[TRANSPORT CONTROL] The resident changed language settings: '+json.dumps(current)+'. Refresh the screen using update_display; keep all civic facts unchanged.'
                            output_gate.new_user_turn()
                            speech_buffer.reset()
                            speech_retry=0
                            if native_voice:
                                queue.send_content(types.Content(role='user',parts=[types.Part(text=control)]))
                            else:
                                text_turns.put_nowait(control)
                            continue
                        text = payload.get("text", "") if isinstance(payload, dict) else ""
                        if not isinstance(payload, dict) or payload.get("type") != "text" or not isinstance(text, str) or not text.strip() or len(text) > 1200:
                            await socket.close(code=1008)
                            return
                        reply_started=time.monotonic()
                        output_gate.new_user_turn()
                        speech_buffer.reset()
                        speech_retry=0
                        if programming_request(text):
                            await socket.send_json({'type':'scope_notice'})
                            text=SCOPE_CONTROL
                        if native_voice:
                            queue.send_content(types.Content(role="user", parts=[types.Part(text=text)]))
                        else:
                            text_turns.put_nowait(text)

            async def forward_state(event):
                delta = getattr(getattr(event, "actions", None), "state_delta", None) or {}
                if STATE_KEY in delta:
                    await socket.send_json(intake_message(delta[STATE_KEY]))
                if PREFERENCES_KEY in delta:
                    await socket.send_json({'type':'preferences',**delta[PREFERENCES_KEY]})
                if delta.get(DISPLAY_KEY):
                    view=delta[DISPLAY_KEY]
                    if not programming_request(view.get('assistant_text','')):
                        speech_buffer.approve(view.get('spoken_text') or view.get('assistant_text',''))
                        await socket.send_json({'type':'display',**view})
                        if native_voice:
                            await socket.send_json({'type':'speech_pending'})
                if delta.get(LOCATION_KEY):
                    value=delta[LOCATION_KEY]
                    await socket.send_json({'type':'location','confirmed':value.get('confirmed',False),
                                            'source':value.get('source'),'kind':value.get('kind'),
                                            'query':value.get('query'),'municipal_boundaries_verified':False})

            async def send_live():
                nonlocal speech_retry, reply_started
                await socket.send_json({"type": "ready", "mode": "voice", "preferences":preferences})
                seen_events=set()
                scope_redirected=False
                async for event in runner.run_live(user_id=ident, session_id=ident,
                        live_request_queue=queue, run_config=voice_run_config()):
                    if event.id in seen_events:continue
                    seen_events.add(event.id)
                    if len(seen_events)>6000:seen_events={event.id}
                    transcript=event.input_transcription
                    if transcript and transcript.text:
                        reply_started=time.monotonic()
                        new_utterance=not output_gate.user_open
                        output_gate.transcription(bool(transcript.finished))
                        if new_utterance:
                            speech_buffer.reset();speech_retry=0;scope_redirected=False
                        if programming_request(transcript.text) and not scope_redirected:
                            await socket.send_json({'type':'scope_notice'})
                            await socket.send_json({'type':'interrupt'})
                            queue.send_content(types.Content(role='user',parts=[types.Part(text=SCOPE_CONTROL)]))
                            scope_redirected=True
                    await forward_state(event)
                    for message in event_messages(event):
                        kind=message['type']
                        if kind=='interrupt':
                            speech_buffer.reset();speech_retry=0
                            await socket.send_json(message)
                        elif kind=='user_transcript':
                            await socket.send_json(message)
                        elif kind in {'audio','agent_transcript'}:
                            if not output_gate.closed:speech_buffer.add(message)
                        elif kind=='turn_complete' and speech_buffer.audio and not output_gate.closed:
                            approved=speech_buffer.release()
                            if approved:
                                reply_started=None
                                for item in approved:
                                    if output_gate.allow(item):await socket.send_json(item)
                                speech_buffer.reset()
                            elif not speech_buffer.plan and speech_retry<1:
                                speech_retry+=1
                                speech_buffer.reset()
                                await socket.send_json({'type':'speech_pending'})
                                cue='[TRANSPORT CONTROL] The reply is missing its required presentation. Call update_display now with all CURRENT accepted fields, assistant_text in the screen language and spoken_text in the spoken language. Briefly explain the current next step or existing review/receipt. Do not record new facts, finalize, or treat this as resident evidence. Then read spoken_text exactly once.'
                                queue.send_content(types.Content(role='user',parts=[types.Part(text=cue)]))
                            else:
                                plan=speech_buffer.plan
                                epoch=output_gate.epoch
                                if plan:
                                    try:
                                        exact_audio=await synthesize_spoken(plan)
                                    except Exception as exc:
                                        print('Exact speech fallback failed:',type(exc).__name__,flush=True)
                                        exact_audio=[]
                                    if exact_audio and output_gate.epoch==epoch:
                                        reply_started=None
                                        items=[{'type':'agent_transcript','text':plan,'finished':True},*exact_audio,
                                               {'type':'turn_complete','speech_checked':True,'speech_source':'exact_text_tts'}]
                                        for item in items:
                                            if output_gate.allow(item):await socket.send_json(item)
                                        speech_buffer.reset()
                                        continue
                                    if output_gate.epoch!=epoch:continue
                                await socket.send_json({'type':'error','code':'speech_mismatch','text':'The spoken response did not match the approved reply and speech fallback was unavailable. Unverified audio was withheld. Your visible draft remains available.'})
                                return

            async def send_text():
                nonlocal reply_started
                await socket.send_json({"type": "ready", "mode": "text", "preferences":preferences})
                while True:
                    text = await text_turns.get()
                    async for event in runner.run_async(user_id=ident, session_id=ident,
                            new_message=types.Content(role="user", parts=[types.Part(text=text)]),
                            run_config=RunConfig(max_llm_calls=30)):
                        await forward_state(event)
                        if event.is_final_response():
                            reply = "".join(p.text or "" for p in (getattr(event.content, "parts", None) or []))
                            if reply.startswith("The AI service has reached a usage limit.") or reply.startswith("The AI service is not available or its key is not configured."):
                                await socket.send_json({"type":"error","code":"unavailable","text":"AI service unavailable. Your visible draft is retained."})
                                return
                            if programming_request(reply):
                                session=await sessions.get_session(app_name='civic_agent',user_id=ident,session_id=ident)
                                lang=session.state.get(PREFERENCES_KEY,preferences).get('screen_language','en')
                                reply=REDIRECT.get(lang,REDIRECT['en'])
                            if reply:
                                await socket.send_json({"type": "agent_transcript", "text": reply, "finished": True})
                    reply_started=None
                    await socket.send_json({"type": "turn_complete"})

            async def reply_watchdog():
                while True:
                    await asyncio.sleep(0.1)
                    if reply_started is not None and time.monotonic()-reply_started>REPLY_TIMEOUT_SECONDS:
                        await socket.send_json({'type':'error','code':'reply_timeout','text':'The reply took too long. Only the visible draft remains; restarting creates a new session.'})
                        await socket.close(code=1011)
                        return

            async with asyncio.timeout(600):
                tasks = [asyncio.create_task(reply_watchdog()), asyncio.create_task(receive()), asyncio.create_task(send_live() if native_voice else send_text())]
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception:
            try:
                await socket.send_json({"type": "error", "code":"unavailable", "text": "Connection ended or the model is unavailable. Your on-screen draft is retained for reading. Start a new session to try again."})
            except Exception:
                pass
        finally:
            queue.close()
            for task in tasks:
                task.cancel()
            active.discard(ident)
            async def cleanup():
                await asyncio.gather(*tasks, return_exceptions=True)
                if created:
                    await sessions.delete_session(app_name="civic_agent", user_id=ident, session_id=ident)
                try:
                    await socket.close()
                except Exception:
                    pass
            try:
                await asyncio.shield(cleanup())
            except asyncio.CancelledError:
                pass

    @app.websocket("/voice")
    async def voice(socket: WebSocket):
        await conversation(socket, True)

    @app.websocket("/chat")
    async def chat(socket: WebSocket):
        await conversation(socket, False)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
