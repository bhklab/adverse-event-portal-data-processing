"""
Fetch FDA approved cancer drugs (ATC L01 / L02) from AnnotationDB.

Steps
-----
1. Get every compound from /compound/all and keep the FDA approved CIDs.
2. Query /compound/many in batches to get full metadata (incl. DailyMed labels).
3. Keep compounds whose ATC code starts with L01 or L02.
4. Write only the requested fields to annotations.json.

An AnnotationDB API key is required: without it, ATC codes are never returned.
"""

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from utils import read_api_key, setup_logger

CANCER_ATC_PREFIXES = ('L01', 'L02')
REQUEST_RETRIES = 3
REQUEST_TIMEOUT_SECONDS = 180


def get_json(session: requests.Session, url: str, params: list | None = None) -> list:
	"""GET a JSON response, retrying a few times on network or server errors."""
	for attempt in range(1, REQUEST_RETRIES + 1):
		try:
			response = session.get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
			response.raise_for_status()
			return response.json()
		except requests.RequestException:
			if attempt == REQUEST_RETRIES:
				raise
			time.sleep(2 * attempt)
	return []


def get_atc_codes(compound: dict) -> list[str]:
	"""Return the compound's ATC codes as a list (the API may give a string or list)."""
	atc_code = compound.get('atc_code')
	if not atc_code:
		return []
	if isinstance(atc_code, list):
		return [str(code).strip() for code in atc_code]
	return [code.strip() for code in str(atc_code).split(';')]


def is_cancer_drug(compound: dict) -> bool:
	"""True when any ATC code starts with L01 or L02."""
	return any(code.startswith(CANCER_ATC_PREFIXES) for code in get_atc_codes(compound))


def select_fields(compound: dict, fields: list[str]) -> dict:
	"""
	Keep only the requested fields.

	Dotted names like 'dailymed_label.unii' are kept nested:
	{'dailymed_label': {'unii': ...}}
	"""
	selected = {}
	for field in fields:
		if '.' in field:
			parent, child = field.split('.', 1)
			parent_value = compound.get(parent) or {}
			selected.setdefault(parent, {})[child] = parent_value.get(child)
		else:
			selected[field] = compound.get(field)
	return selected


def main(
	output_path: Path,
	fields: list[str],
	settings: dict,
	api_key: str,
	logger: logging.Logger,
) -> None:
	base_url = settings['base_url']
	fetch_settings = settings['fetch']

	session = requests.Session()
	session.headers.update({'accept': 'application/json', 'X-API-Key': api_key})

	# Step 1: FDA approved CIDs from /compound/all
	logger.info('Step 1: Fetching all compounds from AnnotationDB /compound/all')
	all_compounds = get_json(session, base_url + settings['compound_all_path'])
	fda_cids = [
		compound['cid'] for compound in all_compounds if compound.get('fda_approval')
	]
	logger.info(
		f'Found {len(fda_cids)} FDA approved compounds out of {len(all_compounds)}'
	)

	# Step 2: Full metadata for the FDA approved CIDs from /compound/many
	logger.info(
		'Step 2: Fetching metadata for FDA approved compounds from /compound/many'
	)
	batch_size = fetch_settings['batch_size']
	batches = [
		fda_cids[start : start + batch_size]
		for start in range(0, len(fda_cids), batch_size)
	]

	def fetch_batch(cid_batch: list[int]) -> list:
		params = [('compound', str(cid)) for cid in cid_batch]
		params += [
			('format', 'json'),
			('label', str(fetch_settings['label']).lower()),
			('bioassay', 'false'),
			('mechanism', 'false'),
			('toxicity', 'false'),
			('indication', 'false'),
		]
		compounds = get_json(session, base_url + settings['compound_many_path'], params)
		time.sleep(fetch_settings['query_delay_seconds'])
		return compounds

	compounds = []
	with ThreadPoolExecutor(max_workers=fetch_settings['workers']) as executor:
		for batch_number, batch_compounds in enumerate(
			executor.map(fetch_batch, batches), start=1
		):
			compounds.extend(batch_compounds)
			logger.info(f'Fetched batch {batch_number}/{len(batches)}')

	# Step 3: Keep cancer drugs (ATC L01 / L02)
	logger.info('Step 3: Filtering compounds to ATC codes starting with L01 or L02')
	cancer_compounds = [compound for compound in compounds if is_cancer_drug(compound)]
	logger.info(f'Kept {len(cancer_compounds)} of {len(compounds)} compounds')

	# Step 4: Keep only the requested fields and save
	logger.info(f'Step 4: Writing {len(cancer_compounds)} compounds to {output_path}')
	annotations = [select_fields(compound, fields) for compound in cancer_compounds]
	output_path.parent.mkdir(parents=True, exist_ok=True)
	output_path.write_text(
		json.dumps(annotations, indent=2, ensure_ascii=False), encoding='utf-8'
	)


if __name__ == '__main__':
	# `snakemake` is provided by Snakemake when the rule runs this script
	logger = setup_logger(snakemake.log[0])  # noqa: F821
	logger.info('Starting AnnotationDB annotation fetch')

	keys = snakemake.params.api_keys  # noqa: F821
	api_key = read_api_key(keys['api_key_file'], keys['annotationdb_key'])
	if not api_key:
		message = f'{keys["annotationdb_key"]} not found; it is required to retrieve ATC codes'
		raise RuntimeError(message)

	main(
		output_path=Path(snakemake.output.annotationdb_outputs),  # noqa: F821
		fields=snakemake.params.fields,  # noqa: F821
		settings=snakemake.params.settings,  # noqa: F821
		api_key=api_key,
		logger=logger,
	)
