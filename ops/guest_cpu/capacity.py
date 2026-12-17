"""Read-only GPU scheduling decision. Never reserves or evicts an instance."""


def recommend(*, free_mib, total_mib, free_ram_mib, temp_c, peak_mib,
              unallocated_mib, lease_held, obs_open, reserve_mib=2048):
    values = (free_mib, total_mib, free_ram_mib, temp_c, peak_mib, unallocated_mib, reserve_mib)
    if (not all(type(x) is int and x >= 0 for x in values) or free_mib > total_mib
            or not total_mib or not peak_mib or reserve_mib < 2048
            or type(lease_held) is not bool or type(obs_open) is not bool):
        return "CPU_ONLY_UNKNOWN"
    if free_ram_mib < 8192:
        return "DEFER_RAM"
    if not lease_held or temp_c >= 80 or obs_open:
        return "CPU_ONLY_BUSY"
    # Live free memory already excludes all resident allocations. Charge only
    # promised-but-unallocated bytes and the observed incremental cold peak.
    if free_mib < reserve_mib + unallocated_mib + peak_mib:
        return "CPU_ONLY_RESERVE"
    return "GPU_PROFILING_ELIGIBLE"
