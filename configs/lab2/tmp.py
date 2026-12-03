
from m5.objects import *


# 1. 功能单元池
# 保留默认 FU 类别，仅修改实例数量
class MyFUPool(FUPool):
    FUList = [
        IntALU(count=4),
        IntMultDiv(count=1),
        FP_ALU(count=4),
        FP_MultDiv(count=2),
        ReadPort(count=3),
        SIMD_Unit(count=4),
        Matrix_Unit(count=1),
        System_Unit(count=1),
        PredALU(count=1),
        WritePort(count=2),
        RdWrPort(count=1),
    ]


# 2. 分支预测器
class MyBP(BranchPredictor):
    conditionalBranchPred = TAGE_SC_L_64KB()
    btb = SimpleBTB(numEntries=2048)
    ras = ReturnAddrStack(numEntries=48)
    instShiftAmt = 2


# 3. 昆明湖 V2 风格 CPU
class KunminghuV2CPU(RiscvO3CPU):
    fetchWidth = 8
    decodeWidth = 6
    renameWidth = 6
    dispatchWidth = 6
    issueWidth = 8
    wbWidth = 8
    commitWidth = 8

    numROBEntries = 160

    numPhysIntRegs = 224
    numPhysFloatRegs = 192
    numPhysVecRegs = 128

    LQEntries = 72
    SQEntries = 64

    cacheLoadPorts = 3
    cacheStorePorts = 2

    branchPred = MyBP()

    # 统一调度队列
    instQueues = [
        IQUnit(
            numEntries=60,
            fuPool=MyFUPool()
        )
    ]
