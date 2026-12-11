"""
Add a `ctcae_ae` list to each drug in annotations.json.

`ctcae_ae` holds every CTCAE MedDRA term ("CTCAE v6.0 MedDRA 28.0 Term") found in
the drug's DailyMed boxed_warning, warnings_and_precautions or adverse_reactions text.
An empty list means no CTCAE adverse event was found for that drug.
"""

import json
import logging
import re
from pathlib import Path

from utils import setup_logger

TERM_COLUMN = 'CTCAE v6.0 MedDRA 28.0 Term'
LABEL_SECTIONS = ('boxed_warning', 'warnings_and_precautions', 'adverse_reactions')


def build_term_pattern(term: str) -> re.Pattern:
	"""
	Build a case-insensitive regex for one CTCAE term.

	- Spaces and hyphens in the term match any run of spaces or hyphens
	  ("Febrile neutropenia" also matches "febrile-neutropenia").
	- An optional plural "s" / "es" is allowed ("Seizure" matches "seizures").
	- The match must be a whole word or phrase ("Rash" does not match "rashly").
	"""
	words = re.split(r'[\s\-]+', term.strip())
	body = r'[\s\-]+'.join(re.escape(word) for word in words)
	return re.compile(rf'(?<![A-Za-z0-9]){body}(?:s|es)?(?![A-Za-z0-9])', re.IGNORECASE)


def load_ctcae_patterns(ctcae_terms: list[dict]) -> dict[str, re.Pattern]:
	"""Map each CTCAE term to its regex, skipping catch-all 'Other, specify' terms."""
	patterns = {}
	for row in ctcae_terms:
		term = str(row.get(TERM_COLUMN) or '').strip()
		if not term or 'other, specify' in term.lower():
			continue
		patterns[term] = build_term_pattern(term)
	return patterns


def get_label_text(drug: dict) -> str:
	"""Join the drug's three DailyMed safety sections into one string."""
	label = drug.get('dailymed_label') or {}
	sections = [label.get(section) or '' for section in LABEL_SECTIONS]
	return ' '.join(sections)


def find_ctcae_terms(text: str, patterns: dict[str, re.Pattern]) -> list[str]:
	"""Return every CTCAE term that appears in the text."""
	if not text.strip():
		return []
	return [term for term, pattern in patterns.items() if pattern.search(text)]


def main(
	annotations_path: Path,
	ctcae_path: Path,
	output_path: Path,
	logger: logging.Logger,
) -> None:
	# Step 1: Load inputs
	logger.info('Step 1: Loading AnnotationDB annotations and CTCAE terms')
	drugs = json.loads(annotations_path.read_text(encoding='utf-8'))
	ctcae_terms = json.loads(ctcae_path.read_text(encoding='utf-8'))
	patterns = load_ctcae_patterns(ctcae_terms)
	logger.info(f'Loaded {len(drugs)} drugs and {len(patterns)} CTCAE terms')

	# Step 2: Match CTCAE terms against each drug's label text
	logger.info('Step 2: Matching CTCAE terms against DailyMed label sections')
	for drug in drugs:
		drug['ctcae_ae'] = find_ctcae_terms(get_label_text(drug), patterns)

	drugs_with_events = sum(1 for drug in drugs if drug['ctcae_ae'])
	logger.info(
		f'{drugs_with_events} of {len(drugs)} drugs have at least one CTCAE term'
	)

	# Step 3: Save
	logger.info(f'Step 3: Writing enriched drugs to {output_path}')
	output_path.parent.mkdir(parents=True, exist_ok=True)
	output_path.write_text(
		json.dumps(drugs, indent=2, ensure_ascii=False), encoding='utf-8'
	)


if __name__ == '__main__':
	# `snakemake` is provided by Snakemake when the rule runs this script
	logger = setup_logger(snakemake.log[0])  # noqa: F821
	logger.info('Starting DailyMed CTCAE enrichment')

	main(
		annotations_path=Path(snakemake.input.annotationdb_outputs),  # noqa: F821
		ctcae_path=Path(snakemake.input.ctcae_outputs),  # noqa: F821
		output_path=Path(snakemake.output.adverse_enrichments),  # noqa: F821
		logger=logger,
	)
