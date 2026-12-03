"""Run the first-report experiments in a classic, single-core RV64 system."""

import argparse
import sys
from pathlib import Path

import m5
from m5.objects import (
    AddrRange,
    DDR3_1600_8x8,
    L2XBar,
    MemCtrl,
    NULL,
    Process,
    RiscvO3CPU,
    Root,
    RRIPRP,
    SEWorkload,
    SrcClockDomain,
    System,
    SystemXBar,
    VoltageDomain,
)

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "configs/learning_gem5/part1"), str(REPO / "configs")]
from caches import L1DCache, L1ICache, L2Cache

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--ways", type=int, choices=(4, 8), default=8)
parser.add_argument("binary", type=Path)
args = parser.parse_args()
binary = str(args.binary.resolve())

system = System(cache_line_size=64, mem_mode="timing")
system.clk_domain = SrcClockDomain(clock="1GHz", voltage_domain=VoltageDomain())
system.mem_ranges = [AddrRange("512MiB")]
system.cpu = RiscvO3CPU()
system.cpu.icache = L1ICache()
system.cpu.dcache = L1DCache()
system.cpu.dcache.size = "16KiB"
system.l2bus = L2XBar()
for cache in (system.cpu.icache, system.cpu.dcache):
    cache.prefetcher = NULL
    cache.connectCPU(system.cpu)
    cache.connectBus(system.l2bus)

system.l2cache = L2Cache()
system.l2cache.assoc = args.ways
# Keep 256 sets and the same address-to-set mapping at both associativities.
system.l2cache.size = f"{16 * args.ways}KiB"
system.l2cache.prefetcher = NULL
system.l2cache.replacement_policy = RRIPRP(num_bits=2, hit_priority=False)
system.l2cache.connectCPUSideBus(system.l2bus)

system.membus = SystemXBar()
system.l2cache.connectMemSideBus(system.membus)
system.mem_ctrl = MemCtrl(dram=DDR3_1600_8x8(range=system.mem_ranges[0]))
system.mem_ctrl.port = system.membus.mem_side_ports
system.system_port = system.membus.cpu_side_ports
system.cpu.createInterruptController()
system.workload = SEWorkload.init_compatible(binary)
system.cpu.workload = Process(cmd=[binary])
system.cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()
event = m5.simulate()
print(f"Exiting @ tick {m5.curTick()} because {event.getCause()}", flush=True)
raise SystemExit(event.getCode())
