---
name: media-production
description: Make a picture, video clip, song, sound effect, voice line or 3D model with open models on a GPU, and plan and verify motion graphics, screen recordings and video deliverables.
---

# Media production

## Raw material

For a new or restyled picture, a clip, music, a sound effect, a voice line, a 3D model, or one LLM question asked over a whole file, use `fleet make KIND "what it should be" --in FILE --out FOLDER` (kinds: picture, video, music, sound, voice, 3d, text; how it works: `maker/HOW.md`). When a project says who draws its art, that comes first.

- Leave `--model` and `--set` alone at first; `fleet make` alone lists every option.
- It waits for the files. After a time-out go on with `fleet make wait JOB`. Never hand the same job in twice.
- Hand in everything of one type together: it shares one machine, and the model loads once.
- It uses the owner's Colab compute units. Make one, look at it, then the batch.
- Open, play or load every result before you use it, and carry out what its `license` line asks for, such as a credit or a note that it is AI-made.

## Finished pieces

Choose the tool from the deliverable and what is installed; use a dedicated video skill such as `video-production` when there is one, and follow the project's own production rules. For screen recordings, capture the real authorised workflow and keep its context: never present edited images, fictional inputs or an old build as live activity. For motion work, check timing, legibility, audio, dimensions, codecs and playback in the delivered file. Keep private information and credentials out of captures.