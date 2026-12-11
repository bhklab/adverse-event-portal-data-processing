"""
Download the CTCAE v6.0 spreadsheet and save the 'CTCAE v6.0 Clean Copy' tab as JSON.
"""

import logging
from io import BytesIO
from pathlib import Path

import pandas as pd
import requests
from utils import setup_logger

SHEET_NAME = 'CTCAE v6.0 Clean Copy'
REQUEST_TIMEOUT_SECONDS = 120


def main(output_path: Path, url: str, logger: logging.Logger) -> None:
	# Step 1: Download the spreadsheet
	logger.info(f'Step 1: Downloading CTCAE spreadsheet from {url}')
	response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
	response.raise_for_status()

	# Step 2: Read the clean copy tab
	logger.info(f"Step 2: Reading the '{SHEET_NAME}' tab")
	ctcae = pd.read_excel(BytesIO(response.content), sheet_name=SHEET_NAME)

	# Column names contain trailing non-breaking spaces (e.g. 'Grade 1 \xa0\xa0')
	ctcae.columns = [str(column).strip() for column in ctcae.columns]
	logger.info(f'Read {len(ctcae)} CTCAE terms')

	# Step 3: Save as JSON (one object per row)
	logger.info(f'Step 3: Writing CTCAE terms to {output_path}')
	output_path.parent.mkdir(parents=True, exist_ok=True)
	ctcae.to_json(output_path, orient='records', indent=2, force_ascii=False)


if __name__ == '__main__':
	# `snakemake` is provided by Snakemake when the rule runs this script
	logger = setup_logger(snakemake.log[0])  # noqa: F821
	logger.info('Starting CTCAE annotation fetch')

	main(
		output_path=Path(snakemake.output.ctcae_outputs),  # noqa: F821
		url=snakemake.params.settings['url'],  # noqa: F821
		logger=logger,
	)
