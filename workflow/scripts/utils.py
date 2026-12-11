"""Small helpers shared by the pipeline scripts (logging and API keys)."""

import logging
import os
from pathlib import Path


def setup_logger(log_path: str) -> logging.Logger:
	"""Log to the rule's log file and to the terminal."""
	logging.basicConfig(
		level=logging.INFO,
		format='%(asctime)s - %(levelname)s - %(message)s',
		handlers=[logging.FileHandler(log_path), logging.StreamHandler()],
		force=True,
	)
	return logging.getLogger('pipeline')


def read_api_key(api_key_file: str, key_name: str) -> str | None:
	"""
	Return the value of `key_name` from the env file (lines like KEY=value).

	Falls back to an exported environment variable of the same name.
	Returns None when the key is not found in either place.
	"""
	env_path = Path(api_key_file)
	if env_path.is_file():
		for raw_line in env_path.read_text(encoding='utf-8').splitlines():
			line = raw_line.strip().removeprefix('export ').strip()

			# Skip blank lines and comments
			if not line or line.startswith('#'):
				continue

			name, separator, value = line.partition('=')
			if separator and name.strip() == key_name:
				# Remove optional surrounding quotes
				value = value.strip().strip('"').strip("'")
				if value:
					return value

	return os.environ.get(key_name) or None
