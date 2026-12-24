"""`fleet make`: run a model for a picture, video, sound, voice, 3D model or batch of prompts, and hand back the files.

A thin layer over Google's own `colab` command (google-colab-cli). Jobs for the same model wait in one line and share one
machine, so the model loads once; the machine is shut down when the line is empty.
"""
