# hexGenieOS S0-01 storage budget

Measured 2026-12-13T00:05:00.857531+00:00. Decimal GB (1 GB = 1,000,000,000 bytes).

D: model volume free F = **429.762 GB** (429,761,875,968 bytes). The incumbent stays in `D:/LMStudio/models`; its historical five-file cache inventory totals 41.110 GB. No cache is moved or reconfigured.

| D: bucket | Cap |
|---|---:|
| os images and vm disks | 25.786 GB |
| llm cache | 150.417 GB |
| generation models | 64.464 GB |
| tools containers | 34.381 GB |
| store receipts logs | 17.190 GB |
| headroom min | 64.464 GB |
| Unassigned after caps and headroom | 73.060 GB |

These allowances use currently free space, do not enforce quotas and do not reserve capacity. The D: model cache is a SATA HDD; sustained read speed remains unknown because fio was unavailable in the historical baseline. No benchmark or install was run.

D23 selects a new C: small hot set, capped at 20 GB total, keeping at least 50 GB free. The existing D: incumbent is excluded from this cap. Streaming remains HOLD. The C: free-space check must be repeated immediately before downloads.

C: currently has **70.660 GB** free; the maximum permitted new allocation at this capture is **20.000 GB**, subject to the existing hot-set total.

```json
{
  "hotset_root": "C:/hexGenieOS/models",
  "max_total_bytes": 20000000000,
  "min_free_bytes": 50000000000,
  "incumbent_root": "D:/LMStudio/models",
  "incumbent_excluded_from_hotset": true
}
```

Evidence: [supplemental storage capture](../evidence/s0-01-close/storage-budget.json), [historical storage budget](../baselines/S0-01-20261212T232227Z/docs/STORAGE_BUDGET.md).
