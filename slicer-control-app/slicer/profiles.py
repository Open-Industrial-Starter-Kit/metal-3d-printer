"""
slicer/profiles.py
Saving and loading a set of slicer settings.

220 settings is more than anyone retypes. A profile is the whole settings dict
written to JSON, per route -- a gantry profile and a galvo profile are not
interchangeable, because the two have no reason to agree on exposure or speed.

**Reading a profile is the part that needs care**, and it is why this is a
module rather than ``json.dump``. A profile saved today is read back after the
schema has changed, and three things can have happened:

* **A key was added.** The profile is silent about it, and the schema's default
  is the right answer. Anything else means a profile written before a setting
  existed can never pick it up.
* **A key was removed**, or was never ours. Passing it through would reach
  ``slicing_data`` as a key the engine ignores, which is harmless but hides a
  typo forever. It is dropped, and reported.
* **A value no longer fits** -- a choice that is no longer offered, a string
  where a number belongs, a JSON array where a tuple belongs (JSON has no
  tuples, so every pair-valued setting comes back as a list). Coerced where
  that is unambiguous, dropped and reported where it is not.

So :meth:`ProfileStore.load` returns the values *and* what it had to do to
them, rather than quietly handing back something that looks complete.

No Qt here, deliberately: the root directory is passed in. That keeps this
testable without a QApplication and keeps ``slicer/`` importable without a GUI,
which is the same reason ``model.py`` is separate from ``job.py``.
"""

import json
import os
import re
from datetime import datetime, timezone

from . import schema

#: Bumped only if the file layout itself changes, not when settings do --
#: settings drift is handled by reconciling against the schema on load.
FORMAT_VERSION = 1


class ProfileError(RuntimeError):
    """A profile cannot be read, or cannot be written."""


def safe_name(name):
    """A filename for a profile the operator named. Keeps it recognisable."""
    cleaned = re.sub(r"[^A-Za-z0-9 ._-]+", "", str(name)).strip(" .-_")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:64] or "profile"


class LoadReport:
    """What :meth:`ProfileStore.load` had to reconcile.

    ``ok`` being false does not mean the profile is unusable -- it means some of
    it was not applied, and the operator should know which part before they
    print something with a setting they believe they changed.
    """

    def __init__(self, name, values, missing=(), unknown=(), rejected=()):
        self.name = name
        #: Every schema key, defaults overlaid with whatever the profile had
        #: that still makes sense.
        self.values = values
        #: Keys the schema has and the profile did not: left at their defaults.
        self.missing = list(missing)
        #: Keys the profile had and the schema does not: dropped.
        self.unknown = list(unknown)
        #: ``(key, value, why)`` for values that could not be used.
        self.rejected = list(rejected)

    @property
    def ok(self):
        return not self.unknown and not self.rejected

    def notes(self):
        """Lines worth showing. Empty when the profile applied cleanly."""
        out = []
        if self.missing:
            out.append(
                f"{len(self.missing)} setting(s) were not in this profile and "
                f"stayed at their defaults"
                + (f": {', '.join(self.missing[:6])}"
                   + ("…" if len(self.missing) > 6 else "")
                   if len(self.missing) <= 12 else "."))
        if self.unknown:
            out.append(
                f"{len(self.unknown)} setting(s) in this profile are not known "
                f"to the slicer and were dropped: "
                f"{', '.join(self.unknown[:6])}"
                + ("…" if len(self.unknown) > 6 else ""))
        for key, value, why in self.rejected:
            out.append(f"{key}: {value!r} was not used -- {why}")
        return out


class ProfileStore:
    """Profiles on disk, under ``<root>/<route>/<name>.json``."""

    def __init__(self, root, route):
        self.route = route
        self.dir = os.path.join(root, route)

    # ── listing ─────────────────────────────────────────────────────────────

    def names(self):
        """Saved profile names, alphabetical, case-insensitively."""
        try:
            entries = os.listdir(self.dir)
        except OSError:
            return []
        names = [e[:-5] for e in entries if e.endswith(".json")]
        return sorted(names, key=str.lower)

    def path_for(self, name):
        return os.path.join(self.dir, f"{safe_name(name)}.json")

    def exists(self, name):
        return os.path.isfile(self.path_for(name))

    # ── writing ─────────────────────────────────────────────────────────────

    def save(self, name, values):
        """Write a profile. Returns the path.

        Only keys the schema knows are written. A caller handing over a dict
        built from a form cannot contain anything else, but a caller handing
        over ``slicing_data`` would -- it carries the model path and the output
        path, and a profile naming last Tuesday's STL is worse than useless.
        """
        clean = {k: v for k, v in values.items() if k in schema.BY_KEY}
        payload = {
            "format": FORMAT_VERSION,
            "route": self.route,
            "name": safe_name(name),
            "saved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "settings": clean,
        }
        try:
            os.makedirs(self.dir, exist_ok=True)
            target = self.path_for(name)
            # Write beside and rename, so an interrupted save cannot leave a
            # half-written profile that reads as valid JSON up to the cut.
            tmp = target + ".part"
            with open(tmp, "w") as f:
                json.dump(payload, f, indent=1, sort_keys=True)
            os.replace(tmp, target)
        except OSError as exc:
            raise ProfileError(f"Could not save profile {name!r}: {exc}")
        return target

    def delete(self, name):
        try:
            os.remove(self.path_for(name))
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise ProfileError(f"Could not delete profile {name!r}: {exc}")
        return True

    # ── reading ─────────────────────────────────────────────────────────────

    def load(self, name):
        """Read a profile and reconcile it against the schema.

        Returns a :class:`LoadReport`. Never raises for a value it cannot use --
        that is what the report is for -- but does raise if the file itself is
        unreadable, because there is nothing to report about.
        """
        path = self.path_for(name)
        try:
            with open(path) as f:
                payload = json.load(f)
        except FileNotFoundError:
            raise ProfileError(f"No profile named {name!r}.")
        except (OSError, json.JSONDecodeError) as exc:
            raise ProfileError(f"Could not read profile {name!r}: {exc}")

        if not isinstance(payload, dict) or "settings" not in payload:
            raise ProfileError(
                f"{os.path.basename(path)} is not a slicer profile.")
        stored = payload.get("settings")
        if not isinstance(stored, dict):
            raise ProfileError(
                f"{os.path.basename(path)} has no usable settings.")

        return reconcile(payload.get("name") or name, stored)


def reconcile(name, stored):
    """Fit a stored settings dict to the current schema. See :class:`LoadReport`."""
    values = schema.defaults()
    missing, unknown, rejected = [], [], []

    for key in sorted(values):
        if key not in stored:
            missing.append(key)

    for key, value in stored.items():
        field = schema.BY_KEY.get(key)
        if field is None:
            unknown.append(key)
            continue
        if value is None:
            # Only meaningful where the schema itself defaults to None, which
            # is how "let the engine decide" is expressed.
            if field.default is None:
                values[key] = None
            else:
                rejected.append((key, value, "this setting cannot be empty"))
            continue
        try:
            values[key] = schema.clamp(field, schema.coerce(field, value))
        except (TypeError, ValueError) as exc:
            rejected.append((key, value, str(exc) or "wrong type"))

    return LoadReport(name, values, missing, unknown, rejected)
