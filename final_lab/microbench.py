"""Generate tiny RV64 ELFs for the two dependent-read microbenchmarks.

Both images execute the same loop. The data section holds a cycle of pointers.
Using different aligned words in one line lets that line recur at several
positions in the cycle while a load still has exactly one successor.
"""

from pathlib import Path
import struct

PATTERNS = {
    # A–D recur every six slots; E–L recur once per period.
    "stable": "A B C D E F A B C D G H A B C D I J A B C D K L",
    # A and B recur at irregular distances, mixed with a longer-period group.
    "mixed": "A B C A D E F G H I J A B C K L B D E F G H B I J K L",
}
GROUPS = 48
ROUNDS = 120
SET_PERIOD_BYTES = 256 * 64
CODE_VADDR = 0x10000
DATA_VADDR = 0x20000
CODE_OFFSET = 0x1000
DATA_OFFSET = 0x2000


def i_type(opcode, function, dest, source, immediate):
    return (immediate & 0xFFF) << 20 | source << 15 | function << 12 | dest << 7 | opcode


def lui(dest, upper):
    return upper << 12 | dest << 7 | 0x37


def bne(source, other, displacement):
    imm = displacement & 0x1FFF
    return (
        (imm >> 12) << 31 | ((imm >> 5) & 0x3F) << 25 | other << 20
        | source << 15 | 1 << 12 | ((imm >> 1) & 0xF) << 8
        | ((imm >> 11) & 1) << 7 | 0x63
    )


def program(read_count):
    a0, a1, a7 = 10, 11, 17
    high = (read_count + 0x800) >> 12
    instructions = [
        lui(a0, DATA_VADDR >> 12),
        lui(a1, high),
        i_type(0x13, 0, a1, a1, read_count - (high << 12)),
        # loop: ld a0, 0(a0); addi a1, a1, -1; bne a1, zero, loop
        i_type(0x03, 3, a0, a0, 0),
        i_type(0x13, 0, a1, a1, -1),
        bne(a1, 0, -8),
        i_type(0x13, 0, a0, 0, 0),   # return code
        i_type(0x13, 0, a7, 0, 93),  # Linux RV64 exit
        0x00000073,  # ecall
    ]
    return struct.pack(f"<{len(instructions)}I", *instructions)


def pointer_cycle(pattern):
    offsets = []
    words_used = {}
    # Visit all groups once per pattern slot. Each group occupies one set
    # in the intended layout. The observed set mapping is checked from traces.
    for symbol in pattern.split():
        line = ord(symbol) - ord("A")
        word = words_used.get(line, 0)
        if word >= 8:
            raise ValueError("The pattern needs more than eight words in one line.")
        words_used[line] = word + 1
        for group in range(GROUPS):
            offsets.append(line * SET_PERIOD_BYTES + group * 64 + word * 8)
    data = bytearray(max(offsets) + 8)
    for offset, successor in zip(offsets, offsets[1:] + offsets[:1]):
        struct.pack_into("<Q", data, offset, DATA_VADDR + successor)
    return data, len(offsets)


def make_benchmarks(directory):
    directory.mkdir(parents=True, exist_ok=True)
    elf_ident = b"\x7fELF\x02\x01\x01" + bytes(9)
    header = struct.pack(
        "<16sHHIQQQIHHHHHH", elf_ident, 2, 243, 1, CODE_VADDR, 64, 0, 0,
        64, 56, 2, 0, 0, 0,
    )
    paths = {}
    for name, pattern in PATTERNS.items():
        data, cycle_length = pointer_cycle(pattern)
        code = program(cycle_length * ROUNDS)
        code_segment = struct.pack(
            "<IIQQQQQQ", 1, 5, CODE_OFFSET, CODE_VADDR, CODE_VADDR,
            len(code), len(code), 0x1000,
        )
        data_segment = struct.pack(
            "<IIQQQQQQ", 1, 4, DATA_OFFSET, DATA_VADDR, DATA_VADDR,
            len(data), len(data), 0x1000,
        )
        image = (header + code_segment + data_segment).ljust(CODE_OFFSET, b"\0")
        image = (image + code).ljust(DATA_OFFSET, b"\0") + data
        path = directory / name
        path.write_bytes(image)
        path.chmod(0o755)
        paths[name] = path
    return paths


if __name__ == "__main__":
    make_benchmarks(Path(__file__).resolve().parent / "inputs")
