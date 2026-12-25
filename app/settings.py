"""Small saved settings for TranPose Studio: theme and window look.

Stored as JSON in paths.user_data_dir() (settings.json). Reading never raises:
a missing or damaged file just gives the defaults.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULTS = {
    "theme": "",              # "" = follow Windows' light/dark setting
    "glass_mode": "solid",    # "frosted", "fade" or "solid"
    "glass_opacity": 60,      # 0..100
}


class Settings:
    def __init__(self, folder: Path):
        self.path = Path(folder) / "settings.json"
        self.data = dict(DEFAULTS)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k in DEFAULTS:
                    if k in raw and isinstance(raw[k], type(DEFAULTS[k])):
                        self.data[k] = raw[k]
        except (OSError, ValueError):
            pass

    def get(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key, value) -> None:
        self.data[key] = value
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass
