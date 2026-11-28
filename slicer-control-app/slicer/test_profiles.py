"""
slicer/test_profiles.py
Checks on saving and loading settings.

Run with: python3 -m slicer.test_profiles   (from slicer-control-app/)

Most of this is about reading a profile that no longer matches the schema,
because that is the case nobody notices. A profile saved today is loaded after a
setting has been added, removed or retyped, and the failure mode is silent: the
operator believes they restored a configuration and most of it is actually
defaults, or a value lands with the wrong type and the engine takes it anyway.
"""

import json
import os
import sys
import tempfile

from slicer import profiles, schema

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


def store(root, route="galvo"):
    return profiles.ProfileStore(root, route)


# ── the round trip ──────────────────────────────────────────────────────────

@check
def test_save_and_load_round_trips():
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        values = schema.defaults()
        values.update({"layer_height": 0.04, "infill_power": 63,
                       "engraving_mode": "engraving", "bed_width": 120.0})
        s.save("Steel 316L", values)
        report = s.load("Steel 316L")
        assert report.ok, (report.unknown, report.rejected)
        for key, want in (("layer_height", 0.04), ("infill_power", 63),
                          ("engraving_mode", "engraving"), ("bed_width", 120.0)):
            assert report.values[key] == want, (key, report.values[key])


@check
def test_names_are_listed_and_deleted():
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        for name in ("Zebra", "alpha", "Beta"):
            s.save(name, schema.defaults())
        assert s.names() == ["alpha", "Beta", "Zebra"], s.names()
        assert s.delete("Beta") is True
        assert s.names() == ["alpha", "Zebra"]
        assert s.delete("Beta") is False


@check
def test_routes_do_not_share_profiles():
    """A gantry profile is not a galvo profile. The two have no reason to agree
    on exposure, and offering one in the other's list invites loading it."""
    with tempfile.TemporaryDirectory() as d:
        store(d, "gantry").save("mine", schema.defaults())
        assert store(d, "gantry").names() == ["mine"]
        assert store(d, "galvo").names() == []


@check
def test_awkward_names_still_make_a_file():
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        s.save("../../etc/passwd", schema.defaults())
        written = os.listdir(s.dir)
        assert len(written) == 1, written
        assert "/" not in written[0] and ".." not in written[0], written


@check
def test_a_half_written_profile_cannot_replace_a_good_one():
    """Written beside and renamed, so an interrupted save does not leave a file
    that parses as valid JSON up to the point it was cut."""
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        v = schema.defaults()
        v["infill_power"] = 42
        s.save("p", v)
        assert not [f for f in os.listdir(s.dir) if f.endswith(".part")]
        assert s.load("p").values["infill_power"] == 42


# ── drift ───────────────────────────────────────────────────────────────────

@check
def test_a_setting_the_profile_never_had_keeps_its_default():
    """A profile written before a setting existed must not blank it."""
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        path = s.path_for("old")
        os.makedirs(s.dir, exist_ok=True)
        with open(path, "w") as f:
            json.dump({"format": 1, "route": "galvo", "name": "old",
                       "settings": {"layer_height": 0.06}}, f)
        report = s.load("old")
        assert report.values["layer_height"] == 0.06
        assert report.values["infill_power"] == schema.BY_KEY["infill_power"].default
        assert "infill_power" in report.missing
        assert report.ok, "a missing key is not a problem, just a note"


@check
def test_a_setting_the_schema_no_longer_has_is_dropped_and_reported():
    """Passing it through would reach slicing_data as a key the engine ignores,
    which is harmless and hides a typo forever."""
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        os.makedirs(s.dir, exist_ok=True)
        with open(s.path_for("stale"), "w") as f:
            json.dump({"format": 1, "settings": {"layer_height": 0.06,
                                                 "chamber_humidity": 12}}, f)
        report = s.load("stale")
        assert "chamber_humidity" not in report.values
        assert report.unknown == ["chamber_humidity"], report.unknown
        assert not report.ok
        assert any("not known" in n for n in report.notes()), report.notes()


@check
def test_a_choice_that_is_no_longer_offered_is_rejected():
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        os.makedirs(s.dir, exist_ok=True)
        with open(s.path_for("odd"), "w") as f:
            json.dump({"format": 1,
                       "settings": {"engraving_mode": "holography"}}, f)
        report = s.load("odd")
        assert report.values["engraving_mode"] == \
            schema.BY_KEY["engraving_mode"].default
        assert report.rejected and report.rejected[0][0] == "engraving_mode"
        assert not report.ok


@check
def test_json_has_no_tuples_so_pairs_come_back_as_lists():
    """Every pair-valued setting round-trips through JSON as an array, and the
    engine indexes them -- a list works, but the type drifting is how a later
    comparison stops matching."""
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        v = schema.defaults()
        v["infill_image_size"] = (3.0, 4.0)
        s.save("pair", v)
        raw = json.load(open(s.path_for("pair")))["settings"]["infill_image_size"]
        assert isinstance(raw, list), raw
        assert isinstance(s.load("pair").values["infill_image_size"], tuple)


@check
def test_a_value_outside_its_range_is_clamped():
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        os.makedirs(s.dir, exist_ok=True)
        with open(s.path_for("wild"), "w") as f:
            json.dump({"format": 1, "settings": {"contour_line_count": 9999}}, f)
        field = schema.BY_KEY["contour_line_count"]
        got = s.load("wild").values["contour_line_count"]
        assert field.maximum is None or got == field.maximum, (got, field.maximum)


@check
def test_an_empty_value_is_only_allowed_where_the_schema_allows_it():
    """None means "let the engine decide", and only some settings have that."""
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        os.makedirs(s.dir, exist_ok=True)
        with open(s.path_for("nulls"), "w") as f:
            json.dump({"format": 1, "settings": {"bed_height": None,
                                                 "layer_height": None}}, f)
        report = s.load("nulls")
        assert report.values["bed_height"] is None
        assert report.values["layer_height"] is not None
        assert any(k == "layer_height" for k, _v, _w in report.rejected), \
            report.rejected


@check
def test_runtime_keys_never_get_written():
    """A caller handing over slicing_data rather than form values would
    otherwise save the model path -- a profile naming last Tuesday's STL."""
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        v = schema.defaults()
        v.update({"model_file_path": "/tmp/whatever.stl",
                  "gcode_file_path": "/tmp/out.nc"})
        s.save("leaky", v)
        stored = json.load(open(s.path_for("leaky")))["settings"]
        assert "model_file_path" not in stored, stored.keys()
        assert "gcode_file_path" not in stored


@check
def test_a_corrupt_file_raises_rather_than_returning_nonsense():
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        os.makedirs(s.dir, exist_ok=True)
        with open(s.path_for("broken"), "w") as f:
            f.write("{not json")
        try:
            s.load("broken")
        except profiles.ProfileError:
            pass
        else:
            raise AssertionError("a corrupt profile was accepted")


@check
def test_a_missing_profile_says_so():
    with tempfile.TemporaryDirectory() as d:
        try:
            store(d).load("nope")
        except profiles.ProfileError as exc:
            assert "nope" in str(exc), exc
        else:
            raise AssertionError("loading a missing profile succeeded")


@check
def test_a_loaded_profile_still_satisfies_the_engine():
    from slicer import params
    with tempfile.TemporaryDirectory() as d:
        s = store(d)
        s.save("p", schema.defaults())
        class MS:
            x = y = z = 20.0
        data = params.build_slicing_data("/m.stl", "/o.nc", MS(),
                                         overrides=s.load("p").values)
        for key in params.REQUIRED_KEYS:
            assert data.get(key) is not None, key


def main():
    failures = 0
    for fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            failures += 1
            print(f"FAIL  {fn.__name__}: {exc}")
        else:
            print(f"ok    {fn.__name__}")
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
