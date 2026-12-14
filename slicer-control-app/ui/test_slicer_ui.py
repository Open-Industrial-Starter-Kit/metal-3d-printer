"""
ui/test_slicer_ui.py
Checks on the slicer interface, driven headlessly.

Run with: QT_QPA_PLATFORM=offscreen python3 -m ui.test_slicer_ui
          (from slicer-control-app/)

The form is generated from ``slicer/schema.py``, so what needs testing is not
whether a label is right -- ``slicer/test_schema.py`` covers the table -- but
the places where a generated interface can quietly lose a value: a control whose
precision cannot hold what the engine needs, a group that was never opened and
so reports no value, a percentage shown but stored raw, and a saved profile
applied to a section that does not exist yet.

The slicing test needs PrusaSlicer and is skipped without it.
"""

import gc
import os
import struct
import sys
import tempfile

from PySide6.QtWidgets import (QApplication, QLabel, QSizePolicy,
                               QWidget)

from slicer import params, post as post_mod, schema
from slicer.olos.binary import prusa_slicer_available

CHECKS = []
_app = None


def check(fn):
    CHECKS.append(fn)
    return fn


def needs_prusa(fn):
    fn.needs_prusa = True
    return check(fn)


def _box_stl(path, w=20.0, h=20.0, d=1.0):
    v = [(0, 0, 0), (w, 0, 0), (w, h, 0), (0, h, 0),
         (0, 0, d), (w, 0, d), (w, h, d), (0, h, d)]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    tris = []
    for a, b, c, dd in quads:
        tris.append((v[a], v[b], v[c]))
        tris.append((v[a], v[c], v[dd]))

    def normal(t):
        (x1, y1, z1), (x2, y2, z2), (x3, y3, z3) = t
        ux, uy, uz = x2 - x1, y2 - y1, z2 - z1
        vx, vy, vz = x3 - x1, y3 - y1, z3 - z1
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
        return nx / ln, ny / ln, nz / ln

    with open(path, "wb") as f:
        f.write(b"\0" * 80)
        f.write(struct.pack("<I", len(tris)))
        for t in tris:
            f.write(struct.pack("<3f", *normal(t)))
            for pt in t:
                f.write(struct.pack("<3f", *pt))
            f.write(struct.pack("<H", 0))
    return path


def _two_box_stl(path):
    """Two cubes far apart, so PrusaSlicer reports two parts."""
    import slicer.test_model as tm
    tris = (tm._box_triangles(10.0, 10.0, 3.0)
            + tm._box_triangles(10.0, 10.0, 3.0, ox=40.0))
    return tm.write_binary(path, tris)


# ── the form ────────────────────────────────────────────────────────────────

@check
def test_form_reports_every_setting_even_from_unopened_groups():
    """Most groups are never opened, and their controls therefore do not exist.
    Reading only what was built would hand the engine a dict missing most of
    its keys -- a KeyError from six thousand lines in."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    built = sum(1 for g in form._groups.values() if g._built)
    assert built < len(form._groups), "every group was built eagerly"
    v = form.values()
    assert set(v) == set(schema.defaults()), \
        sorted(set(schema.defaults()) - set(v))


@check
def test_form_opens_at_schema_defaults_apart_from_the_layer_height():
    """One deliberate divergence, and it must stay the only one. OLOS ships
    layerHeight = 1 mm, which is not a powder-bed layer; the form opens at
    params.LAYER_HEIGHT_MM_TYPICAL instead."""
    from ui.slicer_form import SettingsForm, form_defaults
    v, d = SettingsForm().values(), schema.defaults()
    differing = {k for k in d if v[k] != d[k]}
    assert differing == {"layer_height"}, differing
    assert v["layer_height"] == params.LAYER_HEIGHT_MM_TYPICAL
    # And the declared opening state must match what the form actually does,
    # or Reset lands somewhere the form never started.
    assert form_defaults() == v, \
        {k: (form_defaults()[k], v[k]) for k in v if form_defaults()[k] != v[k]}


@check
def test_layer_height_can_hold_an_lpbf_layer():
    """The reason the override exists. OLOS's input declares step="0.1", which
    gives one decimal place, so 0.05 rounds to 0.1 and 0.075 -- the step in
    this machine's proven job files -- rounds to 0.1 as well."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    for want in (0.02, 0.03, 0.05, 0.075, 0.1, 0.2):
        form.apply({"layer_height": want})
        got = form.values()["layer_height"]
        assert abs(got - want) < 1e-9, f"{want} became {got}"


@check
def test_percent_fields_round_trip_as_fractions():
    """The engine wants 0.15; the operator reads 15 %. Storing what is shown
    would hand the engine 1500 %."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    pct = [f for f in schema.FIELDS if f.percent]
    assert pct, "no percent fields to check"
    form.apply({f.key: 0.25 for f in pct})
    out = form.values()
    for f in pct:
        assert abs(out[f.key] - 0.25) < 1e-9, (f.key, out[f.key])
        widget = None
        for g in form._groups.values():
            if f.key in g._controls:
                widget = g._controls[f.key][0]
        assert widget is not None and abs(widget.value() - 25.0) < 1e-6, \
            (f.key, widget.value() if widget else None)


@check
def test_applying_a_profile_reaches_unopened_groups():
    """A saved profile must land everywhere, including sections the operator
    has never expanded -- otherwise loading one silently keeps the defaults for
    most of it."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    deep = "slanted_surface_skin_power"      # Advanced, closed on construction
    group = schema.BY_KEY[deep].group
    assert not form._groups[group]._built, f"{group} was already built"
    form.apply({deep: 33})
    assert form._groups[group]._built, "apply did not build the group it needed"
    assert form.values()[deep] == 33


