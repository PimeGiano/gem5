#include "mem/cache/replacement_policies/rescue_rrip.hh"

#include "base/logging.hh"
#include "debug/CacheRepl.hh"
#include "mem/cache/replacement_policies/reuse_tie_rrip.hh"
#include "params/RescueRRIPRP.hh"

namespace gem5
{
namespace replacement_policy
{

RescueRRIP::RescueRRIP(const RescueRRIPRPParams &p)
    : BRRIP(p), promotionFrom(p.promotion_from)
{
    fatal_if(p.num_bits != 2 || p.btp != 100 || p.hit_priority ||
             (promotionFrom != 2 && promotionFrom != 3),
             "RescueRRIP requires 2-bit SRRIP-FP and a source RRPV of 2 or 3");
}

void
RescueRRIP::touch(const std::shared_ptr<ReplacementData> &data, PacketPtr pkt)
{
    auto &line = static_cast<Line &>(*data);
    if (line.rrpv == promotionFrom && ReuseTieRRIP::isDemandDataRead(pkt)) {
        DPRINTF(CacheRepl, "FinalLabRescueHit from=%u new=%u\n",
                promotionFrom, static_cast<unsigned>(!line.rescued));
        line.rescued = true;
    }
    BRRIP::touch(data);
}

void
RescueRRIP::reset(const std::shared_ptr<ReplacementData> &data) const
{
    BRRIP::reset(data);
    static_cast<Line &>(*data).rescued = false;
}

ReplaceableEntry *
RescueRRIP::getVictim(const ReplacementCandidates &candidates) const
{
    auto *baseline = BRRIP::getVictim(candidates);
    auto &original = static_cast<Line &>(*baseline->replacementData);
    if (!original.valid || !original.rescued)
        return baseline;

    // Uniform RRIP aging preserves the set tied for maximum RRPV.
    for (auto *candidate : candidates) {
        const auto &line = static_cast<const Line &>(*candidate->replacementData);
        if (line.rrpv == original.rrpv && !line.rescued) {
            original.rescued = false;
            DPRINTF(CacheRepl,
                    "FinalLabRescueChoice set=%u baseline=%u way=%u rrpv=%d\n",
                    baseline->getSet(), baseline->getWay(), candidate->getWay(),
                    static_cast<int>(line.rrpv));
            return candidate;
        }
    }
    return baseline;
}

std::shared_ptr<ReplacementData>
RescueRRIP::instantiateEntry()
{
    return std::make_shared<Line>(numRRPVBits);
}

} // namespace replacement_policy
} // namespace gem5
