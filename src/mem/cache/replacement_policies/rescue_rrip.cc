#include "mem/cache/replacement_policies/rescue_rrip.hh"

#include <algorithm>

#include "base/logging.hh"
#include "debug/CacheRepl.hh"
#include "mem/cache/cache_blk.hh"
#include "mem/packet.hh"
#include "mem/cache/replacement_policies/reuse_tie_rrip.hh"
#include "params/RescueRRIPRP.hh"

namespace gem5
{
namespace replacement_policy
{

RescueRRIP::RescueRRIP(const RescueRRIPRPParams &p)
    : BRRIP(p), promotionFrom(p.promotion_from),
      pending(promotionFrom == 0 || promotionFrom == 5 ? NumSets / SampleStride : 0),
      rankSets(promotionFrom >= 4 ? NumSets : 0)
{
    fatal_if(p.num_bits != 2 || p.btp != 100 || p.hit_priority ||
             promotionFrom > 6,
             "RescueRRIP requires 2-bit SRRIP-FP and a mode from 0 to 6");
}

bool
RescueRRIP::sampled(unsigned set)
{
    return set % SampleStride == (set / SampleStride) % SampleStride;
}

int
RescueRRIP::keepScore(unsigned first, unsigned second) const
{
    return first < second ? evidence[first][second] : -evidence[second][first];
}

void
RescueRRIP::observeRead(PacketPtr pkt)
{
    if (pending.empty())
        return;
    const Addr block = pkt->getAddr() / 64;
    const unsigned set = block % NumSets;
    if (!sampled(set))
        return;
    const Addr key = (block / NumSets << 1) | pkt->isSecure();
    for (auto &pair : pending[set / SampleStride]) {
        if (!pair.left)
            continue;
        if (key != pair.first && key != pair.second) {
            if (--pair.left == 0)
                DPRINTF(CacheRepl, "FinalLabPairExpire set=%u\n", set);
            continue;
        }
        if (promotionFrom == 5) {
            auto &score = direction[set / RegionSize];
            const int vote = key == pair.first ? 1 : -1;
            score = std::clamp(int(score) + vote, -7, 7);
            pair.left = 0;
            DPRINTF(CacheRepl, "FinalLabRankFeedback set=%u vote=%d score=%d\n",
                    set, vote, int(score));
            continue;
        }
        const unsigned low = std::min(pair.firstHistory, pair.secondHistory);
        const unsigned high = std::max(pair.firstHistory, pair.secondHistory);
        const unsigned sooner = key == pair.first ? pair.firstHistory :
                                                    pair.secondHistory;
        auto &score = evidence[low][high];
        score = std::clamp(int(score) + (sooner == low ? 1 : -1), -7, 7);
        pair.left = 0;
        DPRINTF(CacheRepl, "FinalLabPairLearn set=%u low=%u high=%u "
                "sooner=%u score=%d\n", set, low, high, sooner, int(score));
    }
}

void
RescueRRIP::recordPair(ReplaceableEntry *first, ReplaceableEntry *second) const
{
    const unsigned set = first->getSet();
    const auto *a = static_cast<const CacheBlk *>(first);
    const auto *b = static_cast<const CacheBlk *>(second);
    const Addr a_key = (a->getTag() << 1) | a->isSecure();
    const Addr b_key = (b->getTag() << 1) | b->isSecure();
    auto &slots = pending[set / SampleStride];
    Pair *slot = nullptr;
    for (auto &pair : slots) {
        if (pair.left && ((pair.first == a_key && pair.second == b_key) ||
                          (pair.first == b_key && pair.second == a_key)))
            return;
        if (!pair.left && !slot)
            slot = &pair;
    }
    if (!slot)
        return;
    const auto &left = static_cast<const Line &>(*first->replacementData);
    const auto &right = static_cast<const Line &>(*second->replacementData);
    *slot = {a_key, b_key, left.history, right.history, Window};
    if (promotionFrom == 5) {
        DPRINTF(CacheRepl, "FinalLabRankSample set=%u\n", set);
    } else {
        DPRINTF(CacheRepl, "FinalLabPairSample set=%u first=%u second=%u\n",
                set, unsigned(left.history), unsigned(right.history));
    }
}

ReplaceableEntry *
RescueRRIP::chooseByHistory(const ReplacementCandidates &candidates,
                            ReplaceableEntry *baseline) const
{
    const auto &original = static_cast<const Line &>(*baseline->replacementData);
    auto *victim = baseline;
    ReplaceableEntry *sample = nullptr;
    int chosen_score = 0;
    for (auto *candidate : candidates) {
        const auto &line = static_cast<const Line &>(*candidate->replacementData);
        if (line.rrpv != original.rrpv || line.history == original.history)
            continue;
        if (!sample)
            sample = candidate;
        const int score = promotionFrom == 0 ? keepScore(original.history, line.history) :
                                              int(original.history) - int(line.history);
        const int minimum = promotionFrom == 0 ? 2 : 1;
        if (score >= minimum && score > chosen_score) {
            victim = candidate;
            chosen_score = score;
        }
    }
    if (!pending.empty() && sample && baseline->getSet() < NumSets &&
        sampled(baseline->getSet()))
        recordPair(baseline, sample);
    if (victim != baseline) {
        const auto &other = static_cast<const Line &>(*victim->replacementData);
        DPRINTF(CacheRepl, "FinalLabPairChoice set=%u baseline=%u way=%u "
                "first=%u second=%u score=%d rrpv=%d\n", baseline->getSet(),
                baseline->getWay(), victim->getWay(), unsigned(original.history),
                unsigned(other.history), chosen_score, int(other.rrpv));
    }
    return victim;
}

void
RescueRRIP::makeRecent(Line &line, unsigned prior) const
{
    if (line.set >= NumSets)
        return;
    for (auto *other : rankSets[line.set]) {
        if (other != &line && other->valid && other->rank < prior)
            ++other->rank;
    }
    line.rank = 0;
}

void
RescueRRIP::invalidate(const std::shared_ptr<ReplacementData> &data)
{
    auto &line = static_cast<Line &>(*data);
    if (line.valid && line.set < NumSets) {
        for (auto *other : rankSets[line.set]) {
            if (other->valid && other->rank > line.rank)
                --other->rank;
        }
    }
    BRRIP::invalidate(data);
}

void
RescueRRIP::touch(const std::shared_ptr<ReplacementData> &data) const
{
    BRRIP::touch(data);
    if (promotionFrom == 6) {
        auto &line = static_cast<Line &>(*data);
        makeRecent(line, line.rank);
    }
}

ReplaceableEntry *
RescueRRIP::chooseByRank(const ReplacementCandidates &candidates,
                         ReplaceableEntry *baseline) const
{
    const auto &original = static_cast<const Line &>(*baseline->replacementData);
    const unsigned set = baseline->getSet();
    if (original.set != set || set >= NumSets)
        return baseline;
    auto *recent = baseline;
    unsigned rank = original.rank;
    for (auto *candidate : candidates) {
        const auto &line = static_cast<const Line &>(*candidate->replacementData);
        if (line.rrpv == original.rrpv && line.set == set && line.rank < rank) {
            recent = candidate;
            rank = line.rank;
        }
    }
    if (recent == baseline)
        return baseline;
    const int score = promotionFrom == 5 ? direction[set / RegionSize] : 0;
    if (promotionFrom == 5) {
        if (sampled(set))
            recordPair(baseline, recent);
        if (score < 2)
            return baseline;
    }
    DPRINTF(CacheRepl, "FinalLabRankChoice set=%u baseline=%u way=%u "
            "base_rank=%u rank=%u score=%d\n", set, baseline->getWay(),
            recent->getWay(), unsigned(original.rank), rank, score);
    return recent;
}

void
RescueRRIP::touch(const std::shared_ptr<ReplacementData> &data, PacketPtr pkt)
{
    auto &line = static_cast<Line &>(*data);
    const unsigned before = line.rrpv;
    if (promotionFrom >= 4) {
        if (promotionFrom != 6 && ReuseTieRRIP::isDemandDataRead(pkt))
            makeRecent(line, line.rank);
        touch(data);
        return;
    }
    if (promotionFrom < 2 && before >= 2 && ReuseTieRRIP::isDemandDataRead(pkt)) {
        line.history |= 1 << (before - 2);
    } else if (before == promotionFrom && promotionFrom >= 2 &&
               ReuseTieRRIP::isDemandDataRead(pkt)) {
        DPRINTF(CacheRepl, "FinalLabRescueHit from=%u new=%u\n",
                promotionFrom, static_cast<unsigned>(!line.history));
        line.history = 1;
    }
    BRRIP::touch(data);
}

void
RescueRRIP::reset(const std::shared_ptr<ReplacementData> &data) const
{
    auto &line = static_cast<Line &>(*data);
    const unsigned prior = line.valid ? line.rank : NumSets;
    BRRIP::reset(data);
    line.history = 0;
    makeRecent(line, prior);
}

void
RescueRRIP::reset(const std::shared_ptr<ReplacementData> &data, PacketPtr pkt)
{
    if (promotionFrom >= 4) {
        auto &line = static_cast<Line &>(*data);
        const unsigned set = (pkt->getAddr() / 64) % NumSets;
        if (line.set == NumSets) {
            line.set = set;
            rankSets[set].push_back(&line);
        }
        panic_if(line.set != set, "Rank policy requires conventional 256-set indexing");
    }
    reset(data);
}

ReplaceableEntry *
RescueRRIP::getVictim(const ReplacementCandidates &candidates) const
{
    auto *baseline = BRRIP::getVictim(candidates);
    auto &original = static_cast<Line &>(*baseline->replacementData);
    if (!original.valid)
        return baseline;
    if (promotionFrom >= 4)
        return chooseByRank(candidates, baseline);
    if (promotionFrom < 2)
        return chooseByHistory(candidates, baseline);
    if (!original.history)
        return baseline;

    // Uniform RRIP aging preserves the set tied for maximum RRPV.
    for (auto *candidate : candidates) {
        const auto &line = static_cast<const Line &>(*candidate->replacementData);
        if (line.rrpv == original.rrpv && !line.history) {
            original.history = 0;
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
