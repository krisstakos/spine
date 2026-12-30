# From MRI slices to a 3D spine

[Back to Spine](../README.md) · [DICOM preparation](prepare.py) · [AI segmentation](segment.py) · [Surface reconstruction](surfaces.py) · [Tests](test_pipeline.py)

Spine uses two passes of [TotalSpineSeg](https://github.com/neuropoly/totalspineseg) to label anatomy in a 3D MR volume. It then extracts a separate surface for each vertebra and disc, plus the canal envelope and spinal cord. The browser opens the resulting four layers without running the neural networks.

This is the reconstruction code adapted for one user-selected series at a time. It keeps the original CPU inference strategy, physical-space mesh processing and display checks. The demo on the front page is generated independently with [procedural geometry](../web/demo-model.js).

> **Use trusted inputs and keep the whole run private.** NIfTI files, labels, PLY surfaces, transforms, logs and JSON exports can reveal personal information. The scripts do not anonymize medical data. Use a private, unsynced working directory outside all Git checkouts. Never attach real outputs to a public report.

## What runs where

| Stage | What the code does | Implementation |
| --- | --- | --- |
| 1. Prepare | Sort slices by physical position, check spacing and convert DICOM LPS coordinates to NIfTI RAS. | [prepare.py](prepare.py) · [pydicom](https://github.com/pydicom/pydicom) · [NiBabel](https://github.com/nipy/nibabel) |
| 2. Segment | Run both networks on the CPU and map the predictions back to scanner coordinates. | [segment.py](segment.py) · [nnU-Net v2](https://github.com/MIC-DKFZ/nnUNet) · [PyTorch](https://github.com/pytorch/pytorch) |
| 3. Manage memory | Split large 3D convolutions along their output depth while retaining the input context required by each slab. | [bounded.py](bounded.py) · [network check](check_inference.py) |
| 4. Extract surfaces | Use Marching Cubes per label, keep raw masters and evaluate smoothed or simplified copies. | [surfaces.py](surfaces.py) · [scikit-image](https://github.com/scikit-image/scikit-image) · [Trimesh](https://github.com/mikedh/trimesh) · [fast-simplification](https://github.com/pyvista/fast-simplification) |
| 5. Check and display | Inspect topology, surface distances and contacts before viewing the local model. | [MeshLib](https://github.com/MeshInspector/MeshLib) · [importer](../web/import.js) · [WebGL renderer](../web/model-gpu.js) |

## Set up the optional tools

Start in the repository root. The commands below use a POSIX shell and Python 3.13. The ordinary browser demo does not need these packages.

```sh
python3.13 -m venv ../spine-reconstruction-env
source ../spine-reconstruction-env/bin/activate
python -m pip install -r reconstruction/requirements.txt
```

Use a dedicated environment. The upstream trainer installer writes a trainer module into the environment's nnU-Net package. The [requirements](requirements.txt) pin the direct dependencies used for the CPU workflow. Package availability varies by platform.

If you already have compatible two-stage labels, skip to [Build the surfaces](#build-the-surfaces). Otherwise download **both ZIPs** from the [official TotalSpineSeg r20260730 release](https://github.com/neuropoly/totalspineseg/releases/tag/r20260730). Put them in a separate folder such as `../weights`, keeping the release names.

- `Dataset101_TotalSpineSeg_step1_r20260730.zip`
- `Dataset102_TotalSpineSeg_step2_r20260730.zip`

Check the upstream terms before using the trained models. [segment.py](segment.py) verifies the published SHA-256 digests and extracts only the inference files. The repository contains no trained weights. Every inference run gets a new directory and its own copy of the checkpoints. Allow space for both archives, the extracted networks and the intermediate volumes.

## Prepare one series

These examples assume that `../private` already exists outside version control. Adjust the paths to your own folders. Use new output paths for every run.

```sh
python reconstruction/prepare.py ../private/series ../private/scan.nii.gz
```

Use a folder containing only one series of at least two aligned, regularly spaced classic MR DICOM slices. The [image reader limits](../README.md#mr-slices) apply. The stack preserves the unwindowed values and scanner geometry. If you already have a trusted 3D NIfTI scan with a valid affine and spatial units in millimetres, you can start with that file.

## Run both segmentation stages

```sh
python reconstruction/segment.py --weights ../weights --input ../private/scan.nii.gz ../private/prediction
```

The CPU runner uses one worker per stage. The convolution tiling reduces temporary memory use, but it does not cap total memory. Processing time and memory use depend on the input volume.

Open `../private/prediction/step2_output.nii.gz` alongside the original scan in a volume viewer. Check orientation, coverage and labels before meshing. The label grid can have different dimensions from the source. Compare in physical coordinates. The first-pass estimates are also retained for inspection.

**For oblique acquisitions**, the default preserves the scanner affine. The optional `--model-axes` takes three reviewed orientation letters, one per voxel axis. Use this only if you have independently established the correct index frame. It changes the inference coordinate frame without interpolating the input. The inverse rigid transform returns predictions to scanner space. The code rejects shear and handedness changes. It cannot verify that a chosen orientation is anatomically correct.

## Build the surfaces

```sh
python reconstruction/surfaces.py ../private/prediction/step2_output.nii.gz ../private/surfaces
python serve.py
```

Choose **Open file → Choose file** and open `../private/surfaces/model.spine-model.json`. The browser reads the file locally. Keep all files under `../private` out of Git.

The input must be an unscaled, integer NIfTI label map in millimetres. This path expects background 0, cord 1, canal 2, vertebrae 11–50 and discs 63–100. The canal envelope includes the cord. Actual layer availability depends on the segmentation. For simpler, manually assigned labels, use the [basic converter](../tools/convert_labels.py).

### Inspect the output

- Each part has an original `.ply` and a separate `-display.ply`. Their coordinates are in millimetres. `ras-from-mesh.txt` maps these meshes into scanner RAS. The browser export is centered and scaled for display.
- `checks.json` records connected components, open boundaries, winding, self-intersections and surface distances. The algorithm tries mild Gaussian smoothing and, away from cut ends, simplification. It preserves open acquisition boundaries and checks changes against each original surface. The 0.60 mm threshold, including a 0.04 mm search margin, limits display processing. It says nothing about segmentation accuracy.
- `contacts.json` lists contacts between parts before and after processing. Touching parts get an inset retry. The contact pass skips the cord because it sits inside the canal envelope. Remaining contacts and raw mesh defects need review.
- `bone-review.json` lists detached component candidates. **Nothing is removed automatically.** After inspecting the geometry, copy this file outside the run, put only reviewed `[triangle index, triangle count]` pairs from `candidates` into `islands` and rerun `surfaces.py` with a new output directory and `--exclude PATH_TO_COPY`. A changed mesh digest, unexpected size, repeated selection or attempt to remove a largest component stops the export. Exclusions affect only the final viewer JSON. Checks and PLY files describe the surfaces before exclusions.

## Verify without medical data

```sh
python -m unittest discover -s tests -p test_prepare.py
python reconstruction/test_pipeline.py
python reconstruction/bounded.py
python reconstruction/segment.py --weights ../weights --self-test ../private/network-check
```

The first three commands generate their own inputs. The last uses the two published networks on small synthetic tensors and checks tiled inference against standard inference. These checks cover implementation behavior. They do not validate clinical accuracy.

**Scope** — This workflow reconstructs one series. It omits patient-specific settings, review decisions, alternative-model experiments and comparison packages. Segmentation can miss or mislabel structures, and processing can change the visible geometry. Do not use the output for diagnosis, treatment planning or clinical measurements.
