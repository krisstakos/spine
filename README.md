<h1><img src="web/logo.svg" width="32" height="32" alt=""> Spine</h1>

Explore a spine in cross section and in 3D. Scrub through slices, compare two planes side by side, then rotate the model and adjust the opacity of each layer.

[**Watch the 23-second demo**](https://github.com/skilldeliver/spine/raw/refs/heads/main/docs/demo.mp4) · [MRI to 3D reconstruction](reconstruction/README.md) · [Run locally](#run-locally) · [Open your own files](#open-your-own-files)

[![Spine displaying a generated spine with separate controls for vertebrae, discs, canal and cord](docs/preview.png)](https://github.com/skilldeliver/spine/raw/refs/heads/main/docs/demo.mp4)

The example, screenshot and video are **entirely synthetic**. The browser builds a simplified spine from geometric shapes and computes cross sections from those same shapes. The grayscale texture is generated for the demo. No patient images or reconstructions are included.

## Run locally

Use Python 3.10+ and a modern browser. The demo needs no package install, build step or account.

```sh
git clone https://github.com/skilldeliver/spine.git
cd spine
python3 serve.py
```

On Windows, run `py -3 serve.py`. The launcher opens [127.0.0.1:8791](http://127.0.0.1:8791/) in your default browser. Use `--no-browser` to open it yourself or `--port 9000` to change the port. Press Ctrl+C in the terminal to stop the server.

- **Images** — Choose sagittal, coronal or axial slices. Drag the slider or press Space to play. Select **Compare**, then click a pane and choose its series. Use the window tool to adjust contrast.
- **3D model** — Drag to rotate, scroll to zoom and Shift-drag to pan. Toggle the vertebrae, discs, spinal canal and cord. Save a camera angle or adjust layer opacity. Saved views last for the current session.
- **Controls** — Open the question mark for help. Switch between English and German in the toolbar.

## Reconstruct a spine from MRI

[**Reconstruction guide and source code →**](reconstruction/README.md)

The optional Python pipeline turns one MR series into an interactive model. It runs locally on the CPU. The generated demo above works without it.

1. [Prepare a DICOM series](reconstruction/prepare.py) as a NIfTI volume, preserving the scanner geometry.
2. [Segment the anatomy](reconstruction/segment.py) with two passes of [TotalSpineSeg](https://github.com/neuropoly/totalspineseg), powered by [nnU-Net v2](https://github.com/MIC-DKFZ/nnUNet) and [PyTorch](https://github.com/pytorch/pytorch). [Tiled 3D convolutions](reconstruction/bounded.py) reduce temporary CPU memory use.
3. [Build and check the surfaces](reconstruction/surfaces.py) with Marching Cubes. Keep the original meshes and export a separate display copy for [Spine’s 3D viewer](web/model.js).

The [model weights](https://github.com/neuropoly/totalspineseg/releases/tag/r20260730) are distributed separately. Keep every input and output outside the checkout.

## Open your own files

> **Keep source files and converted exports private.** Pixels can include text, and a mesh can preserve personal anatomy. The converters are not anonymization tools. Never commit real studies, exports, screenshots or recordings to a public repository.

If you only need to view slices or already have a segmentation, use these lighter conversion tools. Use Python 3.12+ for both tools. Install the dependencies in a virtual environment outside the checkout.

```sh
python3 -m venv ../spine-env
source ../spine-env/bin/activate
python -m pip install -r tools/requirements.txt
```

On Windows PowerShell, create the environment with `py -3 -m venv ../spine-env` and activate it with `..\spine-env\Scripts\Activate.ps1`.

Choose one of these workflows. Replace the sample paths with paths to your own files. The output folder must already exist outside the checkout. The tools refuse to overwrite existing files.

### MR slices

```sh
python tools/convert_dicom.py ../private/series ../private/images.spine-study.json
```

Use a folder containing only classic, uncompressed, single-frame MR DICOM files from one study. The reader accepts unsigned little-endian MONOCHROME2 images with 12 or 16 stored bits, linear windowing, identity rescaling and regular slice geometry. Limits include 512 images, 32 series and 128 MiB of input. It orders slices by physical position and exports pixels, geometry and display settings.

### 3D surfaces

```sh
python tools/convert_labels.py ../private/labels.nii.gz ../private/model.spine-model.json
```

Start with an **existing segmentation** in an unscaled, integer 3D NIfTI file. The default mapping uses 0 for background, 1 for vertebrae, 2 for discs, 3 for canal and 4 for cord. Use `--totalspineseg` for compatible two-stage labels (1 cord, 2 canal, 11–50 vertebrae, 63–100 discs). Check your label scheme first.

The converter applies Marching Cubes, preserves separate vertebral labels, leaves surfaces open at scan boundaries and scales the model to fit the viewer. For the two-stage AI workflow, see the [reconstruction guide](reconstruction/README.md).

### View the result

Choose **Open file → Choose file** and select the JSON export. A study opens in Images and a mesh opens in 3D. Each import replaces the previous session. Choose **Open file → Return to demo** to restore the example.

The launcher listens on the loopback interface and serves a fixed list of UI assets. The browser reads the selected file in memory. There is no upload route, external analytics or remote font request. Keep the viewer local and use only trusted inputs.

**For exploration only.** The viewer is unvalidated for clinical use. The synthetic anatomy is simplified, imported segmentations can have errors, and measurements are estimates. Do not use it for diagnosis or treatment decisions.

## How it works

| Part | Implementation |
| --- | --- |
| [Example model](web/demo-model.js) and [slices](web/demo.js) | Procedural geometry, triangle intersections and grayscale shading |
| [Image viewer](web/pane.js) | Canvas 2D with 16-bit pixel input, windowing and playback |
| [3D viewer](web/model.js) | [WebGL 2](web/model-gpu.js) with a software rendering fallback |
| [Local import](web/import.js) | Two size-limited JSON formats with explicit field validation |
| [DICOM](tools/convert_dicom.py) and [NIfTI](tools/convert_labels.py) tools | pydicom, NiBabel, NumPy and scikit-image |

## Tests

Run `python -m unittest discover -s tests -v` after installing the optional dependencies. The tests generate their own inputs in temporary folders. See [reconstruction tests](reconstruction/README.md#verify-without-medical-data) for the optional pipeline.

For the browser smoke test, start the viewer, then run `node tests/viewer.cjs` with Playwright and its Chromium browser installed. Set `SPINE_CPU=1` to exercise software rendering. The test checks playback, comparison, 3D controls, local imports and browser requests.

The bundled DM Sans font is distributed under the [SIL Open Font License](web/fonts/dmsans-OFL.txt).
