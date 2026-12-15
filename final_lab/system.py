"""Run the L2 replacement experiments in a classic, single-core RV64 system."""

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
parser.add_argument("--ways", type=int, choices=(2, 4, 8), default=8)
SRRIP_BITS = {"srrip": 2, "srrip-3bit": 3, "srrip-4bit": 4, "srrip-8bit": 8}
RESCUE_MODES = {"pair-rrip": 0, "fixed-history": 1, "rescue-early": 2, "rescue": 3,
                "tie-mru": 4, "adaptive-tie-mru": 5, "tie-tag-mru": 6}
parser.add_argument("--policy", choices=(*SRRIP_BITS, *RESCUE_MODES,
                                        "recency", "prediction", "pure-eta",
                                        "oracle-tie", "oracle-all", "mru", "srrip-rank-budget"),
                    default="srrip")
parser.add_argument("--oracle-input", type=Path)
parser.add_argument("--roi", action="store_true", help="Measure one m5 work item")
parser.add_argument("binary", type=Path)
parser.add_argument("program_args", nargs=argparse.REMAINDER)
args = parser.parse_args()
if (args.policy in ("oracle-tie", "oracle-all")) != bool(args.oracle_input):
    parser.error("Oracle policies require a reference stream")
binary = str(args.binary.resolve())

system = System(cache_line_size=64, mem_mode="timing", exit_on_work_items=args.roi)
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
if args.policy in SRRIP_BITS or args.policy == "srrip-rank-budget":
    system.l2cache.replacement_policy = RRIPRP(
        num_bits=SRRIP_BITS.get(args.policy, 1 + args.ways.bit_length()),
        hit_priority=False,
    )
elif args.policy in RESCUE_MODES:
    from m5.objects import RescueRRIPRP

    system.l2cache.replacement_policy = RescueRRIPRP(
        num_bits=2, hit_priority=False, promotion_from=RESCUE_MODES[args.policy],
    )
elif args.policy == "mru":
    from m5.objects import MRURP

    system.l2cache.replacement_policy = MRURP()
else:
    from m5.objects import ReuseTieRRIPRP

    system.l2cache.replacement_policy = ReuseTieRRIPRP(
        num_bits=2, hit_priority=False, block_size=system.cache_line_size,
        use_recency=args.policy == "recency", pure_eta=args.policy == "pure-eta",
        oracle_input=str(args.oracle_input.resolve()) if args.oracle_input else "",
        oracle_all=args.policy == "oracle-all",
    )
system.l2cache.connectCPUSideBus(system.l2bus)

system.membus = SystemXBar()
system.l2cache.connectMemSideBus(system.membus)
system.mem_ctrl = MemCtrl(dram=DDR3_1600_8x8(range=system.mem_ranges[0]))
system.mem_ctrl.port = system.membus.mem_side_ports
system.system_port = system.membus.cpu_side_ports
system.cpu.createInterruptController()
system.workload = SEWorkload.init_compatible(binary)
system.cpu.workload = Process(cmd=[binary, *args.program_args])
system.cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()
oracle = system.l2cache.replacement_policy if args.oracle_input else None
if args.roi:
    m5.trace.disable()
    begin = m5.simulate()
    if begin.getCause() != "workbegin":
        raise RuntimeError(f"Expected workbegin, got {begin.getCause()}")
    print(f"FinalLab ROI begin @ tick {m5.curTick()}", flush=True)
    m5.stats.reset()
    if oracle is not None:
        oracle.startOracle()
    m5.trace.enable()
    end = m5.simulate()
    m5.trace.disable()
    if oracle is not None:
        oracle.stopOracle()
    if end.getCause() != "workend":
        raise RuntimeError(f"Expected workend, got {end.getCause()}")
    print(f"FinalLab ROI end @ tick {m5.curTick()}", flush=True)
    m5.stats.dump(message="FinalLabROI")
elif oracle is not None:
    oracle.startOracle()
event = m5.simulate()
print(f"Exiting @ tick {m5.curTick()} because {event.getCause()}", flush=True)
raise SystemExit(event.getCode())
