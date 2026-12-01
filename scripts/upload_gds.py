"""
SPDX-License-Identifier: Apache-2.0
Copyright (C) 2026 Tiny Tapeout B.V.
Author: Uri Shaked

Upload shuttle project GDS/OAS files to S3/R2.

To run this script, you need to have the following environment variables set:

* AWS_ACCESS_KEY_ID - AWS access key
* AWS_SECRET_ACCESS_KEY - AWS secret key

You can also set the following environment variables:

* S3_ENDPOINT_URL - S3 endpoint URL (default: s3.amazonaws.com)
* S3_BUCKET - S3 bucket name (default: tt-shuttle-assets)

You can set these environment variables in a .env file in the same directory as this script.
"""

import argparse
import logging
import os
from pathlib import Path

import boto3
from dotenv import load_dotenv
from klayout.db import Layout

from render_projects import download_gds, fetch_projects_with_gds

SCRIPT_DIR = Path(__file__).parent


def write_gds_and_oas(layout_file: Path) -> tuple[Path, Path]:
    """KLayout detects the input format from the file contents, so this also
    fixes cached files whose extension doesn't match their format."""
    gds_file = layout_file.with_suffix(".gds")
    oas_file = layout_file.with_suffix(".oas")
    layout = Layout()
    layout.read(str(layout_file))
    layout.write(str(gds_file))
    layout.write(str(oas_file))
    return gds_file, oas_file


def main(shuttle_id: str, upload_bucket=None):
    for project in fetch_projects_with_gds(shuttle_id):
        macro = project["macro"]
        gds_file, oas_file = write_gds_and_oas(download_gds(shuttle_id, macro))

        if upload_bucket:
            logging.info("Uploading to S3...")
            with open(gds_file, "rb") as f:
                upload_bucket.put_object(
                    Key=f"{shuttle_id}/{macro}/{macro}.gds",
                    Body=f,
                )
            with open(oas_file, "rb") as f:
                upload_bucket.put_object(
                    Key=f"{shuttle_id}/{macro}/{macro}.oas",
                    Body=f,
                )


if __name__ == "__main__":
    load_dotenv()
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(description="Update shuttle index")
    parser.add_argument("shuttle_id", type=str, help="Shuttle ID")
    parser.add_argument(
        "--s3-endpoint",
        type=str,
        help="S3 endpoint",
        default=os.getenv("S3_ENDPOINT_URL", "s3.amazonaws.com"),
    )
    parser.add_argument(
        "--s3-bucket",
        type=str,
        help="S3 bucket",
        default=os.getenv("S3_BUCKET", "tt-shuttle-assets"),
    )
    args = parser.parse_args()

    s3 = boto3.resource("s3", endpoint_url=args.s3_endpoint)
    upload_bucket = s3.Bucket(args.s3_bucket)

    main(args.shuttle_id, upload_bucket=upload_bucket)
