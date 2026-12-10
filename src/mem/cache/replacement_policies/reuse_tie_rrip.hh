#ifndef __MEM_CACHE_REPLACEMENT_POLICIES_REUSE_TIE_RRIP_HH__
#define __MEM_CACHE_REPLACEMENT_POLICIES_REUSE_TIE_RRIP_HH__

#include <cstdint>
#include <vector>

#include "mem/cache/replacement_policies/brrip_rp.hh"

namespace gem5
{

struct ReuseTieRRIPRPParams;

namespace replacement_policy
{

/** Share one reuse-time predictor across unrestricted and RRIP selection. */
class ReuseTieRRIP : public BRRIP
{
  private:
    struct Line : BRRIPReplData
    {
        explicit Line(unsigned bits) : BRRIPReplData(bits) {}

        Addr block = 0;
        bool hasAddress = false;
        uint64_t order = 0;
        uint64_t eta = 0;
    };

    struct History
    {
        Addr block = 0;
        Addr pc = 0;
        uint64_t access = 0;
        uint64_t eta = 0;
        bool secure = false;
        bool hasPc = false;
    };

    struct Prediction
    {
        Addr pc = 0;
        uint16_t interval = 0;  // Zero denotes an empty slot.
    };

    const unsigned blockSize;
    const bool useRecency;
    const bool pureEta;
    std::vector<History> history;
    std::vector<Prediction> predictions;
    uint64_t readOrdinal = 0;
    mutable uint64_t replacementOrdinal = 0;

    Addr blockNumber(PacketPtr pkt) const;
    const History *historyFor(PacketPtr pkt) const;
    Prediction &predictionFor(Addr pc);
    ReplaceableEntry *getPureVictim(const ReplacementCandidates &candidates)
        const;

  public:
    explicit ReuseTieRRIP(const ReuseTieRRIPRPParams &p);

    static bool isDemandDataRead(PacketPtr pkt);
    void observeRead(PacketPtr pkt);

    void touch(const std::shared_ptr<ReplacementData> &data) const override;
    void touch(const std::shared_ptr<ReplacementData> &data,
               PacketPtr pkt) override;
    void reset(const std::shared_ptr<ReplacementData> &data) const override;
    void reset(const std::shared_ptr<ReplacementData> &data,
               PacketPtr pkt) override;
    ReplaceableEntry *getVictim(const ReplacementCandidates &candidates)
        const override;
    std::shared_ptr<ReplacementData> instantiateEntry() override;
};

} // namespace replacement_policy
} // namespace gem5

#endif // __MEM_CACHE_REPLACEMENT_POLICIES_REUSE_TIE_RRIP_HH__
