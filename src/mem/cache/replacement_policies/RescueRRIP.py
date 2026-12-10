from m5.objects.ReplacementPolicies import RRIPRP
from m5.params import Param


class RescueRRIPRP(RRIPRP):
    type = "RescueRRIPRP"
    cxx_class = "gem5::replacement_policy::RescueRRIP"
    cxx_header = "mem/cache/replacement_policies/rescue_rrip.hh"

    promotion_from = Param.Unsigned(3, "RRPV before a demand hit that earns protection")
