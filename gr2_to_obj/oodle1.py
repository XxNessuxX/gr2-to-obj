# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Granny Oodle1 section decompressor.

Ported from carbon-gr2/core/oodle1.js (itself ported from nwn2mdk
gr2_decompress.cpp, Boost licence, derived from berenm/xoreos-tools
granny-decoder and cross-checked against opengr2). The codec uses an
adaptive arithmetic coder over a 7-bit-per-byte stream, drives adaptive
frequency windows, and emits an LZ token stream. Sections decode in up
to three consecutive segments with fresh dictionaries sharing one
bitstream.
"""

__all__ = [
    "decompress_oodle1",
    "read_oodle1_parameters",
    "OODLE1_BACKREF_SIZES",
    "OODLE1_PARAMETER_BYTES",
]

#: Large back-reference sizes selected by Oodle1 size codes 61..64.
OODLE1_BACKREF_SIZES = (128, 192, 256, 512)

#: Number of bytes occupied by the three Oodle1 parameter blocks.
OODLE1_PARAMETER_BYTES = 36

#: Extra bytes appended to the arithmetic stream for decoder lookahead safety.
OODLE1_STREAM_PADDING = 8

#: Extra output bytes reserved because final Oodle1 back-references may overshoot.
OODLE1_OUTPUT_SLACK = 512

_MASK32 = 0xFFFFFFFF


class _Decoder:
    """Arithmetic decoder for the Oodle1 7-bit-per-byte bitstream."""

    __slots__ = ("stream", "pos", "numer", "denom", "next_denom")

    def __init__(self, stream):
        self.stream = stream
        self.pos = 0
        self.numer = stream[0] >> 1
        self.denom = 0x80
        self.next_denom = 0

    def decode(self, max_value):
        while self.denom <= 0x800000:
            self.denom = (self.denom << 8) & _MASK32
            self.numer = (
                (self.numer << 8)
                | ((self.stream[self.pos] << 7) & 0x80)
                | ((self.stream[self.pos + 1] >> 1) & 0x7F)
            ) & _MASK32
            self.pos += 1
        self.next_denom = self.denom // max_value
        return min(self.numer // self.next_denom, max_value - 1)

    def commit(self, max_value, val, err):
        self.numer -= self.next_denom * val
        if val + err < max_value:
            self.denom = self.next_denom * err
        else:
            self.denom -= self.next_denom * val
        return val

    def decode_commit(self, max_value):
        return self.commit(max_value, self.decode(max_value), 1)


class _WeighWindow:
    """Adaptive weighted symbol window used by Oodle1 dictionaries."""

    __slots__ = (
        "weight_total", "count_cap", "ranges", "weights", "values",
        "thresh_increase", "thresh_range_rebuild", "thresh_weight_rebuild",
        "thresh_increase_cap",
    )

    def __init__(self, max_value, count_cap):
        self.weight_total = 4
        self.count_cap = (count_cap + 1) & 0xFFFF
        self.ranges = [0, 0x4000]
        self.weights = [4]
        self.values = [0]
        self.thresh_increase = 4
        self.thresh_range_rebuild = 8
        self.thresh_weight_rebuild = max(256, min(32 * max_value, 15160))
        if max_value > 64:
            self.thresh_increase_cap = min(
                2 * max_value, (self.thresh_weight_rebuild >> 1) - 32
            )
        else:
            self.thresh_increase_cap = 128

    def rebuild_ranges(self):
        w = self.weights
        self.ranges = [0] * (len(w) + 1)
        range_weight = (8 * 0x4000) // self.weight_total
        start = 0
        for i in range(len(w)):
            self.ranges[i] = start
            start += (w[i] * range_weight) // 8
        self.ranges[len(w)] = 0x4000
        if self.thresh_increase > self.thresh_increase_cap >> 1:
            self.thresh_range_rebuild = self.weight_total + self.thresh_increase_cap
        else:
            self.thresh_increase *= 2
            self.thresh_range_rebuild = self.weight_total + self.thresh_increase

    def rebuild_weights(self):
        w = self.weights
        v = self.values
        total = 0
        for i in range(len(w)):
            w[i] >>= 1
            total += w[i]
        self.weight_total = total
        i = 1
        while i < len(w):
            while i < len(w) and w[i] == 0:
                w[i] = w[len(w) - 1]
                w.pop()
                v[i] = v[len(v) - 1]
                v.pop()
            i += 1
        if len(w) > 1:
            mi = 1
            mw = 0
            for i in range(1, len(w)):
                if w[i] > mw:
                    mw = w[i]
                    mi = i
            last = len(w) - 1
            w[mi], w[last] = w[last], w[mi]
            v[mi], v[last] = v[last], v[mi]
        if len(w) < self.count_cap and w[0] == 0:
            w[0] = 1
            self.weight_total += 1

    def try_decode(self, dec):
        """Decode a symbol. Returns (new_index, value).

        When new_index >= 0 the caller must decode and store a fresh
        literal with store_value(); otherwise value is final.
        """
        if self.weight_total >= self.thresh_range_rebuild:
            if self.thresh_range_rebuild >= self.thresh_weight_rebuild:
                self.rebuild_weights()
            self.rebuild_ranges()
        value = dec.decode(0x4000)
        r = self.ranges
        lo = 0
        hi = len(r)
        while lo < hi:
            mid = (lo + hi) >> 1
            if r[mid] <= value:
                lo = mid + 1
            else:
                hi = mid
        index = lo - 1
        dec.commit(0x4000, r[index], r[index + 1] - r[index])
        self.weights[index] += 1
        self.weight_total += 1
        if index > 0:
            return (-1, self.values[index])
        if (
            len(self.weights) >= len(self.ranges)
            and dec.decode_commit(2) == 1
        ):
            i = (
                len(self.ranges)
                + dec.decode_commit(len(self.weights) - len(self.ranges) + 1)
                - 1
            )
            self.weights[i] += 2
            self.weight_total += 2
            return (-1, self.values[i])
        self.values.append(0)
        self.weights.append(2)
        self.weight_total += 2
        if len(self.weights) == self.count_cap:
            self.weight_total -= self.weights[0]
            self.weights[0] = 0
        return (len(self.values) - 1, 0)

    def store_value(self, index, value):
        self.values[index] = value
        return value


class _Dictionary:
    """Per-segment Oodle1 dictionary and adaptive symbol windows."""

    __slots__ = (
        "decoded_size", "backref_size", "decoded_value_max",
        "backref_value_max", "lowbit_value_max", "midbit_value_max",
        "highbit_value_max", "lowbit_window", "highbit_window",
        "midbit_windows", "decoded_windows", "size_windows",
    )

    def __init__(self, p):
        self.decoded_size = 0
        self.backref_size = 0
        self.decoded_value_max = p["decoded_value_max"]
        self.backref_value_max = p["backref_value_max"]
        self.lowbit_value_max = min(p["backref_value_max"] + 1, 4)
        self.midbit_value_max = min(p["backref_value_max"] // 4 + 1, 256)
        self.highbit_value_max = p["backref_value_max"] // 1024 + 1
        self.lowbit_window = _WeighWindow(
            self.lowbit_value_max - 1, self.lowbit_value_max
        )
        self.highbit_window = _WeighWindow(
            self.highbit_value_max - 1, p["highbit_count"] + 1
        )
        self.midbit_windows = [
            _WeighWindow(self.midbit_value_max - 1, self.midbit_value_max)
            for _ in range(self.highbit_value_max)
        ]
        self.decoded_windows = [
            _WeighWindow(self.decoded_value_max - 1, p["decoded_count"])
            for _ in range(4)
        ]
        self.size_windows = []
        for i in range(4):
            for _ in range(16):
                self.size_windows.append(
                    _WeighWindow(64, p["sizes_count"][3 - i])
                )
        self.size_windows.append(_WeighWindow(64, p["sizes_count"][0]))

    def decompress_block(self, dec, out, pos):
        sw = self.size_windows[self.backref_size]
        new_index, value = sw.try_decode(dec)
        if new_index >= 0:
            value = sw.store_value(new_index, dec.decode_commit(65))
        self.backref_size = value
        if self.backref_size > 0:
            if self.backref_size < 61:
                size = self.backref_size + 1
            else:
                size = OODLE1_BACKREF_SIZES[self.backref_size - 61]
            max_range = min(self.backref_value_max, self.decoded_size)
            new_index, d3 = self.lowbit_window.try_decode(dec)
            if new_index >= 0:
                d3 = self.lowbit_window.store_value(
                    new_index, dec.decode_commit(self.lowbit_value_max)
                )
            new_index, d4 = self.highbit_window.try_decode(dec)
            if new_index >= 0:
                d4 = self.highbit_window.store_value(
                    new_index, dec.decode_commit(max_range // 1024 + 1)
                )
            mw = self.midbit_windows[d4]
            new_index, d5 = mw.try_decode(dec)
            if new_index >= 0:
                d5 = mw.store_value(
                    new_index,
                    dec.decode_commit(min(max_range // 4 + 1, 256)),
                )
            offset = (d4 << 10) + (d5 << 2) + d3 + 1
            self.decoded_size += size
            src = pos - offset
            # Byte-by-byte overlapping copy, like the original LZ stream.
            for i in range(size):
                out[pos + i] = out[src + i]
            return size
        dw = self.decoded_windows[pos & 3]
        new_index, value = dw.try_decode(dec)
        if new_index >= 0:
            value = dw.store_value(
                new_index, dec.decode_commit(self.decoded_value_max)
            )
        out[pos] = value & 0xFF
        self.decoded_size += 1
        return 1


def read_oodle1_parameters(data):
    """Read the three Oodle1 parameter blocks from a compressed section.

    Each block is a 12-byte little-endian C bitfield record.
    """
    import struct

    params = []
    for i in range(3):
        b = i * 12
        a, c = struct.unpack_from("<II", data, b)
        params.append(
            {
                "decoded_value_max": a & 0x1FF,
                "backref_value_max": a >> 9,
                "decoded_count": c & 0x1FF,
                "highbit_count": (c >> 19) & 0x1FFF,
                "sizes_count": [data[b + 8], data[b + 9], data[b + 10], data[b + 11]],
            }
        )
    return params


def decompress_oodle1(data, expanded_size, first16, first8):
    """Decompress a Granny Oodle1 (section format 2) block.

    Returns exactly ``expanded_size`` bytes.
    """
    out = bytearray(expanded_size + OODLE1_OUTPUT_SLACK)
    if len(data) == 0 or expanded_size == 0:
        return bytes(out[:expanded_size])
    if len(data) < OODLE1_PARAMETER_BYTES:
        raise ValueError("Oodle1 block too small for parameter header")
    params = read_oodle1_parameters(data)
    stream = bytes(data[OODLE1_PARAMETER_BYTES:]) + bytes(OODLE1_STREAM_PADDING)
    dec = _Decoder(stream)
    steps = [first16, first8, expanded_size]
    pos = 0
    for s in range(3):
        dictionary = _Dictionary(params[s])
        while pos < steps[s]:
            pos += dictionary.decompress_block(dec, out, pos)
    return bytes(out[:expanded_size])
