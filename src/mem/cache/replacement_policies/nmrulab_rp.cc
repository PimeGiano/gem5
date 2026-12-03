#include "mem/cache/replacement_policies/nmrulab_rp.hh"

#include <cassert>
#include <memory>

#include "params/NMRULABRP.hh"
#include "sim/cur_tick.hh"

namespace gem5
{

namespace replacement_policy
{

NMRULAB::NMRULAB(const Params &p)
  : Base(p)
{
}

void
NMRULAB::invalidate(const std::shared_ptr<ReplacementData>& replacement_data)
{
    assert(replacement_data);
    std::static_pointer_cast<NMRUReplData>(
        replacement_data)->lastTouchTick = Tick(0);
}

void
NMRULAB::touch(const std::shared_ptr<ReplacementData>& replacement_data) const
{
    assert(replacement_data);
    std::static_pointer_cast<NMRUReplData>(
        replacement_data)->lastTouchTick = curTick();
}

void
NMRULAB::reset(const std::shared_ptr<ReplacementData>& replacement_data) const
{
    assert(replacement_data);
    std::static_pointer_cast<NMRUReplData>(
        replacement_data)->lastTouchTick = curTick();
}

// ReplaceableEntry*
// NMRULAB::getVictim(const ReplacementCandidates& candidates) const
// {
//     assert(candidates.size() > 0);

//     // TODO：实现 NMRU 的替换逻辑。
//     //
//     // 要求：
//     //   1. 若存在无效行（lastTouchTick == 0），优先返回该无效行；
//     //   2. 否则返回"非最近使用"（lastTouchTick 不是最大）的那一行。
//     //
//     // 提示：
//     //   - 先用一次遍历找出最大的 lastTouchTick（即 MRU 行的时间戳）；
//     //   - 再按上面的两条要求选择返回哪一行；
//     //   - 可参考同目录 mru_rp.cc 中 getVictim 的写法
//     //     （它返回的是 lastTouchTick 最大的行，即"最近使用"的行，与本策略相反）。

//     return candidates[0];  // 占位实现：请替换为你的 NMRU 逻辑
// }

ReplaceableEntry*
NMRULAB::getVictim(const ReplacementCandidates& candidates) const
{
    // There must be at least one replacement candidate
    assert(candidates.size() > 0);

    // Visit all candidates to find victim
    ReplaceableEntry* mru = candidates[0];
    for (const auto& candidate : candidates) {
        std::shared_ptr<NMRUReplData> candidate_replacement_data =
            std::static_pointer_cast<NMRUReplData>(candidate->replacementData);

        // Stop searching entry if an invalid entry is found
        if (candidate_replacement_data->lastTouchTick == 0) {
            return candidate;
        } else if (candidate_replacement_data->lastTouchTick >
                std::static_pointer_cast<NMRUReplData>(
                    mru->replacementData)->lastTouchTick) {
            mru = candidate;
        }
    }

    ReplaceableEntry* victim = candidates[0];
    for (const auto& candidate : candidates) {
        if (candidate != mru) {
            victim = candidate;
            break;
        }
    }

    return victim;
}

std::shared_ptr<ReplacementData>
NMRULAB::instantiateEntry()
{
    return std::shared_ptr<ReplacementData>(new NMRUReplData());
}

} // namespace replacement_policy
} // namespace gem5
