# Define base image: Lightweight Python
FROM python:3.10-slim

# Set working directory
WORKDIR /app

# Set environment variables to optimize Python & PyTorch
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1
ENV NVIDIA_VISIBLE_DEVICES all
ENV NVIDIA_DRIVER_CAPABILITIES compute,utility

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    git \
    wget \
    curl \
    libsndfile1 \
    ffmpeg \
    libsm6 \
    libxext6 \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements.txt and install Python dependencies
COPY requirements.txt .

# Upgrade pip and install libraries (PyTorch with cu130 explicitly)
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130 && \
    pip install --no-cache-dir -r requirements.txt && \
    ln -sf /usr/local/lib/python3.10/site-packages/nvidia/cu13/lib/libcublas.so.13 /usr/lib/x86_64-linux-gnu/libcublas.so.12 && \
    ln -sf /usr/local/lib/python3.10/site-packages/nvidia/cu13/lib/libcublasLt.so.13 /usr/lib/x86_64-linux-gnu/libcublasLt.so.12 && \
    ldconfig

# Install Playwright browsers
RUN playwright install --with-deps chromium

# Kokoro TTS: espeak-ng handles words the dictionary lacks; the spaCy model is needed by misaki.
# Kept in its own late layer so the large torch/pip layers above stay cached.
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng     && rm -rf /var/lib/apt/lists/*     && python -m spacy download en_core_web_sm

# fastembed (agent-memory embeddings) and PyJWT (account tokens) are installed here, not in requirements.txt, only to keep the
# 20-minute torch layer cached. Fold it into requirements.txt at the next full rebuild.
RUN pip install --no-cache-dir fastembed "PyJWT>=2.8"

# Hugging Face model cache lives on the mounted /models volume so it survives container recreation
ENV HF_HOME=/models/hf

# Create persistent directory mounts
RUN mkdir -p /models /workspace /downloads /documents

# Copy project files
COPY . .

# Expose FastAPI backend port
EXPOSE 8000

# Set entrypoint to launch FastAPI backend
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
