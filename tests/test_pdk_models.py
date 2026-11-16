"""The reduced model library against the PDK's own library.

The reference values are not typed by hand: they come from running the
same deck on combined/sky130.lib.spice. The reduced file only keeps a
subset of the PDK files, so for the five process corners the currents must
be identical to the printed digits (12 significant digits, I allow 1e-9).

For the statistical sections I cannot compare draw by draw with the full
library (it evaluates many more agauss() calls, so the random sequence is
different). These tests check the behaviour instead: identical devices
differ under mismatch, a seed reproduces a draw, two seeds do not.
"""

import pytest

from opamp_bench import devices, pdk

pytestmark = [pytest.mark.ngspice, pytest.mark.pdk]


@pytest.fixture(scope="module")
def full_lib():
    try:
        return pdk.full_library()
    except pdk.PdkNotFoundError as exc:
        pytest.skip(str(exc))


@pytest.mark.slow
@pytest.mark.parametrize("corner", pdk.CORNERS)
def test_reduced_library_matches_the_pdk(full_lib, corner):
    reference = devices.pair_currents(corner, library=full_lib)
    reduced = devices.pair_currents(corner)
    for device in ("nfet", "pfet"):
        got, expected = reduced[device][0], reference[device][0]
        assert got == pytest.approx(expected, rel=1e-9), (
            f"ECHEC {device} {corner}: obtenu={got!r} A, attendu={expected!r} A"
        )


def test_corners_move_the_currents_the_way_the_pdk_shifts_them(full_lib):
    # ss and ff are slow and fast for both devices.
    # For the skewed corners I first assumed the usual NMOS-first reading
    # ("sf" = slow NMOS, fast PMOS) and this test failed: in this PDK the
    # "sf" files shift the NMOS threshold by -27 mV (faster) and the PMOS
    # one by -37 mV (|Vth| larger, slower), and "fs" the other way round
    # (continuous/parameters_fet_sf.spice and _fs.spice). The test now
    # follows what the parameter files do, not what the name suggests.
    i = {c: devices.pair_currents(c) for c in pdk.CORNERS}
    n = {c: i[c]["nfet"][0] for c in pdk.CORNERS}
    p = {c: i[c]["pfet"][0] for c in pdk.CORNERS}
    assert n["ss"] < n["tt"] < n["ff"], f"ECHEC ordre nfet ss/tt/ff: obtenu={n}"
    assert p["ss"] < p["tt"] < p["ff"], f"ECHEC ordre pfet ss/tt/ff: obtenu={p}"
    assert n["fs"] < n["tt"] < n["sf"], f"ECHEC nfet fs/tt/sf: obtenu={n}"
    assert p["sf"] < p["tt"] < p["fs"], f"ECHEC pfet sf/tt/fs: obtenu={p}"


def test_mismatch_makes_identical_devices_differ(full_lib):
    i = devices.pair_currents("tt_mm", seed=7, copies=2)
    for device in ("nfet", "pfet"):
        a, b = i[device]
        assert a != b, f"ECHEC mismatch {device}: obtenu {a!r} == {b!r}, attendu deux valeurs"


def test_seed_reproduces_and_changes_the_draw(full_lib):
    first = devices.pair_currents("mc_mm", seed=11)
    again = devices.pair_currents("mc_mm", seed=11)
    other = devices.pair_currents("mc_mm", seed=12)
    assert first == again, f"ECHEC meme graine: obtenu={again}, attendu={first}"
    assert first != other, f"ECHEC graines 11 et 12: obtenu deux fois {first}"


def test_no_variation_without_switches(full_lib):
    # tt has both switches at 0: two copies must be bit-identical.
    i = devices.pair_currents("tt", copies=2)
    for device in ("nfet", "pfet"):
        a, b = i[device]
        assert a == b, f"ECHEC tt sans variation {device}: obtenu {a!r} et {b!r}"


def test_unknown_section_is_rejected(tmp_path, full_lib):
    with pytest.raises(ValueError, match="unknown section"):
        pdk.build_model_library(tmp_path / "x.lib", "tt_typo")


@pytest.mark.slow
def test_process_monte_carlo_matches_the_pdk_draw_for_draw(full_lib):
    # The reduced file keeps the parameter files in the PDK's order, so the
    # process draws come out identical for the same seed (80/80 in
    # experiments/j0_device_check.py). One seed here, the full library is slow.
    seed = 123_456_789
    reference = devices.pair_currents("mc", library=full_lib, seed=seed)
    reduced = devices.pair_currents("mc", seed=seed)
    assert reduced == reference, f"ECHEC mc graine {seed}: obtenu={reduced}, attendu={reference}"
