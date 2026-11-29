"""Session-isolated ADK tools with validation and revision-bound confirmation."""
from copy import deepcopy
import hashlib
import json
import secrets
from pydantic import BaseModel, ConfigDict, Field

from google.adk.tools import ToolContext

from .catalog import PROFILES, fields_for
from .validation import normalise, validate

STATE_KEY = "civic_intake"


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str = Field(description="Exact field key from this service's requirements.")
    value: str = Field(description="The user's answer; faithful normalization/translation is allowed.")
    evidence: str = Field(description="Exact short quote copied from current user input in its ORIGINAL SCRIPT. Never translate, transliterate or paraphrase this quote.")


def _state(ctx: ToolContext) -> dict:
    # ADK state tracks assignment, not mutation of nested values. Always copy/write.
    return deepcopy(ctx.state.get(STATE_KEY, {
        "profile_id": None, "answers": {}, "revision": 0,
        "review": None, "receipt": None,
    }))


def _user_turn(ctx: ToolContext) -> tuple[str, str]:
    """Live invocations span many turns: use the finished input event as identity.

    Only ADK's server-side user transcription events are eligible, never client
    supplied metadata or assistant output transcripts. An incomplete newest turn
    blocks reuse of a previous utterance (especially an earlier 'yes').
    """
    config = getattr(ctx, "run_config", None)
    if str(getattr(config, "streaming_mode", "")) in {"bidi", "StreamingMode.BIDI"}:
        session = getattr(ctx, "session", None)
        for event in reversed(getattr(session, "events", []) or []):
            if event.invocation_id != ctx.invocation_id:
                continue
            transcript = getattr(event, "input_transcription", None)
            if transcript:
                if event.author != "user" or not transcript.finished:
                    return "", ""
                return transcript.text or "", f"{ctx.invocation_id}:{event.id}"
            if getattr(event, "interrupted", False):
                return "", ""
            content = getattr(event, "content", None)
            if event.author == "user" and content and content.role == "user":
                text = " ".join(p.text for p in (content.parts or []) if p.text)
                if text.startswith('[TRANSPORT CONTROL]'):
                    return '', ''
                return text, f"{ctx.invocation_id}:{event.id}" if text else ""
        return "", ""
    content = ctx.user_content
    text = " ".join(p.text for p in (getattr(content, "parts", None) or []) if getattr(p, "text", None))
    if text.startswith('[TRANSPORT CONTROL]'):
        return '', ''
    return text, ctx.invocation_id if text else ""


def _user_text(ctx: ToolContext) -> str:
    return _user_turn(ctx)[0]


def _interruption_marker(ctx: ToolContext) -> str:
    for event in reversed(getattr(getattr(ctx, "session", None), "events", []) or []):
        if event.invocation_id == ctx.invocation_id and getattr(event, "interrupted", False):
            return event.id
    return ""


