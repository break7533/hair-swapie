# Third-party components

The MIT license in `LICENSE` covers this repository's own code only. The components below keep their own licenses. Models are not stored in git. `scripts/fetch_models.sh` downloads them from their original sources, and the release build bundles them.

| Component | Source | License |
| --- | --- | --- |
| LaMa inpainting (ONNX export, `lama_fp32.onnx`) | [Carve/LaMa-ONNX](https://huggingface.co/Carve/LaMa-ONNX), based on [advimman/lama](https://github.com/advimman/lama) | Apache-2.0 |
| MediaPipe Selfie Multiclass segmenter (`selfie_multiclass_256x256.tflite`) | [Google MediaPipe](https://developers.google.com/edge/mediapipe/solutions/vision/image_segmenter) ([model card](https://huggingface.co/litert-community/MediaPipe-ImageSegmenter-Selfie-Multiclass)) | Apache-2.0 |
| MediaPipe Face Landmarker (`face_landmarker.task`) | [Google MediaPipe](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) | See Google's model card (not verified here) |
| Electron | [electron/electron](https://github.com/electron/electron) | MIT (Chromium licenses ship inside the app as `LICENSES.chromium.html`) |
| Python runtime (release build) | [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | Python Software Foundation License, plus the licenses of the bundled libraries |
| Python packages (mediapipe, onnxruntime, PyMatting, numba, scipy, numpy, opencv-contrib-python and their dependencies) | PyPI | Each package's own license, in its `*.dist-info` folder (inside the app at `Contents/Resources/python/lib/python3.12/site-packages`) |
