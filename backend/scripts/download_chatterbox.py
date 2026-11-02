"""
ResembleAI Chatterbox TTS Local Model Downloader.
Downloads the complete 'ResembleAI/chatterbox' repository from Hugging Face into the local directory.
"""
import os
import sys
import logging
from pathlib import Path
from huggingface_hub import snapshot_download

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("chatterbox_downloader")

REPO_ID = "ResembleAI/chatterbox"

def get_target_dir() -> Path:
    # Check if running in Docker container (/models) or host (./models)
    if os.path.exists("/models"):
        dest = Path("/models/tts/chatterbox")
    else:
        root_dir = Path(__file__).resolve().parent.parent.parent
        dest = root_dir / "models" / "tts" / "chatterbox"
    dest.mkdir(parents=True, exist_ok=True)
    return dest

def download_chatterbox():
    target_dir = get_target_dir()
    logger.info(f"============================================================")
    logger.info(f"🚀 Starting download of '{REPO_ID}' to:")
    logger.info(f"   {target_dir}")
    logger.info(f"============================================================")

    try:
        downloaded_path = snapshot_download(
            repo_id=REPO_ID,
            local_dir=str(target_dir),
            local_dir_use_symlinks=False,
            resume_download=True
        )

        logger.info("✅ Chatterbox model download finished successfully!")
        logger.info(f"Files in {downloaded_path}:")
        total_bytes = 0
        for p in Path(downloaded_path).glob("*"):
            if p.is_file():
                size_mb = p.stat().st_size / (1024 * 1024)
                total_bytes += p.stat().st_size
                logger.info(f"  • {p.name} ({size_mb:.2f} MB)")

        logger.info(f"📦 Total Model Size: {total_bytes / (1024 * 1024):.2f} MB")
        return str(downloaded_path)

    except Exception as e:
        logger.error(f"❌ Failed to download Chatterbox model: {e}")
        sys.exit(1)

if __name__ == "__main__":
    download_chatterbox()