@check
def test_optional_fields_round_trip_as_none():
    """bed_height and slice_padding_mm mean "let the engine decide". Qt has no
    empty state for a spin box, so the minimum stands in for it; it has to come
    back as None and not as 0, which would be a square bed of zero width."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    optional = [f.key for f in schema.FIELDS if f.default is None]
    assert optional, "no optional fields to check"
    out = form.values()
    for key in optional:
        assert out[key] is None, (key, out[key])
    form.apply({optional[0]: 42.0})
    assert form.values()[optional[0]] == 42.0
    form.apply({optional[0]: None})
    assert form.values()[optional[0]] is None


@check
def test_a_form_with_nothing_opened_still_reports_its_own_defaults():
    """Every section now opens collapsed, so a part can be sliced without a
    single control ever being built. values() must still be what the form says
    it is -- it starts from form_defaults(), not schema.defaults(), and the two
    differ by exactly the overrides. Reading the schema's would have handed the
    engine OLOS's inherited 1 mm layer height for any part sliced without
    opening Layer Settings."""
    from ui.slicer_form import SettingsForm, form_defaults
    form = SettingsForm()
    assert not any(g._built for g in form._groups.values()), "a group was built"
    assert form.values() == form_defaults()
    assert form.values()["layer_height"] == params.LAYER_HEIGHT_MM_TYPICAL


@check
def test_the_galvo_panel_opens_at_galvo_speeds_not_the_gantrys():
    """A route's own defaults reach the form, its controls and its Reset.

    The reason this mechanism exists: every speed OLOS ships is a gantry speed,
    2000-3000 mm/min, and CPU-C obeys an F word literally -- so the galvo panel
    inheriting them had the mirrors marking at 33-50 mm/s instead of the
    hundreds of mm/s LPBF uses. GalvoPost.default_overrides is where the route
    says so."""
    from ui.slicer_form import SettingsForm, form_defaults
    from slicer.post import GalvoPost, GantryPost

    over = GalvoPost.default_overrides
    assert over, "the galvo route declares no defaults of its own"
    assert not GantryPost.default_overrides, \
        "the gantry route is OLOS unchanged and must declare none"

    galvo = SettingsForm(route_defaults=over)
    gantry = SettingsForm(route_defaults=GantryPost.default_overrides)

    # Reported from an unopened form...
    for key, want in over.items():
        assert galvo.values()[key] == want, (key, galvo.values()[key], want)
        assert gantry.values()[key] == schema.defaults()[key], key

    # ...and the same once a control has actually been built, which is a
    # separate path: _Group resolves its opening value per control rather
    # than having apply() reach in afterwards.
    for group in galvo._groups.values():
        if any(f.key in over for f in group._fields):
            group._build()
    for key, want in over.items():
        assert galvo.values()[key] == want, ("built", key, galvo.values()[key])

    # Reset means "back to how THIS route opened", not the schema's.
    galvo.reset()
    for key, want in over.items():
        assert galvo.values()[key] == want, ("after reset", key)
    assert galvo.values() == form_defaults(over)

    # And the whole point: no marking speed left at a gantry feed. The route
    # overrides every speed that becomes an F word on a scan path.
    for key, want in over.items():
        if key.endswith("_speed"):
            assert want >= 20000, (key, want, "still a gantry feed")


@check
def test_form_values_satisfy_the_engine():
    from ui.slicer_form import SettingsForm
    class MS:
        x = y = z = 20.0
    data = params.build_slicing_data("/m.stl", "/o.nc", MS(),
                                     overrides=SettingsForm().values())
    for key in params.REQUIRED_KEYS:
        assert data.get(key) is not None, key


# ── the page ────────────────────────────────────────────────────────────────

@check
def test_the_page_offers_both_routes_lazily():
    from ui.pages.cam import CamPage, MODES
    page = CamPage()
    assert [m[0] for m in MODES] == ["gantry", "galvo"]
    assert not page._panels, "a panel was built before the page was shown"
    page.set_mode("galvo")
    assert set(page._panels) == {"galvo"}, set(page._panels)
    page.shutdown()


@check
def test_the_two_routes_keep_separate_settings():
    """They are not two views of one configuration. The galvo marks a fixed
    field with no gantry inertia; the gantry drags the optical head along every
    path. Their exposure has no reason to agree, and switching tabs must not
    carry one's numbers into the other."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    page.set_mode("galvo")
    page._panels["gantry"]._form.apply({"infill_power": 11, "infill_speed": 1100})
    page._panels["galvo"]._form.apply({"infill_power": 88, "infill_speed": 8800})
    g = page._panels["gantry"]._form.values()
    v = page._panels["galvo"]._form.values()
    assert (g["infill_power"], g["infill_speed"]) == (11, 1100), g["infill_power"]
    assert (v["infill_power"], v["infill_speed"]) == (88, 8800), v["infill_power"]
    page.shutdown()


@check
def test_every_panels_route_switch_follows_the_page():
    """Each panel draws its own copy of the switch, so that two buttons do not
    need a row between the top of the page and the part. Copies can disagree,
    so the page sets the route on all of them and this checks it does."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    page.set_mode("galvo")

    def checked(panel):
        return [b.text() for b in panel._route_group.buttons() if b.isChecked()]

    assert checked(page._panels["gantry"]) == ["Galvo"], "a stale switch"
    assert checked(page._panels["galvo"]) == ["Galvo"]

    # Clicking the switch inside a panel must move the page, not just itself.
    page._panels["galvo"]._on_route("gantry")
    assert page.current_mode() == "gantry"
    assert checked(page._panels["galvo"]) == ["Gantry"]
    assert checked(page._panels["gantry"]) == ["Gantry"]
    page.shutdown()


@check
def test_the_route_descriptions_survive_as_tooltips():
    """They used to be a paragraph beside the model name, costing a row to
    restate the two words on the buttons. Moved, not deleted."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    tips = [b.toolTip() for b in page._panels["gantry"]._route_group.buttons()]
    assert all(tips), tips
    assert any("mirrors scan" in t for t in tips), tips
    page.shutdown()


@check
def test_each_route_gets_the_right_post():
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    page.set_mode("galvo")
    assert isinstance(page._panels["gantry"]._post, post_mod.GantryPost)
    assert isinstance(page._panels["galvo"]._post, post_mod.GalvoPost)
    page.shutdown()


