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
