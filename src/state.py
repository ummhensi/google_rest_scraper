from __future__ import annotations

import os
from typing import Set

from src import config

SEEN_PATH = os.path.join(config.EXPORT_DIR, "seen_place_ids.txt")


def load_seen_place_ids() -> Set[str]:
	try:
		with open(SEEN_PATH, "r", encoding="utf-8") as f:
			return {line.strip() for line in f if line.strip()}
	except FileNotFoundError:
		return set()


def save_seen_place_ids(place_ids: Set[str]) -> None:
	os.makedirs(config.EXPORT_DIR, exist_ok=True)
	with open(SEEN_PATH, "w", encoding="utf-8") as f:
		for pid in sorted(place_ids):
			f.write(pid + "\n")