@check
def test_export_root_contains_what_the_panels_write():
    """main_window checks containment against export_root() before unlinking an
    uploaded export, so a panel writing outside it would leave files behind
    forever."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    root = os.path.realpath(page.export_root())
    panel_root = os.path.realpath(page._panels["gantry"]._export_root)
    assert os.path.commonpath([panel_root, root]) == root, (panel_root, root)
    page.shutdown()


@check
def test_a_model_that_cannot_be_read_is_reported_not_raised():
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    panel = page._panels["gantry"]
    with tempfile.TemporaryDirectory() as d:
        bad = os.path.join(d, "bad.stl")
        with open(bad, "w") as f:
            f.write("not a mesh\n")
        panel.load_model(bad)
    assert panel._model is None, "an unreadable model was accepted"
    assert panel._notes.notes, "nothing was reported to the operator"
    page.shutdown()


@check
def test_actions_are_disabled_until_there_is_something_to_export():
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("galvo")
    panel = page._panels["galvo"]
    assert not panel._slice_btn.isEnabled(), "Slice enabled with no model"
    assert not panel._save_btn.isEnabled(), "Save enabled with no program"
    assert not panel._send_btn.isEnabled(), "Send enabled with no program"
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "box.stl")))
        assert panel._slice_btn.isEnabled(), "Slice disabled with a model loaded"
        assert not panel._send_btn.isEnabled(), "Send enabled before slicing"
    page.shutdown()


@check
def test_a_part_too_large_for_the_bed_is_reported_on_load():
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("galvo")
    panel = page._panels["galvo"]
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "big.stl"), 200.0, 20.0, 1.0))
        assert panel._notes.notes, "an oversized part drew no warning"
    page.shutdown()


@needs_prusa
def test_the_background_inspection_lands():
    """The manifold and part-count checks come from PrusaSlicer, which is a
    subprocess and must not run on the main thread -- opening a file froze the
    window for as long as the launch took. Asynchronous is only an improvement
    if the result still arrives, so this waits for it."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    panel = page._panels["gantry"]
    with tempfile.TemporaryDirectory() as d:
        # Two separate cubes: PrusaSlicer reports number_of_parts = 2, which
        # the panel turns into a warning the operator sees before printing.
        path = os.path.join(d, "two.stl")
        _two_box_stl(path)
        panel.load_model(path)
        assert panel._model is not None
        assert panel._model.info is None, "the inspection ran synchronously"
        assert panel._inspect is not None, "no inspection was started"
        assert panel._inspect.wait(60000), "the inspection did not finish"
        QApplication.processEvents()
        assert panel._model.info is not None, "the report never arrived"
        assert panel._model.info["number_of_parts"] == 2, panel._model.info
        assert any("separate parts" in n.text for n in panel._notes.notes), \
            panel._notes.notes
    page.shutdown()


@check
def test_the_form_shows_only_what_applies():
    """OLOS never shows all its controls at once, and neither should this.
    Flipping Solid Object swaps which half is on screen."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    total = sum(1 for f in schema.FIELDS if f.editable)

    at_defaults = sum(g.apply_relevance(form.values())
                      for g in form._groups.values())
    assert at_defaults < total / 2, (at_defaults, total)

    form.apply({"solid_mode_enabled": True})
    in_solid = sum(g.apply_relevance(form.values())
                   for g in form._groups.values())
    assert in_solid != at_defaults, "solid mode changed nothing"

    # and the dict handed to the engine is unaffected by any of it
    assert set(form.values()) == set(schema.defaults())


@check
def test_searching_finds_settings_in_unopened_sections():
    """Most sections are collapsed, so a search that only looked at built
    controls would miss nearly everything."""
    from ui.slicer_form import SettingsForm
    form = SettingsForm()
    hits = sum(g.apply_filter("recoater") for g in form._groups.values())
    assert hits >= 3, hits
    none = sum(g.apply_filter("zzzznotasetting") for g in form._groups.values())
    assert none == 0, none


# ── profiles ────────────────────────────────────────────────────────────────

@check
def test_a_profile_round_trips_through_the_panel():
    """Saved from the form, loaded back into it, including into groups the
    operator never opened."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        panel._form.apply({"layer_height": 0.04, "infill_power": 61,
                           "slanted_surface_skin_power": 39})
        panel._profiles.save("Test", panel._form.values())
        panel._form.reset()
        assert panel._form.values()["infill_power"] != 61
        panel._refresh_profiles(select="Test")
        panel._on_profile_chosen(panel._profile_box.findText("Test"))
        v = panel._form.values()
        assert v["layer_height"] == 0.04, v["layer_height"]
        assert v["infill_power"] == 61
        assert v["slanted_surface_skin_power"] == 39
        panel.shutdown()


@check
def test_the_two_routes_do_not_see_each_others_profiles():
    """A gantry profile is not a galvo profile, and offering one in the other's
    list is an invitation to load it."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        root = os.path.join(d, "profiles")
        a = SlicerPanel(post_mod.GantryPost(), os.path.join(d, "o1"),
                        profile_root=root)
        b = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "o2"),
                        profile_root=root)
        a._profiles.save("Mine", a._form.values())
        a._refresh_profiles()
        b._refresh_profiles()
        assert "Mine" in [a._profile_box.itemText(i)
                          for i in range(a._profile_box.count())]
        assert "Mine" not in [b._profile_box.itemText(i)
                              for i in range(b._profile_box.count())]
        a.shutdown(); b.shutdown()


@check
def test_loading_a_drifted_profile_says_what_it_could_not_apply():
    """A profile that silently loads half of itself is worse than one that
    fails, because the operator believes the configuration is restored."""
    import json
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        root = os.path.join(d, "profiles")
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=root)
        store = panel._profiles
        os.makedirs(store.dir, exist_ok=True)
        with open(store.path_for("Old"), "w") as f:
            json.dump({"format": 1, "settings": {"layer_height": 0.06,
                                                 "chamber_humidity": 12}}, f)
        panel._refresh_profiles(select="Old")
        panel._on_profile_chosen(panel._profile_box.findText("Old"))
        assert panel._form.values()["layer_height"] == 0.06
        assert "chamber_humidity" in panel._profile_note.text(), \
            panel._profile_note.text()
        panel.shutdown()


@check
def test_reset_returns_the_form_to_its_opening_state():
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        opening = panel._form.values()
        panel._form.apply({"infill_power": 7, "layer_height": 0.19})
        panel._reset_settings()
        assert panel._form.values() == opening
        panel.shutdown()


# ── the whole way through ───────────────────────────────────────────────────

def _run_slice(panel, timeout_ms=180000):
    """Wait for the worker, then let its signals land.

    Not an event loop waiting on ``finished``: that races, and the first
    version of this helper lost the race every time. ``QThread.finished`` is
    delivered through the main thread's event queue, so connecting to it after
    ``start()`` misses an emission that has already happened -- and a five-layer
    box slices in under a second, so it always had. Each test then sat out its
    full timeout.

    Blocking on ``wait()`` is deterministic, and ``processEvents`` afterwards
    delivers the queued ``progress``, ``done`` and ``finished`` emissions that
    the panel's own slots are connected to.
    """
    task = panel._task
    if task is None:
        return
    assert task.wait(timeout_ms), "the slice did not finish in time"
    QApplication.processEvents()


@needs_prusa
def test_slicing_through_the_panel_produces_a_program_and_notes():
    """The whole path: model in, settings from the form, engine, post-processor,
    a file on disk and notes on screen."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("galvo")
    panel = page._panels["galvo"]
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "box.stl"), 20.0, 20.0, 1.0))
        panel._form.apply({"layer_height": 0.2, "layer_speed": 1000})
        panel._start_slice()
        assert panel._task is not None, "no task started"
        _run_slice(panel)

        assert panel._result is not None, "slicing produced no result"
        assert os.path.isfile(panel._out_path), panel._out_path
        text = open(panel._out_path).read()
        assert "M611" in text, "the galvo route wrote an unrouted program"
        assert panel._notes.notes, "no notes were shown"
        # CPU-B enforces no soft limits, so nothing here may refuse the
        # program: a panel that still measured it against the envelope the
        # firmware stopped enforcing would block a job the machine accepts.
        assert panel._result.ok, [n.text for n in panel._result.notes
                                  if n.severity == "fail"]
        assert not panel.blocking_failures(), panel.blocking_failures()
    page.shutdown()


@needs_prusa
def test_the_gantry_route_writes_an_unrouted_program():
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("gantry")
    panel = page._panels["gantry"]
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "box.stl"), 20.0, 20.0, 1.0))
        panel._form.apply({"layer_height": 0.2, "layer_speed": 1000})
        panel._start_slice()
        _run_slice(panel)
        text = open(panel._out_path).read()
        assert "M611" not in text and "M610" not in text, \
            "the gantry route added block markers"
        assert any("will not fire" in n.text for n in panel._result.notes)
    page.shutdown()


@needs_prusa
def test_a_program_that_will_not_run_is_refused_for_the_machine():
    """Sending is refused; saving is the operator's business and only warns.
    Checked through the predicate, because the report itself is a modal dialog
    and a safety rule that needs a human to click cannot be tested.

    The failure is injected rather than provoked by slicing something out of
    bounds. Nothing refuses a program by default now that CPU-B enforces no
    soft limits, and the rule being tested is "a fail note blocks the send",
    which should hold whichever check raised it."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("galvo")
    panel = page._panels["galvo"]
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "box.stl"), 20.0, 20.0, 1.0))
        panel._form.apply({"layer_height": 0.2, "layer_speed": 1000})
        panel._start_slice()
        _run_slice(panel)
        assert not panel.blocking_failures(), \
            "nothing should refuse this program as things stand"
        panel._result.notes = list(panel._result.notes) + [
            post_mod.Note("fail", "a check that refuses this program")]
        failures = panel.blocking_failures()
        assert failures, "a fail note did not block the send"
        assert any("refuses this program" in n.text for n in failures), failures
    page.shutdown()


@needs_prusa
def test_send_emits_the_signal_main_window_listens_for():
    """Sending must reach main_window's upload queue, which is connected to
    gcode_exported on the page, not on the panel."""
    from ui.pages.cam import CamPage
    page = CamPage()
    seen = []
    page.gcode_exported.connect(lambda paths, dest: seen.append((paths, dest)))
    page.set_mode("galvo")
    panel = page._panels["galvo"]
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "box.stl"), 20.0, 20.0, 1.0))
        panel._form.apply({"layer_height": 0.2, "layer_speed": 1000})
        panel._start_slice()
        _run_slice(panel)
        # Nothing refuses this program, so the gate is already clear and this
        # test is about the wiring behind it, which its own test covers.
        assert not panel.blocking_failures(), panel.blocking_failures()
        panel._send()
    assert seen, "Send emitted nothing"
    paths, dest = seen[0]
    assert dest == "machine" and paths == [panel._out_path], seen
    page.shutdown()


@needs_prusa
def test_the_layer_range_cuts_the_toolpath_without_reslicing():
    """The slider re-cuts the parsed job. Three things have to hold: the range
    starts covering everything (anything less looks like missing geometry), a
    narrowed range draws only those layers, and the camera does not reframe --
    the part must not resize under the hand that is scrubbing."""
    from ui.pages.cam import CamPage
    page = CamPage()
    page.set_mode("galvo")
    panel = page._panels["galvo"]
    with tempfile.TemporaryDirectory() as d:
        panel.load_model(_box_stl(os.path.join(d, "box.stl"), 20.0, 20.0, 1.0))
        panel._form.apply({"layer_height": 0.2, "layer_speed": 1000})
        panel._start_slice()
        _run_slice(panel)

        total = panel._all_stats.get("layers", 0)
        assert total > 2, f"need a few layers to test a range, got {total}"
        assert panel._layers.values() == (1, total), panel._layers.values()
        assert len(panel._paths._segs) == len(panel._all_segs)

        before = (panel._paths._center, panel._paths._diag)

        lo, hi = 2, max(2, total - 1)
        panel._layers.set_values(lo, hi)
        panel._redraw_layers()

        shown = panel._paths._segs
        assert shown, "a valid range drew nothing"
        assert len(shown) < len(panel._all_segs), "the range cut nothing"
        got = {panel._layer_of(s) for s in shown}
        assert min(got) >= lo and max(got) <= hi, sorted(got)[:5]

        assert (panel._paths._center, panel._paths._diag) == before, \
            "scrubbing reframed the camera"

        # And back to everything, which must restore the original set exactly.
        panel._layers.set_values(1, total)
        panel._redraw_layers()
        assert len(panel._paths._segs) == len(panel._all_segs)
    page.shutdown()


# ── cursor shapes ────────────────────────────────────────────────────────────
#
# Qt cursor shapes that macOS provides as a real NSCursor. libqcocoa calls an
# NSCursor class method for each of these; for anything else it synthesises a
# bitmap and registers the image with the window server, and that registration
# segfaults inside CoreGraphics here -- right-dragging a 3-D view used to take
# the whole app down. The shape names below are exactly the NSCursor selectors
# compiled into libqcocoa.dylib, so this list is checkable, not folklore:
#
#   strings -a .../plugins/platforms/libqcocoa.dylib | grep -i cursor
#
_NATIVE_CURSOR_SHAPES = {
    "ArrowCursor",          # arrowCursor
    "IBeamCursor",          # IBeamCursor
    "CrossCursor",          # crosshairCursor
    "PointingHandCursor",   # pointingHandCursor
    "OpenHandCursor",       # openHandCursor
    "ClosedHandCursor",     # closedHandCursor
    "SizeHorCursor",        # resizeLeftRightCursor
    "SizeVerCursor",        # resizeUpDownCursor
    "SplitHCursor",         # resizeLeftRightCursor
    "SplitVCursor",         # resizeUpDownCursor
    "DragCopyCursor",       # dragCopyCursor
    "DragLinkCursor",       # dragLinkCursor
    "ForbiddenCursor",      # operationNotAllowedCursor
    "BusyCursor",           # busyButClickableCursor
}

_CANVAS_MODULES = ("mesh_canvas", "live_preview", "ply_viewer", "orbit_camera")


def _controls_page_and_conn():
    """A wired ControlsPage and the stub Connection behind it.

    Shared by the laser checks below because the stub is the awkward part: it has
    to declare every signal ControlsPage.wire connects to. __getattr__ hands back
    a plain function for anything missing, and .connect on a function raises an
    AttributeError that reads like a failure of the thing under test rather than
    a gap in the stub. The red guide beam was the first to catch that out; the
    arm was the second, which is why this is a helper now and not a third copy.
    """
    from PySide6.QtCore import QObject, Signal
    from ui.pages.controls import ControlsPage

    class _Conn(QObject):
        machine_status_changed = Signal(object); position_changed = Signal(object)
        serial_state_changed = Signal(object); link_changed = Signal(object)
        opened_file_changed = Signal(object); galvo_power_changed = Signal(object)
        galvo_position_changed = Signal(float, float)
        laser_power_changed = Signal(object, int)
        laser_red_light_changed = Signal(bool)
        laser_armed_changed = Signal(bool)
        machine_flags_changed = Signal(dict); feed_rate_changed = Signal(object)
        diode_power_changed = Signal(float); fiber_power_changed = Signal(float, bool)
        oxygen_changed = Signal(object)
        oxygen_percent = None
        galvo_power = None; galvo_position = (0.0, 0.0)
        laser_power = False; laser_sequence = 0
        laser_red_light = False
        laser_armed = False
        diode_power = 0.0; fiber_power = (0.0, False)
        is_serial_connected = True; is_offline_link = False
        def __init__(self):
            super().__init__(); self.sent = []; self.armed_sent = []
        def flags(self): return {}
        def set_laser_power(self, on): self.sent.append(on)
        def set_laser_armed(self, on): self.armed_sent.append(bool(on))
        def __getattr__(self, _n): return lambda *a, **k: None

    page, conn = ControlsPage(), _Conn()
    page.wire(conn)
    return page, conn


@check
def the_arm_button_can_always_be_turned_back_off():
    """Arming is gated; disarming is not, and must never become so.

    Every condition that allows an arm -- supply up, sequencer idle, nothing
    scanning -- is false the moment a job starts, and that is precisely when the
    operator is most likely to want the laser off. Gating the button on those
    same conditions would therefore strand it ARMED for the whole build, with the
    one control that withdraws Laser_EN greyed out. So: live whenever the machine
    reports it armed, whatever else is true.
    """
    page, conn = _controls_page_and_conn()
    b = page._btn_arm

    assert not b.isEnabled(), "no supply yet, so there is nothing to arm"

    conn.laser_power, conn.laser_sequence = True, 0
    conn.laser_power_changed.emit(True, 0)
    assert b.isEnabled(), "supply up and idle: arming should be offered"

    b.setChecked(True)
    assert conn.armed_sent == [True], conn.armed_sent

    # The machine confirms, then the job starts. Arming is now refused by CPU-C
    # and correctly not offered -- but the button is the way out, so it stays live.
    conn.laser_armed = True
    conn.laser_armed_changed.emit(True)
    assert b.text() == "ARMED", b.text()

    conn.machine_status_changed.emit("Run")
    assert not page._laser_arm_allowed(), "a running scan must not accept a new arm"
    assert b.isEnabled(), "armed and running: the disarm must still be reachable"

    b.setChecked(False)
    assert conn.armed_sent == [True, False], conn.armed_sent

    # CPU-C drops the arm by itself on more paths than the button knows about.
    # The machine wins, and saying so must not send a command back.
    conn.laser_armed = False
    conn.laser_armed_changed.emit(False)
    assert b.text() == "Arm laser", b.text()
    assert conn.armed_sent == [True, False], \
        f"reflecting the machine re-commanded it: {conn.armed_sent}"


@check
def the_fiber_button_is_dead_for_the_whole_power_sequence():
    """Not a slicer check, but it belongs with the other wiring checks here:
    the gate existed and nothing triggered it, so the button stayed live
    through a six-second sequence and a second press was refused as "busy".

    Both halves matter. laser_sequence covers the steps CPU-C reports, and the
    optimistic flag covers the gap before it reports anything -- a click sends
    the command and CPU-C has no step to report until its loop picks it up.
    """
    page, conn = _controls_page_and_conn()
    b = page._bottom_btns["fiber"]

    assert b.isEnabled(), "idle and connected, the button should be live"

    page._on_fiber()
    assert conn.sent == [True], conn.sent
    assert not b.isEnabled(), "still live between the click and the first step"

    for step in (1, 2, 3):
        conn.laser_sequence, conn.laser_power = step, None
        conn.laser_power_changed.emit(None, step)
        assert not b.isEnabled(), f"live during step {step}"

    conn.laser_sequence, conn.laser_power = 0, True
    conn.laser_power_changed.emit(True, 0)
    assert b.isEnabled(), "still dead after the sequence finished"
    assert conn.sent == [True], f"one press sent {len(conn.sent)} commands"


@check
def the_three_3d_views_share_one_camera():
    """Orbit, pan and zoom must come from OrbitCamera in every 3-D view.

    They did not, and nothing chose that: the slicer's model view zoomed about
    the widget centre while the preview tab zoomed toward the cursor, orbited a
    quarter faster, and could not pan with the middle button or shift held --
    three copies of forty lines, drifting. Checked by identity rather than by
    behaviour, because a view that redefines a handler is exactly how the drift
    starts again.
    """
    from ui.pages.orbit_camera import OrbitCamera
    from ui.pages.mesh_canvas import MeshCanvas
    from ui.pages.live_preview import Gcode3DCanvas
    from ui.pages.ply_viewer import PlyCanvas

    for cls in (MeshCanvas, Gcode3DCanvas, PlyCanvas):
        assert issubclass(cls, OrbitCamera), f"{cls.__name__} is not an OrbitCamera"
        for name in ("wheelEvent", "mousePressEvent",
                     "mouseMoveEvent", "mouseReleaseEvent"):
            assert getattr(cls, name) is getattr(OrbitCamera, name), (
                f"{cls.__name__} overrides {name}, so its mouse behaviour can "
                f"drift from the other views")
        for tunable in ("ORBIT_RATE", "PITCH_LIMIT", "ZOOM_STEP"):
            assert getattr(cls, tunable) == getattr(OrbitCamera, tunable), (
                f"{cls.__name__} changes {tunable}")


@check
def cursor_shapes_are_native():
    """No canvas may ask for a cursor macOS has to synthesise.

    Checked against the source rather than by driving the widgets, because the
    crash only fires when the real pointer is over the widget -- a synthetic
    QMouseEvent sets the cursor without ever reaching the window server, so a
    test that clicks cannot see this.
    """
    import re
    here = os.path.dirname(os.path.abspath(__file__))
    used = {}
    for name in _CANVAS_MODULES:
        path = os.path.join(here, "pages", f"{name}.py")
        body = "".join(
            ln for ln in open(path).read().splitlines(True)
            if not ln.lstrip().startswith("#")
        )
        for shape in re.findall(r"Qt\.(\w+Cursor)\b", body):
            used.setdefault(shape, []).append(name)
    assert used, f"found no cursor shapes in {_CANVAS_MODULES} -- test is blind"
    bad = {s: m for s, m in used.items() if s not in _NATIVE_CURSOR_SHAPES}
    assert not bad, (
        "these cursor shapes have no native NSCursor, so Qt registers a "
        f"synthesised bitmap and macOS segfaults: {bad}"
    )
    for name in _CANVAS_MODULES:
        mod = __import__(f"ui.pages.{name}", fromlist=[name])
        assert mod.PAN_CURSOR.name in _NATIVE_CURSOR_SHAPES, \
            f"{name}.PAN_CURSOR is {mod.PAN_CURSOR.name}"


# ──────────────────────────────────────────────────────────────────────────────
# The transform bar
# ──────────────────────────────────────────────────────────────────────────────
#
# slicer/test_transform.py covers the geometry. What is tested here is the
# wiring, which is where this feature can go wrong without looking wrong: the
# bar reporting a transform the preview does not show, the bed check measuring
# the file instead of the scaled part, or a scale surviving into the next model.

@check
def test_the_bar_emits_once_for_a_uniform_scale():
    """Three spin boxes move, but the panel must see one transform.

    Each emission re-applies the transform to the mesh and redraws, so three
    would be three redraws of a few hundred thousand triangles for one edit.
    """
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    seen = []
    bar.changed.connect(seen.append)
    bar._scale[0].setValue(250.0)
    assert len(seen) == 1, f"{len(seen)} emissions for one edit"
    assert seen[0].scale == (2.5, 2.5, 2.5), seen[0].scale


@check
def test_unticking_uniform_frees_the_axes():
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    bar._scale[0].setValue(200.0)
    bar._uniform.setChecked(False)
    bar._scale[1].setValue(50.0)
    assert bar.value().scale == (2.0, 0.5, 2.0), bar.value().scale


@check
def test_reticking_uniform_cannot_leave_a_hidden_distortion():
    """With the box ticked, one number is shown for three axes -- so ticking it
    must make that true rather than leaving the other two where they were."""
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    bar._uniform.setChecked(False)
    bar._scale[0].setValue(300.0)
    bar._scale[2].setValue(50.0)
    bar._uniform.setChecked(True)
    assert bar.value().scale == (3.0, 3.0, 3.0), bar.value().scale


@check
def test_reset_returns_to_identity_in_one_emission():
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    bar._scale[0].setValue(400.0)
    bar._mirror[1].setChecked(True)
    bar._rotate[2].setValue(90.0)
    seen = []
    bar.changed.connect(seen.append)
    bar.reset()
    assert len(seen) == 1, f"{len(seen)} emissions for one reset"
    assert seen[0].is_identity, seen[0]


@check
def test_the_preview_follows_the_transform():
    """The size line, the shown model and the 3D view all move together."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        stl = os.path.join(d, "box.stl")
        _box_stl(stl, w=20.0, h=10.0, d=5.0)
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        panel.load_model(stl)
        assert panel._model is not None, "the model was lost during load"
        assert panel._canvas.has_mesh(), "nothing reached the 3D view"

        panel._xform_bar._scale[0].setValue(200.0)
        sz = panel._shown.size
        assert (round(sz.x, 2), round(sz.y, 2), round(sz.z, 2)) == (40, 20, 10), \
            (sz.x, sz.y, sz.z)
        assert "scale 200%" in panel._size_lbl.text(), panel._size_lbl.text()

        panel._xform_bar.reset()
        sz = panel._shown.size
        assert (round(sz.x, 2), round(sz.y, 2)) == (20, 10), (sz.x, sz.y)
        panel.shutdown()


@check
def test_a_transform_does_not_move_the_rest_of_the_interface():
    """The model line must not push the layout around as its text grows.

    It carries the transform summary, so applying one makes it longer. As a
    plain QLabel that longer text became the panel's minimum width, the
    splitter gave the settings column the extra room, and the 3-D view
    narrowed -- the operator saw the whole interface slide sideways when they
    rotated the part. Checks the geometry of every widget, because the label
    was three levels down from the splitter that actually did the moving.
    """
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        stl = os.path.join(d, "box.stl")
        _box_stl(stl, w=20.0, h=10.0, d=5.0)
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        panel.resize(1240, 740)
        panel.show()
        panel.load_model(stl)
        QApplication.processEvents()

        def snap():
            out = {}
            for w in panel.findChildren(QWidget):
                g = w.geometry()
                out[id(w)] = (type(w).__name__,
                              g.x(), g.y(), g.width(), g.height())
            out[id(panel)] = ("panel", panel.minimumSizeHint().width(), 0, 0, 0)
            return out

        before = snap()
        panel._xform_bar._rotate[2].setValue(45.0)
        QApplication.processEvents()
        after = snap()

        moved = [(before[k], after[k]) for k in before
                 if k in after and before[k] != after[k]]
        assert not moved, "a rotation moved %d widgets: %s" % (
            len(moved), moved[:4])

        # And the summary really did get longer -- otherwise the check above
        # passes for the wrong reason.
        assert "rotate" in panel._size_lbl.text(), panel._size_lbl.text()
        panel.shutdown()


@check
def test_the_model_line_elides_rather_than_widening_its_box():
    """Long text must be cut to fit, while ``text()`` still reads in full."""
    from ui.widgets import ElidedLabel
    long = "21.2 x 21.2 x 5.0 mm - 12 triangles - 100 layers - rotate Z45"
    w = ElidedLabel(long)
    w.resize(80, 20)
    w.show()               # Qt holds a hidden widget's resize event until then
    QApplication.processEvents()
    assert w.text() == long, "text() should report what was set"
    shown = QLabel.text(w)
    assert shown != long and len(shown) < len(long), repr(shown)
    assert w.toolTip() == long, "the full line should survive as a tooltip"
    assert w.minimumSizeHint().width() <= 80 or \
        w.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored, \
        "the label must not impose its text width on the layout"
    w.hide()


@check
def test_a_rotation_swaps_the_footprint():
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        stl = os.path.join(d, "box.stl")
        _box_stl(stl, w=20.0, h=10.0, d=5.0)
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        panel.load_model(stl)
        panel._xform_bar._rotate[2].setValue(90.0)
        sz = panel._shown.size
        assert (round(sz.x, 2), round(sz.y, 2)) == (10, 20), (sz.x, sz.y)
        panel.shutdown()


@check
def test_the_bed_check_measures_the_scaled_part():
    """Scaling a part up is the likeliest way to push it off the bed, and being
    told at the slice instead of at the scale wastes the slice."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        stl = os.path.join(d, "box.stl")
        _box_stl(stl, w=20.0, h=10.0, d=5.0)
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        panel.load_model(stl)
        assert not [n for n in panel._notes.notes if n.severity == "fail"], \
            "a 20 mm part did not fit an empty bed"

        panel._xform_bar._scale[0].setValue(2000.0)
        fails = [n for n in panel._notes.notes if n.severity == "fail"]
        assert fails, "scaling to 400 mm raised no failure"
        assert "400" in fails[0].text, fails[0].text

        panel._xform_bar.reset()
        assert not [n for n in panel._notes.notes if n.severity == "fail"], \
            "the failure outlived the scale that caused it"
        panel.shutdown()


@check
def test_a_transform_does_not_survive_into_the_next_model():
    """The number would still be on screen, but chosen for a different part."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        a = os.path.join(d, "a.stl")
        b = os.path.join(d, "b.stl")
        _box_stl(a, w=20.0, h=10.0, d=5.0)
        _box_stl(b, w=8.0, h=8.0, d=8.0)
        panel = SlicerPanel(post_mod.GalvoPost(), os.path.join(d, "out"),
                            profile_root=os.path.join(d, "profiles"))
        panel.load_model(a)
        panel._xform_bar._scale[0].setValue(300.0)
        assert not panel._xform.is_identity

        panel.load_model(b)
        assert panel._xform.is_identity, panel._xform
        assert panel._xform_bar.value().is_identity
        sz = panel._shown.size
        assert (round(sz.x, 2), round(sz.y, 2)) == (8, 8), (sz.x, sz.y)
        panel.shutdown()


def _hold_the_garbage():
    """Turn the cyclic collector off for the run, and say why.

    Every check builds a whole CamPage -- two panels, their GL canvases, their
    forms -- and drops it. Those trees are reference cycles (Qt parent/child
    plus the closures in the styling helpers), so only the cyclic collector can
    free them, and it runs **in whichever thread trips the allocation
    threshold**. These checks leave PrusaSlicer inspection threads running, so
    that thread is often not the main one, and a QObject holding a timer
    destroyed off the main thread corrupts Qt's timer bookkeeping. The symptom
    is not an error: it is a segmentation fault inside a later check's
    ``processEvents()``, with nothing to connect it to.

    This surfaced when the transform bar added six QDoubleSpinBoxes per panel.
    Each carries a cursor-blink timer, which took the suite from no timers at
    all to about forty being freed off-thread, and from passing to crashing in
    ``test_slicing_through_the_panel_produces_a_program_and_notes``. The spin
    boxes only made it visible; anything with a timer would have done, and the
    hazard was always here.

    Collecting on the main thread between checks fixes that and then breaks
    something else: it eagerly destroys the offscreen GL canvases the earlier
    checks leaked, and tearing down a QOpenGL context with none current takes
    out ``the_three_3d_views_share_one_camera`` instead. Not collecting at all
    is what the suite did before the bar existed, and it is the right answer
    for a process that runs forty checks and exits: the pages stay alive to the
    end, nothing is freed on the wrong thread, and nothing is freed at a moment
    Qt is not ready for.
    """
    gc.disable()


# ── the icon strip, the history and the axis gizmo ──────────────────────────

@check
def test_the_strip_chooses_which_row_of_controls_shows():
    """One tool at a time, so the bar stays one line tall."""
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    for tool in ("rotate", "mirror", "scale"):
        bar.set_tool(tool)
        assert bar._stack.currentIndex() == bar._pages[tool], tool
    # An unknown key must not silently blank the bar.
    before = bar._stack.currentIndex()
    bar.set_tool("translate")
    assert bar._stack.currentIndex() == before


@check
def test_undo_steps_back_one_action_not_one_spin_box():
    """A uniform scale writes three boxes; undoing it must take one press."""
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    assert not bar.can_undo()
    bar._scale[0].setValue(250.0)            # uniform on: all three move
    assert bar.value().scale == (2.5, 2.5, 2.5)
    assert bar.can_undo() and not bar.can_redo()
    bar.undo()
    assert bar.value().is_identity, bar.value().summary()
    assert bar.can_redo()
    bar.redo()
    assert bar.value().scale == (2.5, 2.5, 2.5)


@check
def test_a_new_change_drops_the_redos():
    """Branching off an undone state must not leave a stale redo waiting."""
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    bar._scale[0].setValue(200.0)
    bar.undo()
    assert bar.can_redo()
    bar._rotate[2].setValue(90.0)
    assert not bar.can_redo()
    assert bar.value().rotate == (0.0, 0.0, 90.0)


@check
def test_restoring_an_uneven_scale_does_not_retick_uniform():
    """Ticking uniform over an uneven scale would redefine what was restored."""
    from ui.slicer_panel import TransformBar
    bar = TransformBar()
    bar._uniform.setChecked(False)
    bar._scale[0].setValue(300.0)
    uneven = bar.value()
    bar.reset()
    bar.undo()                                # back to the uneven scale
    assert bar.value().scale == uneven.scale, bar.value().summary()
    assert not bar._uniform.isChecked()


