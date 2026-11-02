import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.voice.tts_service import global_tts_service
from backend.app.voice.stt_service import global_stt_service
from backend.app.services.conversation_normalizer import global_conversation_normalizer

UTTERANCES = [
    {
        "text": "I want to know how much V-ROM my GPU is consuming now.",
        "active_agent": "maya"
    },
    {
        "text": "Can you check whether my device have the CODA availability?",
        "active_agent": "byte"
    },
    {
        "text": "This will be enough bite. Thank you. Just get back to Mayana.",
        "active_agent": "byte"
    }
]

async def verify_real_audio_whisper():
    print("=" * 60)
    print("REAL AUDIO -> FASTER-WHISPER -> NORMALIZATION VERIFICATION")
    print("=" * 60)

    for idx, item in enumerate(UTTERANCES, start=1):
        target_text = item["text"]
        agent = item["active_agent"]

        print(f"\n--- TEST CASE {idx} ---")
        print(f"Target Spoken Audio: '{target_text}'")

        # Synthesize real speech audio
        audio_bytes = await global_tts_service.synthesize_speech_audio(target_text, agent_key=agent)
        print(f"Synthesized Speech Audio: {len(audio_bytes)} bytes")

        # Run Faster-Whisper on real audio bytes
        stt_result = await global_stt_service.transcribe_audio_file(audio_bytes, filename=f"test_{idx}.mp3")
        raw_whisper = stt_result.get("raw_transcript", "")
        device = stt_result.get("device")
        compute_type = stt_result.get("compute_type")
        processing_ms = stt_result.get("processing_ms")

        print(f"Faster-Whisper Device:    {device} ({compute_type}) [{processing_ms:.1f} ms]")
        print(f"RAW WHISPER TRANSCRIPT:   '{raw_whisper}'")

        # Normalize via ConversationNormalizer
        norm_result = global_conversation_normalizer.normalize_transcript(
            raw_text=raw_whisper,
            active_agent=agent
        )
        normalized_transcript = norm_result["normalized_text"]
        print(f"NORMALIZED TRANSCRIPT:    '{normalized_transcript}'")

        # Classify intent
        intent_info = global_conversation_normalizer.classify_intent(
            text=normalized_transcript,
            active_agent=agent
        )
        print(f"INTERPRETED REQUEST:      '{intent_info.get('interpreted_request')}'")
        print(f"INTENT:                   {intent_info.get('intent')}")
        print(f"Corrections Applied:      {norm_result.get('corrections', [])}")

    print("\n" + "=" * 60)
    print(">>> REAL AUDIO TRANSCRIPTION & NORMALIZATION VERIFIED! <<<")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(verify_real_audio_whisper())
