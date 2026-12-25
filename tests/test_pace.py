"""How long the rest takes."""

from cleanframe.desk.queue import Pace


def test_a_slow_start_is_not_taken_for_the_speed():
    pace = Pace()
    pace.add(0, 0.0)
    pace.add(1, 0.004)
    left = None
    for n in range(1, 11):  # A minute until the first piece is there, then 2 % every 4 seconds.
        now = 60 + 4 * n
        pace.add(now, 0.02 * n)
        left = pace.left(now)
    assert left is not None and 150 < left < 175, left  # 80 % to go at half a percent a second.


def test_nothing_is_said_before_there_is_something_to_go_by():
    pace = Pace()
    pace.add(0, 0.0)
    assert pace.left(15) is None
    pace.add(25, 0.3)
    assert pace.left(26) is None  # Two points do not make a speed.


def test_waiting_for_the_model_is_not_taken_for_the_speed():
    """As recorded with ProPainter at 4K: 3 % at once, more than a minute of nothing, then the work."""
    pace, said = Pace(), []
    for n in range(4):
        pace.add(n / 2, 0.01 * n)
    for now in range(3, 78):
        said.append(pace.left(now))
    assert not any(said)
    for n in range(100):
        now = 78 + 2 * n
        pace.add(now, 0.1 + 0.009 * n)
        said.append(left := pace.left(now))
        assert left is None or abs(left - (200 - 2 * n)) < 15, (now, left)
    assert left is not None


def test_a_slow_computer_gets_an_estimate_too():
    pace = Pace()
    for n in range(8):  # Every step takes 40 seconds.
        pace.add(40 * n, 0.05 * n)
        left = pace.left(40 * n)
    assert 480 < left < 560, left


def test_a_pause_in_the_work_does_not_make_the_rest_grow_to_hours():
    pace = Pace()
    for n in range(50):
        pace.add(n, 0.01 * n)
        before = pace.left(n)
    pace.add(110, 0.5)  # The next area needs another model.
    assert before is not None and pace.left(110) <= before
