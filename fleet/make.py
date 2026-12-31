"""fleet make: pictures, video, music, sound, voice, 3D models or LLM answers on the user's Google Colab (skill media-production)."""
import sys
from .store import ROOT, state_dir


def main(argv):
    sys.path.insert(0, str(ROOT / 'skills/media-production')); from maker import cli
    return cli.main(state_dir(), argv)
