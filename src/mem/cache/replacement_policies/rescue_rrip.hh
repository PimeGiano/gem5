#ifndef __MEM_CACHE_REPLACEMENT_POLICIES_RESCUE_RRIP_HH__
#define __MEM_CACHE_REPLACEMENT_POLICIES_RESCUE_RRIP_HH__

#include <array>
#include <vector>

#include "mem/cache/replacement_policies/brrip_rp.hh"

namespace gem5
{

struct RescueRRIPRPParams;

namespace replacement_policy
{

class RescueRRIP : public BRRIP
{
  private:
    // The course L2 uses 256 conventional sets and 64-byte lines.
    static constexpr unsigned NumSets = 256;

    struct Line : BRRIPReplData
    {
        explicit Line(unsigned bits) : BRRIPReplData(bits) {}
        uint8_t history = 0;
        unsigned set = NumSets;
        uint8_t rank = 0;
    };

    struct Pair
    {
        Addr first = 0;
        Addr second = 0;
        uint8_t firstHistory = 0;
        uint8_t secondHistory = 0;
        uint8_t left = 0;
    };

    static constexpr unsigned SampleStride = 8;
    static constexpr unsigned Window = 64;
    static constexpr unsigned RegionSize = 32;
    using SampleSet = std::array<Pair, 2>;

    const unsigned promotionFrom;
    mutable std::vector<SampleSet> pending;
    std::array<std::array<int8_t, 4>, 4> evidence{};
    std::vector<std::vector<Line *>> rankSets;
    std::array<int8_t, NumSets / RegionSize> direction{};

    static bool sampled(unsigned set);
    int keepScore(unsigned first, unsigned second) const;
    void recordPair(ReplaceableEntry *first, ReplaceableEntry *second) const;
    void makeRecent(Line &line, unsigned prior) const;
    ReplaceableEntry *chooseByRank(const ReplacementCandidates &candidates,
                                   ReplaceableEntry *baseline) const;
    ReplaceableEntry *chooseByHistory(const ReplacementCandidates &candidates,
                                      ReplaceableEntry *baseline) const;

  public:
    explicit RescueRRIP(const RescueRRIPRPParams &p);
    void observeRead(PacketPtr pkt);

    void invalidate(const std::shared_ptr<ReplacementData> &data) override;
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

#endif
