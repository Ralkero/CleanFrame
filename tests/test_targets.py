"""Names and places for exports."""

import os

import pytest

from cleanframe.desk import targets
from cleanframe.pipeline.export import _publish


def test_names_from_a_pattern():
    fill = targets.fill
    assert fill(targets.USUAL, name="Trip", range="") == "Trip - cleaned"
    assert fill(targets.USUAL, name="Trip", range=targets.range_name(10, 20.5)) == "Trip - cleaned 00m10s-00m20s500"
    assert targets.range_name(3723, 3725.04) == " 1h02m03s-1h02m05s040"
    assert fill("{name}  {quality} {codec}", name="a:b/c", quality="high") == "a_b_c high"
    assert fill("{nonsense}", name="x") == "x - cleaned"  # Falls back rather than failing.
    for bad, word in (("", "needed"), ("{nam}", "{nam}"), ("{name", "bracket"), ("name}", "bracket")):
        assert word in targets.wrong(bad)
    assert not targets.wrong("{name} {date} {time} {project} {height}")


@pytest.mark.parametrize("name,out", [("CON", "_CON"), ("nul.mp4", "_nul.mp4"), ("a. ", "a"), ("  ", "Video"),
                                      ("a\tb?", "a_b_"), ("ä" * 300, "ä" * 100)])
def test_names_that_no_file_may_have(name, out):
    assert targets.clean(name) == out


def test_the_next_free_name(tmp_path):
    want = tmp_path / "a.mp4"
    assert targets.free(want) == want
    want.touch()
    assert targets.free(want).name == "a (2).mp4"
    assert targets.free(want, [str(tmp_path / "a (2).mp4")]).name == "a (3).mp4"
    if os.name == "nt":
        assert targets.free(want, [str(tmp_path / "A (2).MP4")]).name == "a (3).mp4"
        assert targets.same_file(tmp_path / "A.MP4", want)


def test_what_is_wrong_with_a_place(tmp_path):
    assert targets.place_trouble(tmp_path / "a.mp4") == ""
    assert "does not exist" in targets.place_trouble(tmp_path / "no" / "a.mp4")
    assert "too little space" in targets.place_trouble(tmp_path / "a.mp4", 1 << 60)
    if os.name == "nt":
        gone = next(f"{x}:\\" for x in "ZYXWVQ" if not os.path.exists(f"{x}:\\"))
        assert "is not there" in targets.place_trouble(targets.Path(gone) / "x" / "a.mp4")


def test_a_file_that_appeared_meanwhile_is_kept(tmp_path):
    target, new = tmp_path / "a.mp4", tmp_path / "part"
    target.write_text("mine")
    new.write_text("new")
    assert _publish(new, target, False).name == "a (2).mp4"
    assert target.read_text() == "mine" and (tmp_path / "a (2).mp4").read_text() == "new" and not new.exists()
    new.write_text("newer")
    assert _publish(new, target, True) == target and target.read_text() == "newer"
