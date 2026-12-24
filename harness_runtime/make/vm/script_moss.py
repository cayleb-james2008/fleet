"""MOSS-SoundEffect v2: a sentence to a sound effect."""
import soundfile
import torch
from moss_soundeffect_v2 import MossSoundEffectPipeline

pipe = None


def load(config):
    global pipe
    pipe = MossSoundEffectPipeline.from_pretrained(config['home'], torch_dtype=torch.bfloat16, device='cuda')


def make(job, files, out):
    want = job['options']
    sound = pipe(prompt=job['prompt'], seconds=want['seconds'], num_inference_steps=want['steps'], seed=want['seed'])
    soundfile.write(out / f'sound.{want["format"]}', sound[0].float().cpu().numpy().T, pipe.sample_rate)
