import os
import sys
import logging
from pathlib import Path
from huggingface_hub import snapshot_download

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("stt_model_downloader")

DEFAULT_MODEL = "Systran/faster-distil-whisper-medium.en"
FALLBACK_MODEL = "Systran/faster-whisper-small"

def download_model(model_id: str = DEFAULT_MODEL, target_dir: str = "./models/stt"):
    """Downloads a CTranslate2 Whisper model from Hugging Face if not already present."""
    model_folder_name = model_id.split("/")[-1]
    dest_path = Path(target_dir) / model_folder_name
    dest_path.mkdir(parents=True, exist_ok=True)

    expected_files = ["model.bin", "config.json", "vocabulary.json"]
    has_all_files = all((dest_path / f).exists() for f in expected_files)

    if has_all_files:
        logger.info(f"Model '{model_id}' is already present at: {dest_path.resolve()}")
        return str(dest_path.resolve())

    logger.info(f"Downloading model '{model_id}' from Hugging Face to '{dest_path.resolve()}'...")
    try:
        downloaded_path = snapshot_download(
            repo_id=model_id,
            local_dir=str(dest_path),
            local_dir_use_symlinks=False,
            ignore_patterns=["*.msgpack", "*.h5", "*.ot"]
        )
        logger.info(f"Model '{model_id}' downloaded successfully to: {downloaded_path}")
        return downloaded_path
    except Exception as e:
        logger.error(f"Failed to download '{model_id}': {e}")
        if model_id != FALLBACK_MODEL:
            logger.info(f"Attempting fallback model: '{FALLBACK_MODEL}'...")
            return download_model(FALLBACK_MODEL, target_dir)
        raise e

if __name__ == "__main__":
    model_to_download = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL
    download_model(model_to_download)