@check
def test_the_gizmo_axes_agree_with_the_camera():
    """Z is up in this app, and an axis pointing at the eye collapses."""
    import math
    from ui.pages.axis_gizmo import _basis, _project

    # Looking horizontally: +Z must project straight up the screen (y < 0,
    # because Qt's y grows downward) and must not drift sideways.
    right, up, _f = _basis(math.radians(-90.0), 0.0)
    sx, sy = _project((0.0, 0.0, 1.0), right, up)
    assert abs(sx) < 1e-9 and sy < -0.99, (sx, sy)

    # From straight above, +Z points at the eye, so it has no screen length.
    right, up, _f = _basis(0.0, math.radians(90.0))
    sx, sy = _project((0.0, 0.0, 1.0), right, up)
    assert abs(sx) < 1e-9 and abs(sy) < 1e-9, (sx, sy)

    # The three axes stay mutually perpendicular on screen at any pose: each
    # projected length is at most 1 and they cannot all collapse at once.
    for yaw in (0.0, 1.1, -2.4):
        for pitch in (-1.2, 0.0, 0.7):
            right, up, _f = _basis(yaw, pitch)
            lens = []
            for i in range(3):
                v = [0.0, 0.0, 0.0]
                v[i] = 1.0
                x, y = _project(tuple(v), right, up)
                lens.append(math.hypot(x, y))
                assert lens[-1] <= 1.0 + 1e-9
            assert sum(lens) > 1.0, (yaw, pitch, lens)


@check
def test_a_transform_leaves_the_camera_where_the_operator_put_it():
    """Scaling re-frames the view's bounds; it must not re-aim the camera."""
    from PySide6.QtCore import QPointF
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        stl = _box_stl(os.path.join(d, "box.stl"))
        panel = SlicerPanel(post_mod.GalvoPost(), export_root=d,
                            profile_root=os.path.join(d, "prof"))
        try:
            panel.load_model(stl)
            cam = panel._canvas

            # Stand in for an operator who has orbited, zoomed and panned.
            cam._yaw, cam._pitch = 1.234, 0.456
            cam._dist *= 0.8
            cam._pan = QPointF(12, -7)
            before = (cam._yaw, cam._pitch, cam._dist,
                      cam._pan.x(), cam._pan.y())

            panel._xform_bar._scale[0].setValue(220.0)
            after = (cam._yaw, cam._pitch, cam._dist,
                     cam._pan.x(), cam._pan.y())
            assert before == after, f"{before} -> {after}"

            # Mirror and rotate go through the same redraw.
            panel._xform_bar._rotate[2].setValue(90.0)
            panel._xform_bar._mirror[0].setChecked(True)
            assert (cam._yaw, cam._pitch) == (1.234, 0.456)

            # But a different part must still be reframed: a camera set for
            # the last model says nothing about this one.
            panel.load_model(stl)
            assert cam._yaw == cam._home_yaw
            assert cam._pitch == cam._home_pitch
            assert cam._pan.x() == 0 and cam._pan.y() == 0
        finally:
            panel.shutdown()


@check
def test_the_floating_controls_stay_anchored_as_they_grow():
    """Absolutely-placed overlays must re-fit when their contents change."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        panel = SlicerPanel(post_mod.GalvoPost(), export_root=d,
                            profile_root=os.path.join(d, "prof"))
        try:
            panel.resize(1240, 740)
            panel.show()
            _app.processEvents()
            host = panel._view_host

            idle = host._action.geometry()
            panel._status.setText("Layer 1,234 of 5,678")
            panel._bar.setVisible(True)
            _app.processEvents()
            busy = host._action.geometry()

            # Pinned bottom-LEFT: it grows rightward, it does not drift off
            # the corner it is anchored to.
            assert idle.left() == busy.left(), (idle, busy)
            assert idle.bottom() == busy.bottom(), (idle, busy)
            assert busy.width() > idle.width(), (idle, busy)
            assert busy.right() <= host.width(), (busy, host.width())

            # The strip and the tool row keep the top edge, in that order
            # along it. The strip shares the left edge with Slice but sits at
            # the other end of it, so the two never meet.
            strip, bar = host._strip.geometry(), host._bar.geometry()
            assert strip.top() == bar.top(), (strip, bar)
            assert strip.right() < bar.left(), (strip, bar)
            assert strip.left() > 0 and strip.top() > 0, strip
            assert strip.bottom() < busy.top(), (strip, busy)
        finally:
            panel.shutdown()


@check
def test_the_transform_controls_belong_to_the_model_view():
    """They act on the model, so they go away with it."""
    from ui.slicer_panel import SlicerPanel
    with tempfile.TemporaryDirectory() as d:
        panel = SlicerPanel(post_mod.GalvoPost(), export_root=d,
                            profile_root=os.path.join(d, "prof"))
        try:
            panel.show()
            _app.processEvents()
            # The panel is a popup: shut until a tool asks for it.
            assert not panel._xform_bar.isVisible()
            panel._tools.set_tool("scale")
            assert panel._xform_bar.isVisible()

            panel._show_view(1)                       # toolpath
            assert not panel._tools.isVisible()
            assert not panel._xform_bar.isVisible()
            # Slice stays: re-slicing is done while looking at the paths.
            assert panel._view_host._action.isVisible()

            panel._show_view(0)                       # model
            assert panel._tools.isVisible()
            assert panel._xform_bar.isVisible()

            # Pressing the open tool again shuts it, and leaving and
            # returning must not re-open it.
            panel._tools.set_tool(None)
            assert not panel._xform_bar.isVisible()
            panel._show_view(1)
            panel._show_view(0)
            assert panel._tools.isVisible()
            assert not panel._xform_bar.isVisible()
        finally:
            panel.shutdown()


def main():
    global _app
    _hold_the_garbage()
    _app = QApplication.instance() or QApplication([])
    have = prusa_slicer_available()
    failures = skipped = 0
    for fn in CHECKS:
        if getattr(fn, "needs_prusa", False) and not have:
            print(f"SKIP  {fn.__name__}: PrusaSlicer is not installed")
            skipped += 1
            continue
        try:
            fn()
        except Exception as exc:
            failures += 1
            print(f"FAIL  {fn.__name__}: {type(exc).__name__}: {exc}")
        else:
            print(f"ok    {fn.__name__}")

    ran = len(CHECKS) - skipped
    tail = f", {skipped} skipped (no PrusaSlicer)" if skipped else ""
    print(f"\n{ran - failures}/{ran} passed{tail}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
