import sys
from pathlib import Path
from loguru import logger
from config.settings import settings


def setup_logger():
    logger.remove()

    # Console output
    logger.add(
        sys.stdout,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <7}</level> | <level>{message}</level>",
        level="INFO",
        colorize=True,
    )

    # File output — Windows-safe (no rotation, no encoding arg, enqueue for async safety)
    log_path = Path(settings.log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger.add(
        str(log_path),
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {name}:{line} | {message}",
        level="DEBUG",
        enqueue=True,   # async-safe on Windows
        catch=True,     # never crash app due to log errors
    )

    logger.info("Logger ready -> {}", log_path)


setup_logger()
log = logger