from __future__ import annotations

import os

import pyte
import pytest

from pfa.recorder.base import StepError
from pfa.recorder.terminal import READY, TerminalRecorder, key_sequence


@pytest.fixture
def term():
    r = TerminalRecorder()
    r.screen = pyte.Screen(80, 24)
    r.stream = pyte.Stream(r.screen)
    rd, wr = os.pipe()
    r.fd = rd
    yield r, wr
    os.close(rd)
    os.close(wr)


def _feed(term_and_pipe, data: bytes) -> None:
    r, wr = term_and_pipe
    os.write(wr, data)
    r._on_readable()


def test_ready_marker_split_across_reads_is_still_counted(term):
    r, _ = term
    for cut in range(1, len(READY)):
        before = r._ready_count
        _feed(term, b"done" + READY[:cut])
        _feed(term, READY[cut:] + b"$ ")
        assert r._ready_count == before + 1, f"marker cut after {cut} bytes was lost"
    # The marker never reaches the screen, the text around it does.
    assert "]777" not in r._text() and "done" in r._text()


def test_several_markers_in_one_read(term):
    r, _ = term
    _feed(term, READY + b"a" + READY + b"b" + READY)
    assert r._ready_count == 3


def test_persona_swaps_rewrite_output(term):
    r, _ = term
    r.swaps = [("jane@corp.com", "alex@example.com", True), ("janes-mbp", "demo-mac", True)]
    _feed(term, b"user jane@corp.com on janes-mbp\r\n")
    assert "alex@example.com" in r._text() and "demo-mac" in r._text() and "jane" not in r._text()


def test_key_sequences():
    assert key_sequence("Enter") == "\r"
    assert key_sequence("Control+C") == "\x03"
    assert key_sequence("ArrowUp") == "\x1b[A"
    assert key_sequence("q") == "q"
    with pytest.raises(StepError):
        key_sequence("Hyper+Z")
