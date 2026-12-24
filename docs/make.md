# fleet make

One command, and one MCP tool called `make`, for pictures, video, music, sound effects, voices, 3D models and batches of LLM questions. The work runs with open models on a Google Colab GPU in your own account, and the files land in the folder you name.

Linux or macOS. The GPUs need a paid Colab plan or compute units.

## Set it up once

```bash
uv tool install 'google-colab-cli==0.8.1'   # Google's own command
fleet make signin
```

`signin` opens Google's page, takes the code you paste, then offers the license pages of the models that want your agreement. Google's command keeps the sign-in in your system keyring. Fleet never reads it, and no account of yours is used on the rented machine: the models are public files, fixed to one version each. Every new machine fetches them from Hugging Face, because Google Drive would ask for a click in your browser each time.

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

1. It is checked first: files the model cannot read, options it does not have, a folder that cannot be written to. Past this point a mistake costs a machine start. Then it joins the line of its model. Everything in one line shares one machine, so the model loads once.
2. Fleet asks Colab for the 96 GB card (G4), then for smaller ones the model fits on, and for an H100 last, because it costs twice as much an hour. If none is free, the job goes on to the next best model of its type that has a smaller card, or this computer, to try. If the cards are not the trouble (nobody is signed in, the connection is down, or a notebook of your own takes the only place), only a model that runs on this computer takes over. A job that names its model with `--model` waits for that model instead. What is left stays in line: Fleet asks again every 90 seconds for 3 hours, then keeps the job for the next `fleet make`. The answer says all of this under `how`.
3. Files travel through Google's command and are checked on arrival. Nothing in your folder is ever overwritten.
4. When a line is done, its machine goes to the line that has waited longest and fits on it. Google may let an account have only one machine at a time, and a new one can be hours away. Fleet learns that limit from Google's own refusal, and the other lines then say which model they are waiting for.
5. With nobody waiting, the machine is shut down one minute after the last job, and Fleet checks with Google that it is gone. Until Google says so, that line rents no other. After 4 hours a machine takes no new work.

`fleet make stop` shuts down every machine this tool started and leaves the ones you opened yourself alone: Fleet asks Google for each machine under a name of its own, so it never has to guess whose one is. If Google does not confirm something, the answer says so and what to do. `fleet make numbers` shows what each kind of job really took, from the receipts of finished jobs.

## When something goes wrong

- **The connection drops.** The machine works on, and what it did meanwhile is read afterwards; nothing is made twice. After 10 minutes out of reach the job goes back in line.
- **A job is too much for the machine.** It fails with the reason, the model is loaded again, and the others go on. A job that takes its machine down twice, or works longer than 45 minutes (`job_max_s`), is given up.
- **A model does not start.** A second machine is tried, since a download may just have failed. If that fails too, the whole line fails with the reason, so it does not rent a third.
- **The folder is gone when the result arrives.** The answer says where the files are kept.
- **Fleet itself is killed.** The next `fleet make` shuts the machine down and does the job again. If there is none, the machine gives itself back about twelve minutes after its last job: as long as Fleet itself would wait for results through a dead connection.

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
| `defaults` | For each type a list, best first. The first model that takes this many input files and knows the given options gets the job; the ones after it step in when no card for it is free |
| `inputs` | Fewest and most input files |
| `input_names` | What a workflow of your own calls its files, in order, like `["START_IMAGE", "CONTROL_VIDEO"]`. The endings `_IMAGE`, `_VIDEO` and `_AUDIO` count |
| `vram_gb` | Memory it needs; decides which cards are asked for |
| `weights` | Files to download, under `repo@commit` on Hugging Face or under a web address. `=>` renames, `*` takes the whole repo, `* => folder` puts it in a folder |
| `lighter` | A list of versions for smaller cards, biggest first. Each has a `vram_gb` of its own and whatever else differs, mostly `weights` and `fill`. `at_most` holds number options down there, like `{"detail": 1024}`; the answer then says so under `lowered_for_this_card` |
| `options`, `limits`, `choices` | What a caller may change, with the default. A seed of -1 means a new one each time; the answer names the one used |
| `good_at`, `tips` | Shown to agents |
| `longest` | Most characters of prompt and options together, for a model that silently cuts longer text |
| `files` | What the input files are, if not the usual for the type: `picture`, `sound`, `text` or `any` |
| `json` | Options that hold a JSON object, like `["schema"]` |
| `needs_prompt` | `false` if a file alone is enough |
| `job_max_s` | Longest a single job may work, 2700 if not given |
| `before` | Shell commands to run on the machine: for `comfy` in ComfyUI's folder once it is installed, for `script` before the packages |
| `accept` | Page where the owner has to agree to the license; `fleet make signin` offers it |
| `gpus` | Only these cards, best first. `[]` means never on Colab |
| `local` | `{"ram_gb": 3}` if it may run on this computer |
| `english_only` | `true` keeps text in another alphabet from moving on to this model by itself |

**`"engine": "comfy"`** runs a ComfyUI workflow. Build it in ComfyUI, export it in API format into [`graphs/`](../harness_runtime/make/graphs) (or keep it anywhere and give its full path as `graph`), and write `{{PROMPT}}`, `{{SEED}}` or any other option name in capitals where the value belongs. Input files are `{{IN1_IMAGE}}`, `{{IN2_IMAGE}}`, or `_AUDIO` and `_VIDEO`; a loader without a file is dropped together with what works on it. `{{COUNT}}` is the number of input files. `{{CUTOUT}}` is true when picture 1 has a see-through background; a workflow that does not ask for it gets its pictures on white. `"nodes": {"https://github.com/...": "<commit>"}` adds custom nodes.

**`"engine": "script"`** is for a model without ComfyUI nodes: a file `vm/script_<name>.py` with `load(config)` and `make(job, files, out)`. `python` and `pip` describe its own environment. Whatever `make` returns comes back to the caller under `details`. A language model needs no new file: `"script": "llm"` starts vLLM with the options in `serve`, or the program in `server` (`qwen4` runs llama.cpp that way, fetched by `get_llama.py`). Its answers come back row by row as `answers.jsonl`; a row without an answer says why in `error`.

## Settings

In the same private `models.json`, under `settings`:

| Setting | Default | |
| --- | --- | --- |
| `linger_s` | 60 | How long a machine waits for another job before it is shut down |
| `retry_s`, `give_up_s` | 90, 10800 | How often and how long to ask again when no card is free |
| `setup_max_s` | 3600 | A model that is not ready by then is stuck, and its machine is shut down |
| `machine_max_s` | 14400 | A machine this old takes no new work; the job it is on may finish |
| `cpus` | all | Cores that jobs on this computer may use, like `"8-31"` |
| `keep_free_gb` | 16 | Memory that jobs on this computer leave alone |
| `resident` | none | The LLM that stays on, below |

## An LLM that stays on

Colab is only for work that ends; nothing is served from it. A model that has to stay on runs on this computer, through [llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server`:

```json
{"settings": {"resident": {"title": "My LLM", "file": "~/models/my-llm.gguf", "port": 8097, "ram_gb": 24, "args": ["-ngl", 99, "-c", 32768]}}}
```

`fleet make local start`, `stop` and `status` control it. It gets the lowest priority and a memory limit.