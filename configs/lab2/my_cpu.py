"""Lab 2 任务 2：昆明湖 V2 风格的 RISC-V 乱序核（学生模板）

请按讲义中的昆明湖 V2 公开规格，把标记为 ... 的参数填写完整。
文件结构已给出：MyFUPool 定义功能单元池，KunminghuV2CPU 定义核。

注意：
- FUPool 必须保留全部默认 FU 类别（缺一不可，否则对应指令无法调度、模拟死锁）；
- 填好后，用 --cpu=kmh 运行，并先在 config.ini 中确认参数已生效（见讲义 2.4）。
"""

from m5.objects import *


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

class KunminghuV2CPU(RiscvO3CPU):
    # 取指宽度（gem5 以指令条数计）
    fetchWidth = 8

    # 译码 / 重命名 / 分派宽度
    decodeWidth = 6
    renameWidth = 6
    dispatchWidth = 6

    # 退休宽度
    commitWidth = 8

    issueWidth = 8
    wbWidth = 8

    # ROB 容量（注意：昆明湖的 ROB 压缩机制 gem5 无法建模）
    numROBEntries = 160

    # 物理寄存器数（整数 / 浮点 / 向量）
    numPhysIntRegs = 224
    numPhysFloatRegs = 192
    numPhysVecRegs = 128

    # 在飞 load / store 数
    LQEntries = 72
    SQEntries = 64

    # 访存端口数（load / store）
    cacheLoadPorts = 3
    cacheStorePorts = 2

    # 调度器与功能单元池。numEntries 为发射队列深度，可在分析时自行调整
    instQueues = [IQUnit(numEntries=60, fuPool=MyFUPool())]
