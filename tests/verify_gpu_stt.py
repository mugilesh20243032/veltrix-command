import asyncio
import torch
import pynvml
from backend.app.voice.stt_service import global_stt_service
from backend.app.voice.tts_service import global_tts_service

async def verify_gpu_stt():
    print("========================================")
    print("1. PYTORCH CUDA CHECKS")
    print("torch.cuda.is_available():", torch.cuda.is_available())
    print("torch.cuda.device_count():", torch.cuda.device_count())
    print("GPU Name:", torch.cuda.get_device_name(0))
    
    # Check GPU memory via NVML
    pynvml.nvmlInit()
    handle = pynvml.nvmlDeviceGetHandleByIndex(0)
    mem_before = pynvml.nvmlDeviceGetMemoryInfo(handle)
    print(f"GPU VRAM before STT: {mem_before.used / (1024**2):.1f} MB / {mem_before.total / (1024**2):.1f} MB")

    print("\n2. GENERATING SPEECH AUDIO FOR TRANSCRIPTION")
    test_text = "Faster-Whisper is running with full CUDA acceleration on the RTX 3050 GPU."
    audio_bytes = await global_tts_service.synthesize_speech_audio(test_text, agent_key="maya")
    print(f"Synthesized audio size: {len(audio_bytes)} bytes")

    print("\n3. TRANSCRIBING WITH STT SERVICE ON GPU")
    result = await global_stt_service.transcribe_audio_file(audio_bytes, filename="gpu_verify.mp3")
    
    mem_after = pynvml.nvmlDeviceGetMemoryInfo(handle)
    print(f"GPU VRAM after STT:  {mem_after.used / (1024**2):.1f} MB / {mem_after.total / (1024**2):.1f} MB")

    print("\n4. STT SERVICE EXECUTION REPORT")
    print("Status:             ", result.get("status"))
    print("Raw Transcript:     ", result.get("raw_transcript"))
    print("Normalized Transcript:", result.get("normalized_transcript"))
    print("Device:             ", result.get("device"))
    print("Compute Type:       ", result.get("compute_type"))
    print("Model:              ", result.get("model"))
    print("Processing Time:    ", f"{result.get('processing_ms'):.1f} ms")
    print("Confidence Score:   ", result.get("confidence_score"))
    print("========================================")
    
    assert result["status"] == "success", f"STT failed: {result}"
    assert result["device"] == "cuda", f"Expected device cuda, got {result['device']}"
    assert result["compute_type"] == "float16", f"Expected float16, got {result['compute_type']}"
    assert len(result["raw_transcript"]) > 0, "Empty transcript"
    print("\n>>> ALL CUDA INFERENCE VERIFICATIONS PASSED SUCCESSFULLY! <<<")

if __name__ == "__main__":
    asyncio.run(verify_gpu_stt())
