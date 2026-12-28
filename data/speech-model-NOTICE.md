# English speech model

The Matty Plasma RPM includes `model.int8.onnx` and `tokens.txt` under `/usr/share/matty-plasma-speech/parakeet-tdt_ctc-110m-en/`.

- Work: [Parakeet TDT-CTC 110M PnC (en)](https://huggingface.co/nvidia/parakeet-tdt_ctc-110m), a speech recognition model
- Authors: the NVIDIA NeMo and Suno.ai teams. Copyright NVIDIA Corporation
- License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). It covers the model and disclaims warranties
- Changes: the [sherpa-onnx project](https://github.com/k2-fsa/sherpa-onnx) exported the CTC part of the model to the ONNX format and stored its weights as 8-bit integers. Matty uses both files as published in its [speech model release](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet_tdt_ctc_110m-en-36000-int8.tar.bz2), without further changes

NVIDIA and Suno.ai do not endorse Matty.
