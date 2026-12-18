"""Layer-1 tests of the `Terminal` port and of its two adapters.

`StandardStreams` is handed two in-memory streams and `FileDescriptors` a recording stand-in for
`os.write`, so nothing here writes to the machine's own streams or descriptors.
"""

from __future__ import annotations

import io

import pytest

from kensai.adapters.terminal import FileDescriptors, StandardStreams
from kensai.ports.terminal import Terminal


class FlushCountingStream(io.StringIO):
    """A text stream that counts the flushes it is asked for."""

    flushes = 0

    def flush(self) -> None:
        self.flushes += 1
        super().flush()


@pytest.mark.parametrize("name", ["out", "err"])
def test_the_terminal_port_methods_raise_not_implemented(name):
    with pytest.raises(NotImplementedError):
        getattr(Terminal(), name)("x")


def test_standard_streams_out_writes_exactly_and_flushes():
    stdout, stderr = FlushCountingStream(), io.StringIO()

    StandardStreams(stdout=stdout, stderr=stderr).out("no newline")

    assert (stdout.getvalue(), stdout.flushes, stderr.getvalue()) == ("no newline", 1, "")


def test_standard_streams_err_writes_exactly():
    stdout, stderr = io.StringIO(), io.StringIO()

    StandardStreams(stdout=stdout, stderr=stderr).err("why\nnot ")

    assert (stdout.getvalue(), stderr.getvalue()) == ("", "why\nnot ")


def test_standard_streams_is_a_terminal_built_by_keyword_only():
    assert issubclass(StandardStreams, Terminal)
    with pytest.raises(TypeError):
        StandardStreams(io.StringIO(), io.StringIO())


class DescriptorWrites:
    """Stands in for `os.write`: records each `(descriptor, bytes)` it is handed and takes at most
    `limit` bytes per call, as a pipe may, returning how many it took."""

    def __init__(self, limit: int | None = None) -> None:
        self.calls: list[tuple[int, bytes]] = []
        self._limit = limit

    def __call__(self, descriptor: int, data: bytes) -> int:
        taken = data if self._limit is None else data[: self._limit]
        self.calls.append((descriptor, bytes(taken)))
        return len(taken)


def test_file_descriptors_out_writes_the_text_to_descriptor_1_as_utf8():
    write = DescriptorWrites()

    FileDescriptors(write=write).out("Merge made by the 'ort' strategy. é\n")

    assert write.calls == [(1, "Merge made by the 'ort' strategy. é\n".encode())]


def test_file_descriptors_err_writes_the_text_to_descriptor_2_as_utf8():
    write = DescriptorWrites()

    FileDescriptors(write=write).err("fatal: x\n")

    assert write.calls == [(2, b"fatal: x\n")]


def test_file_descriptors_continues_a_short_write_until_every_byte_is_written():
    write = DescriptorWrites(limit=3)

    FileDescriptors(write=write).out("abcdefg")

    assert write.calls == [(1, b"abc"), (1, b"def"), (1, b"g")]


def test_file_descriptors_writes_nothing_for_empty_text():
    write = DescriptorWrites()

    FileDescriptors(write=write).err("")

    assert write.calls == []


def test_file_descriptors_is_a_terminal_built_by_keyword_only():
    assert issubclass(FileDescriptors, Terminal)
    with pytest.raises(TypeError):
        FileDescriptors(DescriptorWrites())
