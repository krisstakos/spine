<h1><img src="web/logo.svg" width="32" height="32" alt=""> Spine</h1>

Explore a spine in cross section and in 3D. Scrub through slices, compare two planes side by side, then rotate the model and adjust the opacity of each layer.

[**Watch the 23-second demo**](https://github.com/skilldeliver/spine/raw/refs/heads/main/docs/demo.mp4) · [Run locally](#run-locally) · [Open your own files](#open-your-own-files)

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

## Open your own files

> **Keep source files and converted exports private.** Pixels can include text, and a mesh can preserve personal anatomy. The converters are not anonymization tools. Never commit real studies, exports, screenshots or recordings to a public repository.

The optional Python tools prepare trusted local files for the viewer. Use Python 3.12+ for both tools. Install the dependencies in a virtual environment outside the checkout.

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

The converter applies Marching Cubes, preserves separate vertebral labels, leaves surfaces open at scan boundaries and scales the model to fit the viewer. This repository does not run AI segmentation or include model weights.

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

Run `python -m unittest discover -s tests -v` after installing the optional dependencies. The tests generate their own inputs in temporary folders.

For the browser smoke test, start the viewer, then run `node tests/viewer.cjs` with Playwright and its Chromium browser installed. Set `SPINE_CPU=1` to exercise software rendering. The test checks playback, comparison, 3D controls, local imports and browser requests.

The bundled DM Sans font is distributed under the [SIL Open Font License](web/fonts/dmsans-OFL.txt).
