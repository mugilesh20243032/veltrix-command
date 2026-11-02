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

# Create persistent directory mounts
RUN mkdir -p /models /workspace /downloads /documents

# Copy project files
COPY . .

# Expose FastAPI backend port
EXPOSE 8000

# Set entrypoint to launch FastAPI backend
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
