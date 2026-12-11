"""
Add a `timeline` object to each drug using Claude.

Claude reads the drug's DailyMed boxed_warning, warnings_and_precautions and
adverse_reactions text and returns day-based timeline entries in four
non-overlapping categories:

- adverse_events: when adverse events appear or peak, counted from drug start
- adverse_event_monitoring: scheduled, recurring monitoring
- adverse_event_triggered: windows that start at an event (e.g. after the last dose)
- adverse_event_other: any other numeric window

Each category is a dict of day window -> guidance, e.g. {"9-14": "Neutrophil nadir..."}.
"""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
from pydantic import BaseModel, Field
from utils import read_api_key, setup_logger

LABEL_SECTIONS = ('boxed_warning', 'warnings_and_precautions', 'adverse_reactions')
TIMELINE_CATEGORIES = (
	'adverse_events',
	'adverse_event_monitoring',
	'adverse_event_triggered',
	'adverse_event_other',
)

# A day window key: '7', '0-14' or '14+'
DAY_KEY_PATTERN = re.compile(r'^(\d+)(?:-(\d+)|(\+))?$')

SYSTEM_PROMPT = """\
You extract adverse event timelines from FDA DailyMed drug label safety sections.
Only report facts and timeframes explicitly stated in the label text.

Sort every timeline entry into exactly ONE of these four categories:
1) adverse_events: when adverse events appear, peak or occur, counted from starting the drug.
2) adverse_event_monitoring: scheduled or recurring monitoring and tests (CBC, liver tests,
   ECG/QTc, eye exams, blood pressure, ...) counted from starting the drug.
3) adverse_event_triggered: windows whose clock starts at a specific event rather than the
   first dose (after the last dose, after withholding or resuming for toxicity, before or
   after surgery, ...). State the triggering event in 'guidance'.
4) adverse_event_other: any other numeric window (e.g. prior-history exclusion windows).

The categories must not overlap: never report the same fact in more than one category.

Only include entries with an explicit numeric duration or timepoint. Write every 'days'
value in days, as a single number ('2'), a range ('0-14') or a lower bound ('14+').
Convert hours to days (48 hours -> '2', under 24 hours -> '0'), weeks x7
(Week 3 -> '21', within 2 weeks -> '0-14'), months x30 and years x365.
Keep qualifying context in 'guidance', not in 'days'. Skip unquantified phrases such as
'periodically' or 'at any time'. Return an empty list for a category with no entries.
"""


class TimelineEntry(BaseModel):
	days: str = Field(description="Day window: 'N', 'start-end' or 'N+'")
	guidance: str = Field(
		description='The adverse event, monitoring or action for that window'
	)


class Timeline(BaseModel):
	adverse_events: list[TimelineEntry]
	adverse_event_monitoring: list[TimelineEntry]
	adverse_event_triggered: list[TimelineEntry]
	adverse_event_other: list[TimelineEntry]


def empty_timeline() -> dict:
	return {category: {} for category in TIMELINE_CATEGORIES}


def normalize_day_key(raw_days: str) -> str | None:
	"""Turn '0 - 14 days' into '0-14'. Returns None if it is not a valid day window."""
	cleaned = re.sub(r'\bdays?\b', '', raw_days, flags=re.IGNORECASE)
	cleaned = re.sub(r'\s*(?:-|to|–|—)\s*', '-', cleaned.strip())
	cleaned = re.sub(r'\s+', '', cleaned)

	match = DAY_KEY_PATTERN.match(cleaned)
	if not match:
		return None

	start, end, plus = match.groups()
	if end is not None:
		low, high = sorted([int(start), int(end)])
		return str(low) if low == high else f'{low}-{high}'
	if plus:
		return f'{int(start)}+'
	return str(int(start))


def day_sort_key(day_key: str) -> tuple[int, int]:
	"""Sort windows by start day, then end day ('14+' sorts after '14-30')."""
	start, end, plus = DAY_KEY_PATTERN.match(day_key).groups()
	if end is not None:
		return (int(start), int(end))
	if plus:
		return (int(start), 10**9)
	return (int(start), int(start))


