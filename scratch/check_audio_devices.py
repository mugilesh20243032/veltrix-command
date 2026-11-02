import sounddevice as sd

print("Default input device index:", sd.default.device[0])
devs = sd.query_devices()
print(f"Total audio devices: {len(devs)}")
for i, d in enumerate(devs):
    if d['max_input_channels'] > 0:
        print(f"  Input Device {i}: {d['name']} | In-Channels: {d['max_input_channels']} | Default SR: {d['default_samplerate']}")
