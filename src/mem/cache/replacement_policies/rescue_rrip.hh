#ifndef __MEM_CACHE_REPLACEMENT_POLICIES_RESCUE_RRIP_HH__
#define __MEM_CACHE_REPLACEMENT_POLICIES_RESCUE_RRIP_HH__

#include "mem/cache/replacement_policies/brrip_rp.hh"

namespace gem5
{

struct RescueRRIPRPParams;

namespace replacement_policy
{

class RescueRRIP : public BRRIP
{
  private:
    struct Line : BRRIPReplData
    {
        explicit Line(unsigned bits) : BRRIPReplData(bits) {}
        bool rescued = false;
    };

    const unsigned promotionFrom;

  public:
    explicit RescueRRIP(const RescueRRIPRPParams &p);

    using BRRIP::touch;
    void touch(const std::shared_ptr<ReplacementData> &data,
               PacketPtr pkt) override;
    void reset(const std::shared_ptr<ReplacementData> &data) const override;
    ReplaceableEntry *getVictim(const ReplacementCandidates &candidates)
        const override;
    std::shared_ptr<ReplacementData> instantiateEntry() override;
};

} // namespace replacement_policy
} // namespace gem5

#endif
