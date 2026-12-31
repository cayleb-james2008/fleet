"""Invent a voice from a description with Qwen3-TTS VoiceDesign and speak one sentence in it: MODEL ABOUT SENTENCE SEED TARGET."""
import sys

import soundfile
import torch
from qwen_tts import Qwen3TTSModel

model, about, sentence, seed, target = sys.argv[1:]
torch.manual_seed(int(seed))
voice = Qwen3TTSModel.from_pretrained(model, device_map='cuda:0', dtype=torch.bfloat16, attn_implementation='sdpa')
sounds, rate = voice.generate_voice_design(text=sentence, language='English', instruct=about)
soundfile.write(target, sounds[0], rate)
