import subprocess
import json

print("Checking pynvml...")
try:
    import pynvml
    pynvml.nvmlInit()
    handle = pynvml.nvmlDeviceGetHandleByIndex(0)
    name = pynvml.nvmlDeviceGetName(handle)
    if isinstance(name, bytes):
        name = name.decode("utf-8")
    mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
    util = pynvml.nvmlDeviceGetUtilizationRates(handle)
    temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
    print("NVML Success:", {
        "name": name,
        "memory_used_gb": round(mem_info.used / (1024**3), 2),
        "memory_total_gb": round(mem_info.total / (1024**3), 2),
        "utilization_percent": util.gpu,
        "temperature_c": temp
    })
except Exception as e:
    print("NVML error:", e)

print("\nChecking torch.cuda...")
try:
    import torch
    print("torch.cuda.is_available():", torch.cuda.is_available())
    if torch.cuda.is_available():
        print("Device count:", torch.cuda.device_count())
        print("Device name:", torch.cuda.get_device_name(0))
except Exception as e:
    print("Torch error:", e)

print("\nChecking nvidia-smi command...")
try:
    cmd = ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"]
    output = subprocess.check_output(cmd, encoding="utf-8").strip()
    print("nvidia-smi output:", output)
except Exception as e:
    print("nvidia-smi error:", e)