def _digest(record: dict) -> str:
    payload = {"profile_id": record["profile_id"], "answers": record["answers"], "revision": record["revision"]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def list_services() -> dict:
    """List the prototype's supported complaint and application intake templates."""
    return {"services": {p.id: p.title for p in PROFILES.values()},
            "uploads": False, "official_submission": False}


def get_requirements(profile_id: str) -> dict:
    """Return required/optional fields, questions and source limitations for one service."""
    if profile_id not in PROFILES:
        return {"error": "unsupported_service", "action": "Use list_services; do not invent a profile."}
    profile = PROFILES[profile_id]
    from .catalog import SOURCES
    return {"id": profile.id, "title": profile.title, "family": profile.family,
            "fields": [{"key": f.key, "question": f.question, "required": f.required, "kind": f.kind}
                       for f in fields_for(profile_id).values()],
            "requires_upload": False, "official_requirements_verified": False,
            "scope": "prototype_intake_not_official_form",
            "sources": [SOURCES[s] for s in profile.source_ids]}


def select_service(profile_id: str, tool_context: ToolContext) -> dict:
    """Select the user's intended service. A category change clears category-specific answers."""
    if profile_id not in PROFILES:
        return {"error": "unsupported_service"}
    record = _state(tool_context)
    if record["profile_id"] != profile_id:
        from .catalog import COMMON
        common_keys = {f.key for f in COMMON}
        record["answers"] = {k: v for k, v in record["answers"].items() if k in common_keys}
        record.update(profile_id=profile_id, revision=record["revision"] + 1, review=None, receipt=None)
        tool_context.state[STATE_KEY] = record
    return get_intake_status(tool_context)


def record_answer(field: str, value: str, evidence: str, tool_context: ToolContext) -> dict:
    """Validate and store one answer, using a verbatim excerpt from this user's current text.

    First assess semantic relevance to the field and selected service. Never call
    this for an unrelated or guessed answer. Evidence must quote the current user
    turn exactly. Normalised/translated value may differ; do not invent facts.
    Audio requires a finished server-side user transcription before storage.
    """
    record = _state(tool_context)
    if not record["profile_id"]:
        return {"error": "select_service_first"}
    fields = fields_for(record["profile_id"])
    if field not in fields:
        return {"error": "unknown_field", "action": "Ask only fields in get_requirements."}
    if not isinstance(evidence, str) or not evidence.strip() or normalise(evidence) not in normalise(_user_text(tool_context)):
        return {"error": "missing_user_evidence", "field": field,
                "action": "Copy an exact excerpt from the current user input in its original script. Retry the quote before asking again; never fabricate it."}
    definition = fields[field]
    cleaned, error = validate(value, definition.kind, definition.required)
    if error:
        return {"accepted": False, "field": field, "clarification": error}
    # ISO dates for birth/death cannot lie in the future; bookings/expiry may.
    if field == "event_date" and cleaned:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        if cleaned > today:
            return {"accepted": False, "field": field, "clarification": "A birth or death event cannot be in the future."}
    pin_status = ('skipped' if cleaned is None else 'provided') if field == 'pin_code' else record.get('pin_status')
    if record['answers'].get(field) == cleaned and (field != 'pin_code' or record.get('pin_status') == pin_status):
        return {"accepted":True,"unchanged":True,"field":field,"value":cleaned,
                "intake":get_intake_status(tool_context)}
    if cleaned is None:
        record["answers"].pop(field, None)
    else:
        record["answers"][field] = cleaned
    if field == 'pin_code':record['pin_status']=pin_status
    record.update(revision=record["revision"] + 1, review=None, receipt=None)
    tool_context.state[STATE_KEY] = record
    return {"accepted": True, "field": field, "value": cleaned,
            "verification": "format_checked_user_supplied_not_independently_verified",
            "intake": get_intake_status(tool_context)}


def update_intake(profile_id: str, answers: list[Answer], tool_context: ToolContext) -> dict:
    """Select a service and validate ALL relevant answers from the current user turn in one call.

    Each answer object must use exactly these keys: field, value, evidence.
    The evidence value is an exact quote from the current user turn. Do not use
    'verbatim' as a property name. Never infer missing
    facts. Existing answers remain unless explicitly corrected. Returns missing
    mandatory questions, or a review token and summary when complete. Read that
    summary aloud and wait for a NEW user confirmation; never finalize this turn.
    """
    if len(answers) > 25:
        return {"error": "too_many_answers"}
    if profile_id not in PROFILES:
        return {"error": "unsupported_service", "action": "Use list_services."}
    select_service(profile_id, tool_context)
    outcomes = []
    for item in answers:
        try:
            item = Answer.model_validate(item)
        except ValueError:
            outcomes.append({"error": "invalid_answer_shape"})
            continue
        result = record_answer(item.field, item.value, item.evidence, tool_context)
        outcomes.append({k: v for k, v in result.items() if k not in {"intake", "value", "verification"}})
    status = get_intake_status(tool_context)
    result = {"results": outcomes, "intake": status}
    changed = {item['field']:status['answers'][item['field']] for item in outcomes
               if item.get('accepted') and not item.get('unchanged') and item['field'] in status['answers']}
    if changed:
        tool_context.state['civic_readback']={'answers':changed,'profile_id':profile_id,
            'user_turn':_user_turn(tool_context)[1],'published':False}
    last=tool_context.state.get('civic_location',{})
    city=status.get('answers',{}).get('city','')
    pin=status.get('answers',{}).get('pin_code','')
    lookup_query=pin or city
    needs_lookup=(bool(city) and not status.get('answers',{}).get('state')) or (bool(pin) and (last.get('query')!=pin or last.get('kind')!='pincode'))
    if needs_lookup and not (last.get('query')==lookup_query and last.get('status')=='unavailable'):
        result['location_lookup_needed']={'city':city,'pin_code':pin,
            'instruction':'Call lookup_location NOW, before any spoken read-back or question. Combine accepted details and the suggested state into ONE confirmation question.'}
    if status["status"] == "ready_for_review":
        review = prepare_review(tool_context)
        result["review"] = review
    elif any(item.get("accepted") and not item.get('unchanged') for item in outcomes):
        accepted = {item["field"]: status["answers"].get(item["field"])
                    for item in outcomes if item.get("accepted") and not item.get('unchanged')}
        result["readback"] = {"answers": accepted,
            "instruction": "Repeat ONLY these accepted details briefly in the spoken language. Ask if you understood correctly, then WAIT. Do not ask another missing-field question in this response."}
        result["intake"] = {**status, "next_missing_question": status["next_question"],
                            "next_question": "Did I understand those details correctly?"}
    return result


def pending_readback(ctx):
    """Keep accepted facts pending until an actual later user confirms them."""
    pending=deepcopy(ctx.state.get('civic_readback',{}))
    record=_state(ctx)
    if not pending or pending.get('profile_id')!=record['profile_id'] or record.get('receipt'):
        return {}
    text,turn=_user_turn(ctx)
    if pending.get('published') and turn and turn!=pending.get('user_turn') and normalise(text).lower().strip(' .!।') in AFFIRMATIONS:
        ctx.state['civic_readback']={}
        return {}
    pending['answers']={k:v for k,v in pending.get('answers',{}).items() if record['answers'].get(k)==v}
    return pending if pending['answers'] else {}


def clear_answer(field: str, tool_context: ToolContext) -> dict:
    """Remove an answer when the user retracts it; required fields become missing again."""
    record = _state(tool_context)
    if not record["profile_id"] or field not in fields_for(record["profile_id"]):
        return {"error": "unknown_field"}
    record["answers"].pop(field, None)
    record.update(revision=record["revision"] + 1, review=None, receipt=None)
    tool_context.state[STATE_KEY] = record
    return get_intake_status(tool_context)


def get_intake_status(tool_context: ToolContext) -> dict:
    """Return current validated answers, missing mandatory fields and next suggested question."""
    record = _state(tool_context)
    if not record["profile_id"]:
        return {"status": "choose_service", "next_question": "What issue or service do you need help with?"}
    definitions = fields_for(record["profile_id"])
    missing = []
    for key, definition in definitions.items():
        value, error = validate(record["answers"].get(key, ""), definition.kind, definition.required)
        if definition.required and (error or value is None):
            missing.append({"field": key, "question": definition.question})
    profile = PROFILES[record["profile_id"]]
    from .routing import suggested_department
    pin_pending = not record['answers'].get('pin_code') and record.get('pin_status') != 'skipped'
    return {"status": "collecting" if missing or pin_pending else "ready_for_review",
            "profile_id": profile.id, "title": profile.title, "family": profile.family,
            "answers": record["answers"], "missing_required": missing,
            "next_question": "What is the six-digit PIN code, if you know it? You can say you do not know." if pin_pending and (not missing or all(record['answers'].get(k) for k in ('city','state'))) else missing[0]["question"] if missing else "Review these details before confirming.",
            "pin_decision_pending":pin_pending, "suggested_department":suggested_department(profile.id),
            "last_location_lookup":{k:v for k,v in tool_context.state.get('civic_location',{}).items() if k in {'query','kind','confirmed'}},
            "revision": record["revision"], "official_submission": False,
            "verification_pending":pending_readback(tool_context),
            "notice": "Prototype intake only; no photos/documents collected. Local official requirements not verified."}


def prepare_review(tool_context: ToolContext) -> dict:
    """Prepare a complete summary. Read it to the user and wait for a NEW user turn to confirm."""
    status = get_intake_status(tool_context)
    if status["status"] != "ready_for_review":
        return {"error": "missing_required_fields", "intake": status}
    record = _state(tool_context)
    existing=record.get('review')
    if existing and existing.get('digest')==_digest(record) and existing.get('interruption_marker','')==_interruption_marker(tool_context):
        return {'review_token':existing['token'],'summary':status,'unchanged_review':True,
                'instruction':'Reuse this review. Do not repeat an unchanged summary. If the user just gave a new clear confirmation, finalize with this token.'}
    record["review"] = {"digest": _digest(record), "invocation_id": tool_context.invocation_id,
                        "user_turn": _user_turn(tool_context)[1],
                        "interruption_marker": _interruption_marker(tool_context),
                        "token": secrets.token_hex(8)}
    tool_context.state[STATE_KEY] = record
    return {"review_token": record["review"]["token"], "summary": status,
            "instruction": "Read the summary once. Name suggested_department as the likely functional department, subject to local verification. Say this is a prototype demo and nothing will be sent to government. Ask whether to simulate submission, then wait for a NEW explicit confirmation."}


# Exact short affirmations only: substring matching would accept 'yes, but wrong'.
# Other languages/phrases receive a clarification rather than inferred consent.
AFFIRMATIONS = {
    "yes that's correct", "yes that is correct", "yes, that's correct", "yes that’s correct", "that's right", "that is right", "correct", "yes please", "yes, please", "simulate submission", "submit demo",
    "हाँ बिल्कुल", "हाँ ठीक है", "अवును సరే", "అవును సరైనదే",
    "yes", "confirm", "confirmed", "i confirm", "yes confirm", "yes, confirm", "save this draft",
    "हाँ", "हां", "हाँ सही है", "हाँ, सही है", "सही है", "पुष्टि करें", "haan", "han", "haan sahi hai",
    "అవును", "సరే", "ஆம்", "சரி", "ಹೌದು", "ಹೌದು ಸರಿ", "അതെ", "ശരി",
    "হ্যাঁ", "হ্যাঁ ঠিক আছে", "હા", "होय", "ਹਾਂ", "ହଁ", "ହଁ ଠିକ୍", "جی ہاں",
}


def finalize_prototype(review_token: str, tool_context: ToolContext) -> dict:
    """Create a session-local prototype receipt after a fresh explicit confirmation.

    NEVER submits to government. Requires complete fields and unchanged review.
    """
    record = _state(tool_context)
    review = record["review"]
    if not review or review_token != review["token"] or review["digest"] != _digest(record):
        return {"error": "review_required", "action": "Prepare and read a fresh summary."}
    if _interruption_marker(tool_context) != review.get("interruption_marker", ""):
        return {"error": "review_required", "action": "The spoken review was interrupted. Read a fresh summary and ask again."}
    if not _user_turn(tool_context)[1]:
        return {"error": "explicit_confirmation_required", "action": "Wait for a complete, clear user answer."}
    if _user_turn(tool_context)[1] == review["user_turn"]:
        return {"error": "wait_for_user_confirmation"}
    confirmation = normalise(_user_text(tool_context)).casefold().rstrip(".!।")
    if confirmation not in AFFIRMATIONS:
        return {"error": "explicit_confirmation_required", "action": "Clarify or correct details. Do not interpret uncertainty as approval."}
    status = get_intake_status(tool_context)
    if status["status"] != "ready_for_review":
        return {"error": "missing_required_fields", "intake": status}
    if not record["receipt"]:
        from .routing import suggested_department
        record["receipt"] = {"reference": "DEMO-" + secrets.token_hex(5).upper(),
                             "mock_sent":True,"delivery_mode":"simulation",
                             "suggested_department":suggested_department(record['profile_id']),
                             "status": "prototype_draft_confirmed", "official_submission": False,
                             "persistence": "current_session_only"}
        tool_context.state[STATE_KEY] = record
    return {**record["receipt"], "summary": status,
            "notice": "Prototype demo submission only. Nothing was transmitted to a government office. The suggested department is not a verified local destination."}


def reset_intake(tool_context: ToolContext) -> dict:
    """Forget the current in-session intake when the user explicitly requests a fresh start."""
    tool_context.state[STATE_KEY] = {"profile_id": None, "answers": {}, "revision": 0, "review": None, "receipt": None}
    return {"status": "cleared", "notice": "Current intake cleared; previous conversation events may remain in the ADK session."}
