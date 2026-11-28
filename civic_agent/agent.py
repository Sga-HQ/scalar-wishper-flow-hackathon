"""ADK entry point; configuration has no keys embedded in source."""
import os
from pathlib import Path
from dotenv import load_dotenv

from google.adk.agents import Agent
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from .tools import (clear_answer, finalize_prototype, get_intake_status,
                    get_requirements, list_services, prepare_review,
                    reset_intake, update_intake)
from .provider_router import build_router
from .location import lookup_location, confirm_location
from .scope import programming_request, REDIRECT
from .presentation import set_language_preferences, update_display

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)


def provider_error(callback_context, llm_request, error):
    """Keep provider details/credentials out of the user-facing response."""
    code = getattr(error, "code", None) or getattr(error, "status_code", None)
    message = ("The AI service has reached a usage limit. Your current intake is unchanged. Please retry later."
               if str(code) == "429" else
               "The AI service is not available or its key is not configured. Your current intake is unchanged. Please retry after configuration is checked.")
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=message)]))


def civic_output_guard(callback_context, llm_response):
    text=' '.join(p.text or '' for p in (getattr(llm_response.content,'parts',None) or []) if not p.thought)
    if programming_request(text):
        lang=callback_context.state.get('civic_preferences',{}).get('spoken_language','en')
        return LlmResponse(content=types.Content(role='model',parts=[types.Part(text=REDIRECT.get(lang,REDIRECT['en']))]))
    return None


root_agent = Agent(
    name="civic_agent",
    model=build_router(),
    description="Multilingual prototype civic complaint and application intake with validated fields.",
    instruction=Path(__file__).with_name("instructions.txt").read_text(encoding="utf-8"),
    tools=[list_services, get_requirements, update_intake, clear_answer,
           get_intake_status, prepare_review, finalize_prototype, reset_intake,
           set_language_preferences, update_display, lookup_location, confirm_location],
    generate_content_config=types.GenerateContentConfig(temperature=0.2),
    on_model_error_callback=provider_error,
    after_model_callback=civic_output_guard,
)
