# Review an annotation dataset before export

Use four released Python wheels to review a fictional annotation dataset.
Check the manifest, validate polygon vertices, convert a bounding box, and
compare the handoff with the declared taxonomy, images, and annotations. The
exercise runs offline after installation with Python 3.12 or 3.13 on Windows
or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check the manifest | [Annotation Manifest Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=annotation-manifest-checker) | Image coverage, label counts, and digests of the supplied declarations. |
| Validate the polygon | [Polygon Geometry Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=polygon-geometry-checker) | Vertex validity, exact area, and any edge contacts within the supplied image dimensions. |
| Convert the bounding box | [Bounding Box Contract Converter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=bounding-box-converter) | Exact normalized center coordinates, width, and height. |
| Review the handoff | [Annotation Export Handoff Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=annotation-export-handoff-checker) | The selected annotations, category mapping, expected counts, and whether approval records cover the selection. |

Each card includes a wheel URL, its SHA-256 digest, an install command, and a
runnable example. Coding agents can read the same setup details and the Python
API, CLI, and expected JSON under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/annotation-geometry/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/annotation-geometry-wheels-v1.0.0/integrations/annotation-geometry/exercise.py)
in a fresh project directory. Run these commands in an activated Python 3.12
or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four
[Annotation Geometry v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/annotation-geometry-wheels-v1.0.0).
See the [installation guide](README.md#install) to install from saved wheels.

The exercise returns `PASS` after checking four passing examples and four
records that require review.

| Check | Passing example | Review fixture |
| --- | --- | --- |
| Manifest | Each of the two declared images has one annotation. | A third image has no annotation and reports `IMAGES_UNANNOTATED`. |
| Polygon | The four supplied vertices form a valid polygon with area 800 square pixels. | A crossing ring reports `AREA_ZERO` and `EDGE_CONTACT`. |
| Bounding box | Pixel edges `[10, 10, 50, 30]` convert to normalized center, width, and height values `["1/4", "1/4", "1/3", "1/4"]`. | A right edge beyond the image width reports `BOX_OUTSIDE_FRAME`. |
| Handoff | The taxonomy, image, and annotation digests match the manifest. The selection is eligible for manual export review. | The selection lacks a required approval record and reports `APPROVAL_MISSING`. |

The exercise checks saved annotations and metadata. It leaves
`artifact_bytes_verified` and `dataset_export_performed` set to `false`.

## Call the Python API or CLI

Run this with the Polygon Geometry Checker's bundled example.

```python
from importlib.resources import files

from outlands_polygon_geometry_checker.polygons import check

sample = files("outlands_polygon_geometry_checker").joinpath("examples", "input.json")
report = check(sample.read_bytes())
assert report["status"] == "PASS"
assert report["assessment"]["valid_polygons"] == 1
assert report["assessment"]["polygons"][0]["area"]["exact_fraction"] == "800/1"
```

The command `outlands-polygon-geometry-checker-demo` runs the same fixture.
To check your own saved JSON, pass a file in the format specified in the
[component guide](components.json).

```text
outlands-annotation-manifest-checker --input manifest.json
outlands-polygon-geometry-checker --input polygons.json
outlands-bounding-box-converter --input boxes.json
outlands-annotation-export-handoff-checker --input handoff.json
```

The CLI exits with 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused
input or output, and 130 for interruption.
