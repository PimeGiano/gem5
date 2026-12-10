from m5.objects.ReplacementPolicies import RRIPRP
from m5.params import Param


class ReuseTieRRIPRP(RRIPRP):
    type = "ReuseTieRRIPRP"
    cxx_class = "gem5::replacement_policy::ReuseTieRRIP"
    cxx_header = "mem/cache/replacement_policies/reuse_tie_rrip.hh"

    block_size = Param.Unsigned(64, "Size of a cache line in bytes")
    history_entries = Param.Unsigned(4096, "Number of recent block records")
    prediction_entries = Param.Unsigned(1024, "Number of PC predictions")
    use_recency = Param.Bool(False, "Use recency as the tie breaker")
    pure_eta = Param.Bool(False, "Choose by ETA across all ways, with LRU fallback")
