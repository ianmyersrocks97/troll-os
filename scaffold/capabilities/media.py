"""On-device image, video and audio adapters for the existing HIVE catalog."""
from . import media_audio, media_images, media_video

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [*media_images.TOOLS, *media_video.TOOLS, *media_audio.TOOLS]
