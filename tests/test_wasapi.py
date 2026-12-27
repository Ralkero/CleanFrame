"""What is handed to Windows' sound output, without one."""

import ctypes
import sys

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_every_sample_arrives_however_the_block_is_stored(monkeypatch):
    """The decoder's blocks are often stored the other way round. A copy that was already given back was once written
    for those, and pieces of the sound were missing."""
    from cleanframe.desk import wasapi

    place = (ctypes.c_float * 9600)()

    def render(words, number, count, more):
        if number == 3:
            ctypes.cast(more, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(place)

    sink = object.__new__(wasapi.Sink)
    sink.render, sink.written, sink.running, sink.parts = render, 0, False, []
    # Whatever is given back too early gets other contents before it can be copied.
    move = ctypes.memmove

    def late(to, start, size):
        junk = [np.full((n, 2), 7, np.float32) for n in (480, 960, 1440) for _ in range(20)]
        move(to, start, size)
        return junk

    monkeypatch.setattr(ctypes, "memmove", late)
    for n in (480, 960, 1440):
        block = np.random.default_rng(n).uniform(0.1, 1, (n, 2)).astype(np.float32)
        for stored in (block, np.asfortranarray(block), np.repeat(block, 2, 0)[::2]):
            sink.write(stored)
            assert np.array_equal(np.frombuffer(place, np.float32)[: n * 2].reshape(n, 2), block)
    assert sink.written == 3 * (480 + 960 + 1440)
