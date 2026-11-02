import sounddevice as sd
import numpy as np
import time

print("Default devices:", sd.default.device)
# Let's generate a 1-second 440Hz beep, play it, and simultaneously record from input
sr = 16000
duration = 1.0
t = np.linspace(0, duration, int(sr * duration), False)
beep = 0.5 * np.sin(2 * np.pi * 440 * t).astype(np.float32)

print("Playing beep and recording simultaneously...")
recorded = sd.playrec(beep, samplerate=sr, channels=1, dtype='float32')
sd.wait()

rms = np.sqrt(np.mean(recorded**2))
peak = np.max(np.abs(recorded))
print(f"Recorded RMS: {rms:.6f}, Peak: {peak:.6f}")
