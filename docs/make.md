# fleet make

One command, and one MCP tool called `make`, for pictures, video, music, sound effects, voices, 3D models and batches of LLM questions. The work runs with open models on a Google Colab GPU in your own account, and the files land in the folder you name.

Linux or macOS. The GPUs need a paid Colab plan or compute units.

## Set it up once

```bash
uv tool install 'google-colab-cli==0.8.1'   # Google's own command
fleet make signin
```

`signin` opens Google's page, takes the code you paste, then offers the license pages of the models that want your agreement. Google's command keeps the sign-in in your system keyring. Fleet never reads it, and no account of yours is used on the rented machine: the models are public files, fixed to one version each.

## Ask for something

```bash
fleet make picture "a clay fox, studio light" --out art/
fleet make picture "the character in picture 1, in the style of picture 2" --in fox.png --in style.png --out art/ --name fox
fleet make video "the fox jumps over the log" --in fox.png --out clips/ --set seconds=5
fleet make voice $'Welcome back.\nThe gates are open.' --out voice/ --set "voice=an old, amused innkeeper"
fleet make text "One line of flavour text for this item." --in items.csv --out answers/
fleet make                # what is in line, what is running, every model and option
```

An agent calls the tool with the same words: `make({type: "picture", prompt: "...", inputs: ["/full/path.png"], out: "/full/folder"})`. A job that needs longer than about 45 seconds comes back with an id; the agent calls again with only `job` to keep waiting.

The answer always says which model made it, on which GPU, how long it took, how many compute units it used, what was tried first if the big card was not free, the seed that gives the same result again, and the license with anything you owe (a credit, a notice that it is AI-made).

## What happens to a job

1. It joins the line of its model. Everything in one line shares one machine, so the model loads once.
2. Fleet asks Colab for the 96 GB card (G4), then for smaller ones the model fits on, and for an H100 last, because it costs twice as much an hour. If none is free, a few small models run on this computer at the lowest priority. Otherwise the job stays in line: Fleet asks again every 90 seconds for 3 hours, then keeps the job for the next `fleet make`.
3. Files travel through Google's command and are checked on arrival. Nothing in your folder is ever overwritten.
4. When a line is done, its machine goes to the line that has waited longest and fits on it. Google may let an account have only one machine at a time, and a new one can be hours away. Fleet learns that limit from Google's own refusal, and the other lines then say which model they are waiting for.
5. With nobody waiting, the machine is shut down one minute after the last job, and Fleet checks with Google that it is gone. If Fleet itself dies, the machine gives itself back a few minutes after the work stops, and no machine lives longer than 4 hours.

`fleet make stop` shuts down every machine this tool started and leaves the ones you opened yourself alone. `fleet make numbers` shows what each kind of job really took, from the receipts of finished jobs.

## Add or swap a model

A model is one entry in [`models.json`](../harness_runtime/make/models.json). To try one without changing Fleet, put the same thing in `models.json` in the `make` folder of Fleet's state directory (`~/.local/share/unified-agent-harness/make/`); it is laid over the shipped list, field by field.

```json
{
 "defaults": {"picture": ["my-model", "flux3"]},
 "models": {
  "my-model": {
   "type": "picture",
   "title": "My Model 2",
   "license": "Apache-2.0",
   "engine": "comfy",
   "graph": "my-model.json",
   "inputs": [0, 2],
   "vram_gb": 38,
   "weights": {"owner/repo@<commit>": ["diffusion_models/model.safetensors", "some/file.bin => vae/other-name.safetensors"]},
   "fill": {"MODEL": "model.safetensors"},
   "options": {"width": 1024, "height": 1024, "seed": -1, "steps": 30, "guidance": 4.0},
   "limits": {"steps": [4, 60]}
  }
 }
}
```

| Field | What it does |
| --- | --- |
| `defaults` | For each type a list; the first model that takes this many input files and knows the given options gets the job |
| `inputs` | Fewest and most input files |
| `vram_gb` | Memory it needs; decides which cards are asked for |
| `weights` | Files to download, under `repo@commit` on Hugging Face or under a web address. `=>` renames, `*` takes the whole repo, `* => folder` puts it in a folder |
| `lighter` | Other `vram_gb`, `weights` and `fill` for cards the full version does not fit on |
| `options`, `limits`, `choices` | What a caller may change, with the default. A seed of -1 means a new one each time; the answer names the one used |
| `good_at`, `tips` | Shown to agents |
| `longest` | Most characters of prompt and options together, for a model that silently cuts longer text |
| `before` | Shell commands to run on the machine: for `comfy` in ComfyUI's folder once it is installed, for `script` before the packages |
| `accept` | Page where the owner has to agree to the license; `fleet make signin` offers it |
| `gpus` | Only these cards, best first. `[]` means never on Colab |
| `local` | `{"ram_gb": 3}` if it may run on this computer |

**`"engine": "comfy"`** runs a ComfyUI workflow. Build it in ComfyUI, export it in API format into [`graphs/`](../harness_runtime/make/graphs), and write `{{PROMPT}}`, `{{SEED}}` or any other option name in capitals where the value belongs. Input files are `{{IN1_IMAGE}}`, `{{IN2_IMAGE}}`, or `_AUDIO` and `_VIDEO`; a loader without a file is dropped together with what works on it. `{{COUNT}}` is the number of input files. `{{CUTOUT}}` is true when picture 1 has a see-through background; a workflow that does not ask for it gets its pictures on white. `"nodes": {"https://github.com/...": "<commit>"}` adds custom nodes.

**`"engine": "script"`** is for a model without ComfyUI nodes: a file `vm/script_<name>.py` with `load(config)` and `make(job, files, out)`. `python` and `pip` describe its own environment. Whatever `make` returns comes back to the caller under `details`. A language model needs no new file: `"script": "llm"` starts vLLM with the options in `serve`, or the program in `server` (`hy-flash` runs llama.cpp that way).

## Settings

In the same private `models.json`, under `settings`:

| Setting | Default | |
| --- | --- | --- |
| `linger_s` | 60 | How long a machine waits for another job before it is shut down |
| `retry_s`, `give_up_s` | 90, 10800 | How often and how long to ask again when no card is free |
| `machine_max_s` | 14400 | No machine lives longer than this |
| `cpus` | all | Cores that jobs on this computer may use, like `"8-31"` |
| `keep_free_gb` | 16 | Memory that jobs on this computer leave alone |
| `resident` | none | The LLM that stays on, below |

## An LLM that stays on

Colab is only for work that ends; nothing is served from it. A model that has to stay on runs on this computer, through [llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server`:

```json
{"settings": {"resident": {"title": "My LLM", "file": "~/models/my-llm.gguf", "port": 8097, "ram_gb": 24, "args": ["-ngl", 99, "-c", 32768]}}}
```

`fleet make local start`, `stop` and `status` control it. It gets the lowest priority and a memory limit.