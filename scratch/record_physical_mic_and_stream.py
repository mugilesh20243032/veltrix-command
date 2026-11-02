import asyncio
import json
import sounddevice as sd
import numpy as np
import websockets
import httpx
import time
import sys

WS_URL = "ws://localhost:8000/api/voice/stream"
HTTP_URL = "http://localhost:8000/api/conversations"
SAMPLE_RATE = 16000
CHANNELS = 1
DEVICE_INDEX = 1 # Lenovo USB-A Wired Stereo On-Ear Headset

async def run_microphone_test(record_seconds: float = 8.0):
    print(f"[*] Initializing physical microphone test...")
    dev_info = sd.query_devices(DEVICE_INDEX)
    print(f"[*] Physical Microphone: {dev_info['name']}")
    print(f"[*] Sample Rate: {SAMPLE_RATE} Hz, Channels: {CHANNELS}")
    print(f"[*] WebSocket Voice Transport: {WS_URL}")
    print("=" * 60)
    print("TEST PHRASE TO SPEAK:")
    print("  'I want to know how much V-ROM my GPU is consuming now. Can you check whether my device has CODA availability? This will be enough bite. Just get back to Mayana.'")
    print("=" * 60)
    print("\nGET READY TO SPEAK IN...")
    for c in range(3, 0, -1):
        print(f"  {c}...", flush=True)
        await asyncio.sleep(1.0)
    print(">>> SPEAK NOW! <<<\n")

    audio_frames = []
    def audio_callback(indata, frames, time_info, status):
        if status:
            print(f"[Mic Warning] {status}", file=sys.stderr)
        audio_frames.append(indata.copy())

    # 1. Physical Microphone Capture
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS, dtype='int16', device=DEVICE_INDEX, callback=audio_callback):
        for remaining in range(int(record_seconds), 0, -1):
            print(f"  [Recording] {remaining}s remaining...", end="\r", flush=True)
            await asyncio.sleep(1.0)
        print("\n[*] Capture complete. Assembling audio buffer...")

    raw_audio = np.concatenate(audio_frames, axis=0)
    raw_bytes = raw_audio.tobytes()
    rms = np.sqrt(np.mean(raw_audio.astype(np.float32)**2))
    print(f"[*] Captured {len(raw_bytes)} bytes of physical PCM audio. RMS level: {rms:.2f}")

    if rms < 50.0:
        print("[!] Warning: Audio level is very low. Microphone may be muted or silent.")

    # 2. WebSocket Voice Transport Streaming
    print(f"[*] Connecting to voice streaming WebSocket: {WS_URL}...")
    async with websockets.connect(WS_URL) as ws:
        # Stream in 100ms chunks (3200 bytes per chunk at 16kHz 16-bit mono)
        chunk_size = 3200
        for i in range(0, len(raw_bytes), chunk_size):
            chunk = raw_bytes[i:i+chunk_size]
            await ws.send(chunk)
            await asyncio.sleep(0.01)

        # Send finalize signal
        await ws.send(json.dumps({"action": "finalize", "session_id": "physical_mic_verification_session"}))
        print("[*] Stream finalized. Awaiting Faster-Whisper CUDA transcript...")

        resp = await ws.recv()
        stt_result = json.loads(resp)

    print("\n" + "=" * 60)
    print(">>> PHYSICAL MICROPHONE STT TRANSCRIPTION RESULT <<<")
    print(f"Model:                 {stt_result.get('model')}")
    print(f"Hardware Device:       {stt_result.get('device')} ({stt_result.get('compute_type')})")
    print(f"Processing Time:       {stt_result.get('processing_ms')} ms")
    print(f"RAW Whisper Transcript:{stt_result.get('raw_transcript')}")
    print(f"Normalized Transcript: {stt_result.get('normalized_transcript')}")
    print("=" * 60)

    # 3. Agent Execution & Intent Handling
    raw_tx = stt_result.get("raw_transcript", "").strip()
    norm_tx = stt_result.get("normalized_transcript", "").strip() or raw_tx

    if not norm_tx:
        print("[!] No speech detected by VAD or Whisper. Exiting early.")
        return

    print(f"\n[*] Dispatching transcript to agent conversation endpoint...")
    async with httpx.AsyncClient(timeout=30.0) as client:
        conv_resp = await client.post(HTTP_URL, json={
            "session_id": "physical_mic_verification_session",
            "message": norm_tx,
            "raw_transcript": raw_tx,
            "connected_agent": "byte"
        })
        conv_data = conv_resp.json()

    print("\n" + "=" * 60)
    print(">>> END-TO-END PHYSICAL PIPELINE REPORT <<<")
    print(f"PHYSICAL SOURCE:       Input Device {DEVICE_INDEX} ({dev_info['name']})")
    print(f"VOICE TRANSPORT:       WebSocket ({WS_URL})")
    print(f"STT ENGINE:            Faster-Whisper on {stt_result.get('device')} ({stt_result.get('compute_type')})")
    print(f"RAW WHISPER:           {conv_data.get('raw_transcript') or raw_tx}")
    print(f"NORMALIZED:            {conv_data.get('normalized_transcript') or norm_tx}")
    print(f"INTERPRETED REQUEST:   {conv_data.get('interpreted_request')}")
    print(f"INTENT:                {conv_data.get('conversational_intent')}")
    print(f"AGENT:                 {conv_data.get('speaker')}")
    print(f"TOOLS EXECUTED:        {conv_data.get('tools_executed')}")
    print(f"FINAL RESPONSE:        {conv_data.get('message')}")
    print("=" * 60)

if __name__ == "__main__":
    dur = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0
    asyncio.run(run_microphone_test(dur))