def build_timeline(parsed: Timeline) -> dict:
	"""
	Convert Claude's lists into sorted {day window: guidance} dicts.

	Entries sharing a window are joined with '; '. A guidance text that already
	appears in an earlier category is dropped, so categories never overlap.
	"""
	timeline = empty_timeline()
	seen_guidance = set()

	for category in TIMELINE_CATEGORIES:
		windows = {}
		for entry in getattr(parsed, category):
			day_key = normalize_day_key(entry.days)
			guidance = entry.guidance.strip()
			if not day_key or not guidance or guidance.lower() in seen_guidance:
				continue
			seen_guidance.add(guidance.lower())
			windows[day_key] = (
				f'{windows[day_key]}; {guidance}' if day_key in windows else guidance
			)

		timeline[category] = dict(
			sorted(windows.items(), key=lambda item: day_sort_key(item[0]))
		)

	return timeline


def build_user_prompt(drug: dict) -> str | None:
	"""Format the drug's label sections for Claude. Returns None when the label is empty."""
	label = drug.get('dailymed_label') or {}
	if not any(label.get(section) for section in LABEL_SECTIONS):
		return None

	return (
		f'Drug: {drug.get("title")}\n\n'
		f'BOXED WARNING:\n{label.get("boxed_warning") or "None"}\n\n'
		f'WARNINGS AND PRECAUTIONS:\n{label.get("warnings_and_precautions") or "None"}\n\n'
		f'ADVERSE REACTIONS:\n{label.get("adverse_reactions") or "None"}'
	)


def extract_timeline(
	client: anthropic.Anthropic,
	drug: dict,
	settings: dict,
	logger: logging.Logger,
) -> dict:
	"""Ask Claude for one drug's timeline."""
	user_prompt = build_user_prompt(drug)
	if user_prompt is None:
		return empty_timeline()

	response = client.beta.messages.parse(
		model=settings['model'],
		max_tokens=16000,
		system=SYSTEM_PROMPT,
		messages=[{'role': 'user', 'content': user_prompt}],
		output_format=Timeline,
		output_config={'effort': settings['effort']},
		# If the model declines a request, the API retries it on a fallback model
		betas=['server-side-fallback-2026-07-01'],
		fallbacks='default',
	)

	if response.stop_reason == 'refusal':
		logger.warning(
			f'Claude declined CID {drug.get("cid")}; leaving its timeline empty'
		)
		return empty_timeline()
	if response.stop_reason == 'max_tokens':
		message = (
			f'Timeline response for CID {drug.get("cid")} was cut off at max_tokens'
		)
		raise RuntimeError(message)

	return build_timeline(response.parsed_output)


def main(
	input_path: Path,
	output_path: Path,
	settings: dict,
	api_key: str | None,
	logger: logging.Logger,
) -> None:
	# Step 1: Load the enriched drugs
	logger.info(f'Step 1: Loading drugs from {input_path}')
	drugs = json.loads(input_path.read_text(encoding='utf-8'))
	logger.info(f'Loaded {len(drugs)} drugs')

	# Step 2: Extract a timeline for each drug with Claude
	logger.info(f'Step 2: Extracting timelines with {settings["model"]}')
	# With no key from the env file, the SDK uses its own credential lookup
	client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

	def add_timeline(drug: dict) -> None:
		drug['timeline'] = extract_timeline(client, drug, settings, logger)
		logger.info(f'Timeline done for CID {drug.get("cid")} ({drug.get("title")})')

	with ThreadPoolExecutor(max_workers=settings['workers']) as executor:
		# list() waits for every drug and re-raises the first error, if any
		list(executor.map(add_timeline, drugs))

	# Step 3: Save
	logger.info(f'Step 3: Writing {len(drugs)} drugs with timelines to {output_path}')
	output_path.parent.mkdir(parents=True, exist_ok=True)
	output_path.write_text(
		json.dumps(drugs, indent=2, ensure_ascii=False), encoding='utf-8'
	)


if __name__ == '__main__':
	# `snakemake` is provided by Snakemake when the rule runs this script
	logger = setup_logger(snakemake.log[0])  # noqa: F821
	logger.info('Starting timeline enrichment')

	keys = snakemake.params.api_keys  # noqa: F821
	main(
		input_path=Path(snakemake.input.adverse_enrichments),  # noqa: F821
		output_path=Path(snakemake.output.timeline_outputs),  # noqa: F821
		settings=snakemake.params.settings,  # noqa: F821
		api_key=read_api_key(keys['api_key_file'], keys['anthropic_key']),
		logger=logger,
	)
