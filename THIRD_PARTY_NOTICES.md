# Licences

## Model weights: CC-BY-4.0

`model.safetensors` (the acoustic model) and the ONNX graphs `onnx/text_encoder.onnx` and `onnx/flow_decoder.onnx` (the same model, converted) are licensed under the Creative Commons Attribution 4.0 International licence (https://creativecommons.org/licenses/by/4.0/legalcode). They were trained on the Telugu part of the Rasa dataset by AI4Bharat (CC-BY-4.0, https://huggingface.co/datasets/ai4bharat/Rasa; credit: Praveen Srinivasa Varadhan, Ashwin Sankar, Giri Raju and Mitesh M. Khapra, *Rasa: Building Expressive Speech Synthesis Systems for Indian Languages in Low-resource Settings*, INTERSPEECH 2024).

When you use or share them, credit this model (link to its Hugging Face page) and the Rasa dataset (citation in README.md).

Changes made to the Rasa data before training: audio resampled from 48 kHz to 24 kHz; emotional-style recordings and clips shorter than 0.5 s or longer than 20 s removed; text normalised (Unicode NFC, numbers written out in words); rows whose text could not be read in Telugu script removed; training clips failing an automatic speech-recognition check removed (1.45 % female, 1.32 % male). No audio was otherwise altered.

`vocoder.safetensors` and `onnx/vocoder.onnx` are an unchanged copy (the latter converted to ONNX) of the pretrained Vocos weights `charactr/vocos-mel-24khz` (revision 0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21), released under the MIT licence by its authors and trained on LibriTTS (CC-BY-4.0).

## Code: MIT

The Python package in `indic_tiny_tts/` is released under the MIT licence:

```
MIT License

Copyright (c) 2026 Sulabh Katiyar

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Third-party code included

| Folder | Source | Licence | Licence text |
|---|---|---|---|
| `indic_tiny_tts/vendor/matcha/` | Matcha-TTS, https://github.com/shivammehta25/Matcha-TTS (modified, see `UPSTREAM.txt`) | MIT | `indic_tiny_tts/vendor/matcha/LICENSE` |
| `indic_tiny_tts/vendor/vocos/` | Vocos, https://github.com/gemelo-ai/vocos (subset, see `UPSTREAM.txt`) | MIT | `indic_tiny_tts/vendor/vocos/LICENSE` |
| `indic_tiny_tts/textnorm/_number_tables.py` | number word tables adapted from AI4Bharat indic-numtowords | MIT | `indic_tiny_tts/textnorm/LICENSE-indic_numtowords` |

No GPL component (such as eSpeak) is used or needed at any point of inference.

Durga uses Sulabh Katiyar's Indic Tiny TTS Telugu, unmodified acoustic graphs and vocoder, with the supplied female speaker. Audio samples consist of new recruitment text rendered using these weights. Model and attribution details: https://huggingface.co/sulabhkatiyar/indic-tiny-tts-telugu and https://huggingface.co/datasets/ai4bharat/Rasa.

Vosk Telugu small 0.42 and Vosk API are Apache 2.0. https://alphacephei.com/vosk/models
Whisper Base/Tiny and faster-whisper are MIT. Converted weights: https://huggingface.co/Systran/faster-whisper-base and https://huggingface.co/Systran/faster-whisper-tiny. Silero VAD uses the MIT-licensed graphs supplied by faster-whisper. ONNX Runtime is MIT. PyAV is BSD-3-Clause and its FFmpeg binaries have separate terms. SoundDevice and RapidFuzz are MIT. NumPy and psutil use BSD licenses. See each installed distribution and bundled binary for complete notices.
Hima ONNX and base model cards specify “other”. Commercial-use and training-data rights for the three named voices were not established. Hima is excluded from the installed voices.

Phase 3 comparison WAVs use Padmavathi medium, trained by PravalX and published in rhasspy/piper-voices (repository license MIT). The voice's model card identifies AI4Bharat IndicVoices-R as training data and attributes CC BY 4.0; the dataset metadata independently identifies CC BY 4.0. The samples are new Telugu synthesis, including resampled μ-law simulations. Piper 1.3.0 was run separately for evaluation. Its engine and model weights are not distributed in the application ZIP.
https://huggingface.co/rhasspy/piper-voices/tree/main/te/te_IN/padmavathi/medium
https://huggingface.co/datasets/ai4bharat/indicvoices_r
https://creativecommons.org/licenses/by/4.0/

The optional CPU throughput experiment used Qwen/Qwen2.5-0.5B-Instruct-GGUF, Apache 2.0, and llama.cpp build b12756, MIT. Neither is a runtime dependency.

The optional telugu-small recognizer uses ukta-app's INT8 CTranslate2 conversion of vasista22/whisper-telugu-small, Speech Lab, IIT Madras (Apache 2.0). The installer pins revision bbe04dab5f753b0fb572b2ce783ea07d8fd93cb0 and verifies the downloaded blobs. https://huggingface.co/ukta-app/whisper-telugu-ct2

The human read-speech evaluation uses eight recordings and references from the Telugu test split of Google FLEURS (Conneau et al., 2022), CC BY 4.0. The ZIP contains file identifiers and error totals; it excludes the FLEURS audio. https://huggingface.co/datasets/google/fleurs
