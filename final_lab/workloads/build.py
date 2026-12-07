"""Build the published workloads, adapting only the ROI and validation harness."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
GAP_COMMIT = "941462c7c42e786e4e006a9211b0576ef78d23f7"
DIGESTS = {
    "gapbs.tar.gz": "2a5fc6417768ae488b5b0e36ea5bc00b9c6400fcce8349e7e14acfaeb33dc778",
    "zstd-1.5.7.tar.gz": "37d7284556b20954e56e1ca85b80226768902e2edabd3b649e9e72c0c9012ee3",
    "email-Eu-core.txt.gz": "4b47acdb80197b085fe63c819c357ae488131ee904ed93d1b219a68b0f9e245f",
    "p2p-Gnutella08.txt.gz": "cb3019062be21e55b03f19a73e88edf34693bafb68ae581621cc7a037fa604a9",
}
GRAPH_INPUTS = (
    ("email-Eu-core.txt.gz", "email-eu-core.el", 1005, 25571),
    ("p2p-Gnutella08.txt.gz", "gnutella08.el", 6301, 20777),
)


def run(*command, **kwargs):
    subprocess.run(command, check=True, **kwargs)


def make_graph(archive, output, expected_nodes, expected_edges):
    with gzip.open(archive, "rt") as stream, output.open("w") as destination:
        nodes = set()
        edges = 0
        for line in stream:
            if line.startswith("#") or not line.strip():
                continue
            source, target = map(int, line.split())
            nodes.update((source, target))
            edges += 1
            destination.write(f"{source} {target}\n")
    if (len(nodes), edges) != (expected_nodes, expected_edges):
        raise ValueError(f"Unexpected node or edge count in {archive}")


def prepare_source(archives, work, name):
    with tarfile.open(archives / name) as source:
        source.extractall(work, filter="data")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", required=True, type=Path)
    parser.add_argument("--cc", required=True, type=Path)
    parser.add_argument("--cxx", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=HERE / "assets")
    args = parser.parse_args()
    archives, out = args.archives.resolve(), args.out.resolve()
    cc, cxx = args.cc.absolute(), args.cxx.absolute()
    for name, digest in DIGESTS.items():
        if hashlib.sha256((archives / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "licenses").mkdir(exist_ok=True)
    for name, filename, nodes, edges in GRAPH_INPUTS:
        make_graph(archives / name, out / filename, nodes, edges)

    with TemporaryDirectory() as temporary:
        work = Path(temporary)
        prepare_source(archives, work, "gapbs.tar.gz")
        prepare_source(archives, work, "zstd-1.5.7.tar.gz")
        gap = work / f"gapbs-{GAP_COMMIT}"
        zstd = work / "zstd-1.5.7"
        m5ops = work / "m5ops.o"
        run(cc, f"-I{REPO / 'include'}", "-c", REPO / "util/m5/src/abi/riscv/m5op.S",
            "-o", m5ops)

        header = gap / "src/benchmark.h"
        original = header.read_text()
        entry = "    auto result = kernel(g);"
        if original.count(entry) != 1:
            raise ValueError("Could not identify the pinned GAPBS timed kernel")
        header.write_text(
            "#include <gem5/m5ops.h>\n" + original.replace(
                entry, "    m5_work_begin(0, 0);\n" + entry + "\n    m5_work_end(0, 0);"
            )
        )

        def graph_kernel(kernel):
            run(cxx, "-O3", "-std=c++11", "-static", f"-I{REPO / 'include'}",
                gap / f"src/{kernel}.cc", m5ops, "-o", out / f"gapbs-{kernel}")

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(graph_kernel, ("bfs", "cc", "pr")))
        run("make", "-C", zstd / "lib", "-j4", "libzstd.a", f"CC={cc}",
            "ZSTD_LEGACY_SUPPORT=0")
        run(cc, "-O3", "-static", f"-I{REPO / 'include'}", f"-I{zstd / 'lib'}",
            HERE / "zstd_roi.c", m5ops, zstd / "lib/libzstd.a", "-o", out / "zstd-roi")
        shutil.copyfile(gap / "LICENSE", out / "licenses/GAPBS-LICENSE")
        shutil.copyfile(zstd / "LICENSE", out / "licenses/Zstandard-LICENSE")


if __name__ == "__main__":
    main()
