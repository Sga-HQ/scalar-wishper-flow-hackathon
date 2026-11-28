"""Native Gemini Live configuration; separate from the text-provider router."""
import os
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.genai import types


def build_voice_agent():
    from .agent import root_agent
    return root_agent.model_copy(update={
        "model": os.getenv("CIVIC_LIVE_MODEL", "gemini-3.8-live"),
        "description": "A speech-first, interruptible municipal intake assistant.",
    })


def voice_run_config() -> RunConfig:
    return RunConfig(
        streaming_mode=StreamingMode.BIDI,
        response_modalities=["AUDIO"],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                prefix_padding_ms=150,
                silence_duration_ms=650,
            ),
            activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
        ),
        save_input_blobs_as_artifacts=False,
        save_live_blob=False,
        max_llm_calls=30,
    )
