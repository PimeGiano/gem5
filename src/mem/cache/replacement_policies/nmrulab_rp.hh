/**
 * NMRU (Not Most Recently Used) replacement policy — Lab 2 任务 3 半成品框架
 *
 * 保留最近使用（MRU）的行，替换"非最近使用"的行。
 * 接口与 gem5 自带的 MRURP 对应，可对照 mru_rp.hh 阅读。
 */

#ifndef __MEM_CACHE_REPLACEMENT_POLICIES_NMRULAB_RP_HH__
#define __MEM_CACHE_REPLACEMENT_POLICIES_NMRULAB_RP_HH__

#include "base/types.hh"
#include "mem/cache/replacement_policies/base.hh"

namespace gem5
{

struct NMRULABRPParams;

namespace replacement_policy
{

class NMRULAB : public Base
{
  protected:
    struct NMRUReplData : ReplacementData
    {
        /** 该行最近一次被访问的 tick；0 表示无效 */
        Tick lastTouchTick;

        NMRUReplData() : lastTouchTick(0) {}
    };

  public:
    typedef NMRULABRPParams Params;
    NMRULAB(const Params &p);
    ~NMRULAB() = default;

    void invalidate(const std::shared_ptr<ReplacementData>& replacement_data)
                                                                    override;

    void touch(const std::shared_ptr<ReplacementData>& replacement_data) const
                                                                     override;

    void reset(const std::shared_ptr<ReplacementData>& replacement_data) const
                                                                     override;

    ReplaceableEntry* getVictim(const ReplacementCandidates& candidates) const
                                                                     override;

    std::shared_ptr<ReplacementData> instantiateEntry() override;
};

} // namespace replacement_policy
} // namespace gem5

#endif // __MEM_CACHE_REPLACEMENT_POLICIES_NMRULAB_RP_HH__
