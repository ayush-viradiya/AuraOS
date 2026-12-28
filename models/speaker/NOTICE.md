# Local speaker matching

The unchanged [CAM++ VoxCeleb model](https://www.modelscope.cn/models/iic/speech_campplus_sv_en_voxceleb_16k)
comes from [3D-Speaker](https://github.com/modelscope/3D-Speaker), exported by
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models).
See [Apache License 2.0](LICENSE-Apache-2.0.txt).

- File `3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx`
- SHA-256 `98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5`

The optional faster-whisper package already listed in requirements supplies
ONNX Runtime and [Silero VAD](https://github.com/snakers4/silero-vad).
Use the version with `assets/silero_vad_v6.onnx` (tested with faster-whisper
1.2.1). Neither the runtime nor the VAD file is bundled here. Both models
run on the CPU in a local worker process to avoid loading native inference
libraries into the Qt application. Setup and matching make no network requests.
