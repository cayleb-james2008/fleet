"""Cosmos 3 image-to-video in four steps: a silent clip that starts from a picture."""
import modelopt.torch.quantization.backends.fp8_per_tensor_gemm  # noqa: F401  registers the FP8 layers
import torch
from diffusers import AutoModel, Cosmos3DistilledModularPipeline
from diffusers.utils import export_to_video, load_image
from modelopt.torch.opt import enable_huggingface_checkpointing
from PIL import Image

FPS = 24
SHAPES = {480: ((832, 480), (736, 544), (640, 640), (544, 736), (480, 832)),
          720: ((1280, 720), (1104, 832), (960, 960), (832, 1104), (720, 1280))}
pipe = None


def load(config):
    global pipe
    home = config['home']
    enable_huggingface_checkpointing()
    pipe = Cosmos3DistilledModularPipeline.from_pretrained(home)
    pipe.update_components(transformer=AutoModel.from_pretrained(f'{home}/transformer', torch_dtype=torch.bfloat16))
    pipe.load_components(pretrained_model_name_or_path=home, torch_dtype=torch.bfloat16)
    pipe.disable_safety_checker()  # NVIDIA's own switch; the checker is a separate download behind an account
    pipe.to('cuda')


def on_white(picture):
    return Image.alpha_composite(Image.new('RGBA', picture.size, 'white'), picture.convert('RGBA')).convert('RGB')


def make(job, files, out):
    want = job['options']
    picture = load_image(str(files[0]), convert_method=on_white)
    width, height = min(SHAPES[want['size']], key=lambda shape: abs(shape[0] / shape[1] - picture.width / picture.height))
    clip = pipe(prompt=job['prompt'], image=picture, num_frames=round(want['seconds'] * FPS / 4) * 4 + 1, width=width, height=height, fps=FPS,
                generator=torch.Generator('cuda').manual_seed(want['seed']), output='videos')
    export_to_video(clip, str(out / 'clip.mp4'), fps=FPS, macro_block_size=1)
    return {'width': width, 'height': height}