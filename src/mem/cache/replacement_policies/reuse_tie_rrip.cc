#include "mem/cache/replacement_policies/reuse_tie_rrip.hh"

#include <algorithm>
#include <cassert>
#include <limits>

#include "base/logging.hh"
#include "debug/CacheRepl.hh"
#include "mem/packet.hh"
#include "params/ReuseTieRRIPRP.hh"

namespace gem5
{
namespace replacement_policy
{

ReuseTieRRIP::ReuseTieRRIP(const ReuseTieRRIPRPParams &p)
    : BRRIP(p), blockSize(p.block_size), useRecency(p.use_recency),
      pureEta(p.pure_eta),
      history(useRecency ? 0 : p.history_entries),
      predictions(useRecency ? 0 : p.prediction_entries)
{
    fatal_if(blockSize == 0 || (blockSize & (blockSize - 1)) != 0,
             "ReuseTieRRIP requires a power-of-two block size");
    fatal_if(!useRecency && (history.empty() || predictions.empty()),
             "ReuseTieRRIP requires non-empty history and prediction tables");
    fatal_if(p.btp != 100, "ReuseTieRRIP requires static insertion");
    fatal_if(useRecency && pureEta, "Select one replacement mode");
}

bool
ReuseTieRRIP::isDemandDataRead(PacketPtr pkt)
{
    return pkt->isDemand() && pkt->isRead() && !pkt->isWrite() &&
           !pkt->req->isInstFetch() && !pkt->req->isUncacheable();
}

Addr
ReuseTieRRIP::blockNumber(PacketPtr pkt) const
{
    return pkt->getAddr() / blockSize;
}

const ReuseTieRRIP::History *
ReuseTieRRIP::historyFor(PacketPtr pkt) const
{
    const Addr block = blockNumber(pkt);
    const auto &entry = history[block % history.size()];
    return entry.access && entry.block == block &&
           entry.secure == pkt->isSecure() ? &entry : nullptr;
}

ReuseTieRRIP::Prediction &
ReuseTieRRIP::predictionFor(Addr pc)
{
    // Retain the halfword address for RISC-V compressed instructions.
    return predictions[(pc >> 1) % predictions.size()];
}

void
ReuseTieRRIP::observeRead(PacketPtr pkt)
{
    ++readOrdinal;
    if (useRecency)
        return;

    // A second observation closes the interval for the previous PC.
    if (const auto *previous = historyFor(pkt); previous && previous->hasPc) {
        auto &prediction = predictionFor(previous->pc);
        const auto sample = std::min(
            readOrdinal - previous->access,
            uint64_t{std::numeric_limits<uint16_t>::max()});
        if (prediction.interval && prediction.pc == previous->pc) {
            prediction.interval = (3 * prediction.interval + sample + 2) / 4;
        } else {
            prediction = {previous->pc, static_cast<uint16_t>(sample)};
        }
    }

    const Addr block = blockNumber(pkt);
    const bool has_pc = pkt->req->hasPC();
    const Addr pc = has_pc ? pkt->req->getPC() : 0;
    uint64_t eta = 0;
    if (has_pc) {
        const auto &prediction = predictionFor(pc);
        if (prediction.pc == pc && prediction.interval)
            eta = readOrdinal + prediction.interval;
    }
    history[block % history.size()] =
        {block, pc, readOrdinal, eta, pkt->isSecure(), has_pc};
}

void
ReuseTieRRIP::touch(const std::shared_ptr<ReplacementData> &data) const
{
    if (!pureEta)
        BRRIP::touch(data);
    if (useRecency || pureEta)
        static_cast<Line &>(*data).order = ++replacementOrdinal;
}

void
ReuseTieRRIP::touch(const std::shared_ptr<ReplacementData> &data, PacketPtr pkt)
{
    touch(data);
    if (!useRecency && isDemandDataRead(pkt)) {
        const auto *entry = historyFor(pkt);
        static_cast<Line &>(*data).eta =
            entry && entry->access == readOrdinal ? entry->eta : 0;
    }
}

void
ReuseTieRRIP::reset(const std::shared_ptr<ReplacementData> &data) const
{
    auto &line = static_cast<Line &>(*data);
    if (pureEta)
        line.valid = true;
    else
        BRRIP::reset(data);
    line.hasAddress = false;
    line.eta = 0;
    if (useRecency || pureEta)
        line.order = ++replacementOrdinal;
}

void
ReuseTieRRIP::reset(const std::shared_ptr<ReplacementData> &data, PacketPtr pkt)
{
    reset(data);
    auto &line = static_cast<Line &>(*data);
    line.block = blockNumber(pkt);
    line.hasAddress = true;
    if (!useRecency && pkt->isRead() && !pkt->isWrite() &&
        !pkt->req->isInstFetch() && !pkt->req->isUncacheable()) {
        // The fill can follow other reads (including merges to this block).
        // Reuse the latest available snapshot for this exact block.
        if (const auto *entry = historyFor(pkt))
            line.eta = entry->eta;
    }
}

ReplaceableEntry *
ReuseTieRRIP::getPureVictim(const ReplacementCandidates &candidates) const
{
    assert(!candidates.empty());
    auto *oldest = candidates.front();
    auto *latest = oldest;
    uint64_t latest_eta = 0;
    unsigned usable = 0;
    for (auto *candidate : candidates) {
        const auto &line = static_cast<const Line &>(*candidate->replacementData);
        if (!line.valid)
            return candidate;
        if (line.order < static_cast<const Line &>(*oldest->replacementData).order)
            oldest = candidate;
        if (line.eta > readOrdinal) {
            ++usable;
            if (line.eta > latest_eta) {
                latest = candidate;
                latest_eta = line.eta;
            }
        }
    }
    auto *victim = usable >= 2 ? latest : oldest;
    DPRINTF(CacheRepl, "FinalLabPure set=%u ways=%u usable=%u lru=%u way=%u\n",
            victim->getSet(), static_cast<unsigned>(candidates.size()), usable,
            oldest->getWay(),
            victim->getWay());
    return victim;
}

ReplaceableEntry *
ReuseTieRRIP::getVictim(const ReplacementCandidates &candidates) const
{
    if (pureEta)
        return getPureVictim(candidates);
    auto *baseline = BRRIP::getVictim(candidates);
    const auto &original = static_cast<const Line &>(*baseline->replacementData);
    if (!original.valid)
        return baseline;

    auto *victim = baseline;
    const Line *chosen = &original;
    unsigned tied = 0;
    unsigned eligible = 0;
    const bool original_ready = original.eta > readOrdinal;

    // Uniform aging preserves the set of highest-RRPV lines.
    for (auto *candidate : candidates) {
        const auto &line = static_cast<const Line &>(*candidate->replacementData);
        if (line.rrpv != original.rrpv)
            continue;
        ++tied;
        const bool ready = line.eta > readOrdinal;
        eligible += ready;
        if ((useRecency && line.order < chosen->order) ||
            (!useRecency && original_ready && ready && line.eta > chosen->eta)) {
            victim = candidate;
            chosen = &line;
        }
    }

    if (tied > 1) {
        DPRINTF(CacheRepl,
                "FinalLabOnline ordinal=%llu set=%u ties=%u usable=%u "
                "baseline_way=%u chosen_way=%u baseline=%#llx chosen=%#llx "
                "baseline_eta=%llu chosen_eta=%llu known=%u\n",
                readOrdinal, baseline->getSet(), tied, eligible,
                baseline->getWay(), victim->getWay(),
                original.block * blockSize, chosen->block * blockSize,
                original.eta, chosen->eta,
                original.hasAddress && chosen->hasAddress);
    }
    return victim;
}

std::shared_ptr<ReplacementData>
ReuseTieRRIP::instantiateEntry()
{
    return std::make_shared<Line>(numRRPVBits);
}

} // namespace replacement_policy
} // namespace gem5
