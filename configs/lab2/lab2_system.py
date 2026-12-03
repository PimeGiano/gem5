"""Lab 2 系统配置（初版，验证用）

RiscvO3CPU + L1i/L1d + L2 + MemCtrl，SE 模式。
基于 configs/learning_gem5/part1/two_level.py 改写，cache 类直接复用该目录下的 caches.py。
"""

import m5
from m5.objects import *

m5.util.addToPath("../")                      # configs/，供 common 模块
m5.util.addToPath("../learning_gem5/part1/")  # 复用 gem5 自带的 caches.py

from caches import *
from common import SimpleOpts

thispath = os.path.dirname(os.path.realpath(__file__))
default_binary = os.path.join(
    thispath,
    "../../",
    "tests/test-progs/hello/bin/riscv/linux/hello",
)

SimpleOpts.add_option("binary", nargs="?", default=default_binary)
SimpleOpts.add_option("prog_args", nargs="*", default=[])
SimpleOpts.add_option(
    "--prefetch",
    default="none",
    choices=["none", "stride", "bop", "tagged"],
    help="L2 prefetcher type (default: none)",
)
SimpleOpts.add_option(
    "--rp",
    default="lru",
    choices=["lru", "nmru", "random"],
    help="L2 replacement policy (default: lru)",
)
SimpleOpts.add_option(
    "--cpu",
    default="default",
    choices=["default", "kmh"],
    help="CPU model: default RiscvO3CPU or KunminghuV2CPU from my_cpu.py",
)
args = SimpleOpts.parse_args()

system = System()
system.clk_domain = SrcClockDomain()
system.clk_domain.clock = "1GHz"
system.clk_domain.voltage_domain = VoltageDomain()

system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MiB")]

# 乱序核与分支预测器。
# v25.1 的 BranchPredictor 是完整预测单元（BTB + RAS + 间接预测 + 方向预测），
# TAGE 等方向预测器通过 conditionalBranchPred 挂入，不能直接赋给 cpu.branchPred。
class Lab2BP(BranchPredictor):
    # 注意：必须使用 TAGE_SC_L_64KB / TAGE_SC_L_8KB 等完整变体，
    # 裸 TAGE_SC_L 的子参数不完整，实例化时会得到 NULL
    conditionalBranchPred = TAGE_SC_L_64KB()
    btb = SimpleBTB(numEntries=2048)
    ras = ReturnAddrStack(numEntries=48)
    instShiftAmt = 2  # RISC-V 定长指令集，PC 低两位不用于预测


if args.cpu == "kmh":
    # 任务 2：学生提供的昆明湖风格核（与本脚本同目录的 my_cpu.py）
    from my_cpu import KunminghuV2CPU

    system.cpu = KunminghuV2CPU()
else:
    system.cpu = RiscvO3CPU()
system.cpu.branchPred = Lab2BP()

system.cpu.icache = L1ICache(args)
system.cpu.dcache = L1DCache(args)
system.cpu.icache.connectCPU(system.cpu)
system.cpu.dcache.connectCPU(system.cpu)

system.l2bus = L2XBar()
system.cpu.icache.connectBus(system.l2bus)
system.cpu.dcache.connectBus(system.l2bus)

system.l2cache = L2Cache(args)
system.l2cache.connectCPUSideBus(system.l2bus)

# 任务 1：为 L2 挂接预取器（可选类型）
if args.prefetch == "stride":
    system.l2cache.prefetcher = StridePrefetcher()
elif args.prefetch == "bop":
    system.l2cache.prefetcher = BOPPrefetcher()
elif args.prefetch == "tagged":
    system.l2cache.prefetcher = TaggedPrefetcher()

# 任务 3：选择 L2 替换策略（默认 LRU；nmru 为本实验实现的 NMRU）
if args.rp == "nmru":
    system.l2cache.replacement_policy = NMRULABRP()
elif args.rp == "random":
    system.l2cache.replacement_policy = RandomRP()

system.membus = SystemXBar()
system.l2cache.connectMemSideBus(system.membus)

system.cpu.createInterruptController()
system.system_port = system.membus.cpu_side_ports

system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports

system.workload = SEWorkload.init_compatible(args.binary)
process = Process()
process.cmd = [args.binary] + args.prog_args
system.cpu.workload = process
system.cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()

print("Beginning simulation!")
exit_event = m5.simulate()
print(f"Exiting @ tick {m5.curTick()} because {exit_event.getCause()}")
