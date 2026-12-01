# SPDX-License-Identifier: Apache-2.0
# This script creates renders of all the projects on a given Tiny Tapeout shuttle.
# Copyright (C) 2026 Tiny Tapeout B.V.
# Author: Uri Shaked

import argparse
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from klayout.db import Layout, SaveLayoutOptions
from klayout.lay import LayoutView

SCRIPT_DIR = Path(__file__).parent

TECHNOLOGIES = {
    "sky130A": {
        "boundary": "prBoundary.boundary",
        "hide_layers": ["areaid.standardc", "areaid.lowTapDensity"],
    },
    "sg13g2": {
        "boundary": "prBoundary.boundary",
        "hide_layers": ["prBoundary.boundary"],
    },
    "gf180mcuD": {
        "boundary": "PR_bndry",
        "hide_layers": ["PR_bndry", "V5_XTOR"],
    },
}


def download_gds_from_url(url: str, target_path: Path) -> Path:
    logging.info(f"Downloading GDS file from {url}")
    try:
        response = urllib.request.urlopen(url)
    except urllib.error.HTTPError as e:
        if e.code != 404 or not url.endswith(".gds"):
            raise
        url = url[:-4] + ".oas"
        logging.info(f"GDS not found, trying OAS file from {url}")
        response = urllib.request.urlopen(url)

    is_oas = url.removesuffix(".gz").endswith(".oas")
    target_path = target_path.with_suffix(".oas" if is_oas else ".gds")
    with open(target_path, "wb") as f:
        if url.endswith(".gz"):
            import gzip

            with gzip.GzipFile(fileobj=response) as gz:
                f.write(gz.read())
        else:
            f.write(response.read())

    return target_path


def download_gds_from_workflow_run(workflow_run_url: str, target_path: Path) -> Path:
    """
    Downloads the full-chip layout (OAS preferred, GDS fallback) from the
    `foundry_submission` artifact of a GitHub Actions workflow run, e.g.
    https://github.com/TinyTapeout/tinytapeout-sky-26e/actions/runs/46591458314
    """
    match = re.search(r"github\.com/([^/]+/[^/]+)/actions/runs/(\d+)", workflow_run_url)
    if not match:
        raise ValueError(f"Invalid GitHub workflow run URL: {workflow_run_url}")
    repo, run_id = match.groups()

    with tempfile.TemporaryDirectory() as tmp_dir:
        logging.info(
            f"Downloading foundry_submission artifact from {repo} run {run_id}"
        )
        subprocess.run(
            [
                "gh",
                "run",
                "download",
                run_id,
                "--repo",
                repo,
                "--name",
                "foundry_submission",
                "--dir",
                tmp_dir,
            ],
            check=True,
        )
        tmp_path = Path(tmp_dir)
        for pattern in ["oas/*.oas", "gds/*.gds"]:
            files = list(tmp_path.glob(pattern))
            if files:
                source = files[0]
                target = target_path.with_suffix(source.suffix)
                logging.info(f"Copying {source.relative_to(tmp_path)} to {target}")
                shutil.copy(source, target)
                return target
    raise Exception("No GDS/OAS file found in the foundry_submission artifact")


def find_cached_layout(target_path: Path) -> Path | None:
    for path in [target_path.with_suffix(".gds"), target_path.with_suffix(".oas")]:
        if path.exists():
            logging.info(f"Found existing layout at {path}, skipping download")
            return path
    return None


def fetch_shuttle(shuttle_id: str) -> dict:
    url = "https://index.tinytapeout.com/index.json"
    logging.info(f"Downloading index file from {url}")
    response = urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    )
    shuttles = json.load(response).get("shuttles", {})
    shuttle = next(
        (shuttle for shuttle in shuttles if shuttle["id"] == shuttle_id), None
    )
    if not shuttle:
        logging.error(f"Shuttle {shuttle_id} not found in the index")
        sys.exit(1)
    return shuttle


def download_chip_layout(shuttle: dict, gds_workflow_run_url: str | None) -> Path:
    target_path = SCRIPT_DIR / "gds" / shuttle["id"] / "chip.gds"
    cached_path = find_cached_layout(target_path)
    if cached_path:
        return cached_path
    if shuttle["gds_url"]:
        return download_gds_from_url(shuttle["gds_url"], target_path)
    if not gds_workflow_run_url:
        raise Exception(
            f"Shuttle {shuttle['id']} has no gds_url; pass --gds-workflow-run "
            "to download the chip GDS from a GitHub workflow run"
        )
    return download_gds_from_workflow_run(gds_workflow_run_url, target_path)


def is_only_in_chip_layout(macro: str) -> bool:
    """The chip ROM and micro tile containers have no per-project GDS."""
    return macro == "tt_um_chip_rom" or macro.startswith("tt_um_microtile_group_")


