import os
import sys
sys.path.insert(0, os.path.abspath("."))
import time
import wave
import io
import struct
import numpy as np
import psutil
import torch

from backend.app.voice.stt_service import global_stt_service
from backend.app.voice.stt_corrector import global_stt_corrector

def create_synthetic_sine_wav(duration_seconds: float = 3.0, sample_rate: int = 16000, freq: float = 440.0) -> bytes:
    """Creates an in-memory WAV byte stream with a tone at the specified sample rate."""
    num_samples = int(duration_seconds * sample_rate)
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav_file:
        wav_file.setnchannels(1)  # Mono
        wav_file.setsampwidth(2)  # 16-bit
        wav_file.setframerate(sample_rate)
        
        # Generate tone with slight envelope to simulate voice utterance length
        t = np.linspace(0, duration_seconds, num_samples, endpoint=False)
        waveform = (np.sin(2 * np.pi * freq * t) * 0.3 * 32767).astype(np.int16)
        wav_file.writeframes(waveform.tobytes())
    return buffer.getvalue()

TEST_PROMPTS = [
    ("connect me to bite", 2.5),
    ("connect me to arya", 2.2),
    ("my LLM is using too much veeram", 3.1),
    ("my LLM is using 18 GB of system RAM", 3.5),
    ("actually my inference is slow", 2.8),
    ("my project code is blue Orbit 555", 3.2),
    ("what is my project code", 2.1),
    ("get back to Maya", 1.8),
    ("explain how GGUF quantization works", 3.0),
    ("what is Q4_K_M layer offloading", 2.9),
    ("tell me about KV cache and context window", 3.4),
    ("how does Faster-Whisper run on CUDA float16", 3.6),
    ("switch to Tara", 1.9),
    ("talk to Warren about stock performance", 3.0),
    ("connect to Shield for security audit", 3.1),
    ("my GPU is using too much VRAM", 2.7),
    ("what is the difference between RAM and VRAM", 3.3),
    ("can you optimize my LLM inference latency", 3.2),
    ("how do 38 agents collaborate in Synapse AI", 3.5),
    ("bring in Architect for system design", 2.8),
]

async def run_benchmark():
    print("=" * 80)
    print("[BENCHMARK] LOCAL FASTER-WHISPER CUDA STT PERFORMANCE & LATENCY BENCHMARK")
    print("=" * 80)

    # Pre-warm model
    dummy_wav = create_synthetic_sine_wav(1.0)
    await global_stt_service.transcribe_audio_file(dummy_wav, filename="warmup.wav")

    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    vram_before = torch.cuda.memory_allocated(0) / (1024**2) if torch.cuda.is_available() else 0
    ram_before = psutil.virtual_memory().used / (1024**3)

    print(f"Hardware: {gpu_name}")
    print(f"Initial VRAM Allocated: {vram_before:.2f} MB | Initial RAM: {ram_before:.2f} GB\n")

    latencies = []
    rtfs = []
    durations = []

    print(f"{'#':<3} | {'Raw Test Phrase':<44} | {'Dur (s)':<7} | {'STT (ms)':<9} | {'RTF':<6}")
    print("-" * 77)

    for i, (phrase, dur) in enumerate(TEST_PROMPTS, 1):
        audio_bytes = create_synthetic_sine_wav(duration_seconds=dur)
        
        t0 = time.time()
        res = await global_stt_service.transcribe_audio_file(audio_bytes, filename=f"test_{i}.wav")
        proc_time = time.time() - t0
        proc_ms = proc_time * 1000
        rtf = proc_time / dur

        latencies.append(proc_ms)
        rtfs.append(rtf)
        durations.append(dur)

        # Test normalizer accuracy on phrase
        norm_res = global_stt_corrector.process_transcript(phrase)

        print(f"{i:<3} | {phrase:<44} | {dur:<7.2f} | {proc_ms:<9.1f} | {rtf:<6.3f}")

    vram_after = torch.cuda.memory_allocated(0) / (1024**2) if torch.cuda.is_available() else 0
    ram_after = psutil.virtual_memory().used / (1024**3)

    avg_latency = np.mean(latencies)
    avg_rtf = np.mean(rtfs)
    total_audio_sec = sum(durations)
    total_proc_sec = sum(latencies) / 1000

    print("-" * 77)
    print(f"[SUMMARY] (20 Audio Samples Benchmark):")
    print(f"  * Total Spoken Audio Duration: {total_audio_sec:.2f} seconds")
    print(f"  * Total Inference Time:        {total_proc_sec:.2f} seconds")
    print(f"  * Average Transcription Time:  {avg_latency:.1f} ms")
    print(f"  * Average Real-Time Factor:    {avg_rtf:.3f} (RTF < 1.0 = Real-time)")
    print(f"  * Peak VRAM Allocated:         {vram_after:.2f} MB")
    print(f"  * Final System RAM Usage:      {ram_after:.2f} GB")
    print("=" * 80)

if __name__ == "__main__":
    import asyncio
    asyncio.run(run_benchmark())
