from __future__ import annotations

class BitWriter:
    def __init__(self) -> None:
        self._buf = bytearray()
        self._cur = 0
        self._nbits = 0

    def write(self, code: int, width: int) -> None:
        for i in range(width):
            self._cur |= ((code >> i) & 1) << self._nbits
            self._nbits += 1
            if self._nbits == 8:
                self._buf.append(self._cur)
                self._cur = 0
                self._nbits = 0

    def finish(self) -> bytes:
        if self._nbits:
            self._buf.append(self._cur)
            self._cur = 0
            self._nbits = 0
        return bytes(self._buf)


class BitReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.bitpos = 0

    def read(self, width: int) -> int | None:
        if self.bitpos + width > len(self.data) * 8:
            return None
        code = 0
        for i in range(width):
            byte_index = self.bitpos // 8
            bit_index = self.bitpos % 8
            bit = (self.data[byte_index] >> bit_index) & 1
            code |= bit << i
            self.bitpos += 1
        return code


MAX_WIDTH = 12
MAX_CODE = (1 << MAX_WIDTH) - 1
FIRST_CODE = 256


def compress(data: bytes) -> bytes:
    """Variable-width byte-oriented LZW.

    The implementation intentionally avoids CLEAR/END codes to reduce overhead
    for short 79-byte FRMPayload packets. The decoder reads until the bitstream
    is exhausted. For a constrained end device, this is still a small dictionary
    algorithm: at most 4096 entries, 9-to-12-bit codes.
    """
    if not data:
        return b""

    dictionary = {bytes([i]): i for i in range(256)}
    next_code = FIRST_CODE
    width = 9
    writer = BitWriter()

    w = bytes([data[0]])
    for b in data[1:]:
        c = bytes([b])
        wc = w + c
        if wc in dictionary:
            w = wc
            continue

        writer.write(dictionary[w], width)
        if next_code <= MAX_CODE:
            dictionary[wc] = next_code
            next_code += 1
            if next_code >= (1 << width) and width < MAX_WIDTH:
                width += 1
        w = c

    writer.write(dictionary[w], width)
    return writer.finish()


def decompress(data: bytes) -> bytes:
    if not data:
        return b""

    dictionary = {i: bytes([i]) for i in range(256)}
    next_code = FIRST_CODE
    width = 9
    reader = BitReader(data)

    first = reader.read(width)
    if first is None:
        return b""
    if first not in dictionary:
        raise ValueError("Invalid first LZW code")

    w = dictionary[first]
    out = bytearray(w)

    while True:
        code = reader.read(width)
        if code is None:
            break

        if code in dictionary:
            entry = dictionary[code]
        elif code == next_code:
            entry = w + w[:1]
        else:
            # Padding bits at the end can form an incomplete invalid code. Stop.
            break

        out.extend(entry)

        if next_code <= MAX_CODE:
            dictionary[next_code] = w + entry[:1]
            next_code += 1
            if next_code >= (1 << width) and width < MAX_WIDTH:
                width += 1

        w = entry

    return bytes(out)
