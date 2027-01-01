"""Puts llama.cpp's server and the CUDA libraries it needs into ./llama. For language models that vLLM cannot run on the card at hand."""
import hashlib
import subprocess
import urllib.request
from pathlib import Path

from worker import again

SOURCE = 'https://github.com/ggml-org/llama.cpp/releases/download/b13689'
FILES = {
    'llama-b13689-bin-ubuntu-cuda-12.8-x64.tar.gz': 'ffa0bc3461b9b395b26bacfe1eae9510725985e4f11042863e1df27ca1d423c0',
    'cudart-llama-b13689-bin-ubuntu-cuda-12.8-x64.tar.gz': '69ce15cf83e070d65208ad14df7edf9944b88873cf4e4c33c43f17541d2dc512',
}


def main(folder):
    folder.mkdir(exist_ok=True)
    for name, digest in FILES.items():
        got = folder / name
        again(lambda: urllib.request.urlretrieve(f'{SOURCE}/{name}', got))
        seen = hashlib.sha256()
        with open(got, 'rb') as handle:
            while part := handle.read(1 << 20):
                seen.update(part)
        if seen.hexdigest() != digest:
            raise SystemExit(f'{name} is not the file that was checked')
        subprocess.run(['tar', '-xzf', str(got), '-C', str(folder), '--strip-components=1'], check=True)
        got.unlink()


if __name__ == '__main__':
    main(Path('llama'))