def extract_cell(chip_path: Path, macro: str, target_path: Path) -> Path:
    logging.info(f"Extracting {macro} from {chip_path}")
    layout = Layout()
    layout.read(str(chip_path))
    cell = next(
        (
            c
            for c in layout.each_cell()
            if c.name == macro or c.name.endswith(f"_{macro}")
        ),
        None,
    )
    if not cell:
        raise Exception(f"Cell {macro} not found in {chip_path}")
    target_path = target_path.with_suffix(chip_path.suffix)
    save_options = SaveLayoutOptions()
    save_options.add_cell(cell.cell_index())
    layout.write(str(target_path), options=save_options)
    return target_path


def download_gds(
    shuttle_id: str, macro: str, gds_workflow_run_url: str | None = None
) -> Path:
    target_path = SCRIPT_DIR / "gds" / shuttle_id / f"{macro}.gds"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    cached_path = find_cached_layout(target_path)
    if cached_path:
        return cached_path

    shuttle = fetch_shuttle(shuttle_id)
    if is_only_in_chip_layout(macro):
        chip_path = download_chip_layout(shuttle, gds_workflow_run_url)
        return extract_cell(chip_path, macro, target_path)
    gds_url = shuttle["project_gds_url_template"].format(macro=macro)
    return download_gds_from_url(gds_url, target_path)


def render_gds(
    gds_path: str,
    output_path: str,
    pdk: str,
    scale: float = 1.0,
):
    BOUNDARY_LAYER = TECHNOLOGIES[pdk]["boundary"]
    hide_layers = TECHNOLOGIES[pdk]["hide_layers"]

    lv = LayoutView()
    lv.load_layout(gds_path)
    lv.max_hier()
    lv.load_layer_props(SCRIPT_DIR / "lyp" / f"{pdk}.lyp")

    lv.set_config("background-color", "#ffffff")
    lv.set_config("grid-visible", "false")
    lv.set_config("text-visible", "false")
    lv.zoom_fit()

    bbox = None
    for layer in lv.each_layer():
        layer_name = layer.name or layer.source_name
        if pdk == "sky130A":
            layer_name = layer.name.split("-")[0].strip() if "-" else ""
        if layer_name == "":
            layer_name = f"{layer.source_layer}/{layer.source_datatype}"
        if layer_name == BOUNDARY_LAYER:
            bbox = layer.bbox()
            layer.visible = layer_name not in hide_layers
        elif hide_layers is not None:
            layer.visible = layer_name not in hide_layers and layer_name != ""
        else:
            layer.visible = layer_name != ""  # Hides the fill layers

    if bbox is None:
        raise ValueError(f"No bounding box found for '{BOUNDARY_LAYER}' layer")
    lv.zoom_box(bbox)

    lv.save_image(output_path, int(bbox.width() * scale), int(bbox.height() * scale))
    lv.destroy()


def fetch_projects_with_gds(shuttle_id: str) -> list[dict]:
    """Subtiles have no GDS of their own, except for micro tiles."""
    project_list_url = f"https://index.tinytapeout.com/{shuttle_id}.json"
    req = urllib.request.Request(
        project_list_url, headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req) as req:
        project_list = json.load(req)["projects"]
    project_list = [
        p
        for p in project_list
        if p.get("type") != "subtile" or p.get("tiles") == "micro"
    ]
    logging.info(f"Found {len(project_list)} projects in shuttle {shuttle_id}")
    return project_list


def main(shuttle_id: str, scale: float = 1.0, gds_workflow_run_url: str | None = None):
    project_list = fetch_projects_with_gds(shuttle_id)

    pdk = (
        "sg13g2"
        if shuttle_id.startswith("ttihp")
        else "gf180mcuD"
        if shuttle_id.startswith("ttgf")
        else "sky130A"
    )

    for project in project_list:
        logging.info(f"Rendering {project['macro']}")
        gds_file = download_gds(shuttle_id, project["macro"], gds_workflow_run_url)
        png_dir = SCRIPT_DIR / ".." / "shuttles" / shuttle_id / project["macro"]
        png_dir.mkdir(parents=True, exist_ok=True)

        logging.info(f"Rendering {png_dir / 'render.png'}")
        render_gds(
            gds_file,
            png_dir / "render.png",
            pdk=pdk,
            scale=scale,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Update shuttle index")
    parser.add_argument("shuttle_id", type=str, help="Shuttle ID")
    parser.add_argument(
        "--scale",
        type=float,
        default=5.0,
        help="Scale factor for the output image",
    )
    parser.add_argument(
        "--gds-workflow-run",
        type=str,
        help="GitHub workflow run URL to download the chip GDS (foundry_submission "
        "artifact) from, used for the chip ROM and micro tile containers when the "
        "shuttle has no gds_url",
    )

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    main(
        args.shuttle_id,
        scale=args.scale,
        gds_workflow_run_url=args.gds_workflow_run,
    )
