# External API fixtures (real responses only)

This folder holds **real response snapshots** from external providers so that the
parsers in `backend/app/adapters/` can be checked against actual payloads.

| File | Provider | Captured by |
| --- | --- | --- |
| `tsetmc_market_watch.json` | `cdn.tsetmc.com` GetMarketWatch | `backend/scripts/capture_fixtures.py` |
| `tsetmc_daily_<ins_code>.json` | `cdn.tsetmc.com` GetClosingPriceDailyList | `backend/scripts/capture_fixtures.py` |
| `tsetmc_closing_info_<ins_code>.json` | `cdn.tsetmc.com` GetClosingPriceInfo (for `priceYesterday` adjustment check) | `backend/scripts/capture_fixtures.py` |
| `tsetmc_client_type_<ins_code>.json` | `cdn.tsetmc.com` GetClientType | `backend/scripts/capture_fixtures.py` |
| `codal_search_<ticker>.json` | `search.codal.ir` search API | `backend/scripts/capture_fixtures.py` |
| `brsapi_allsymbols.json` | `BrsApi.ir` AllSymbols (requires `BRSAPI_KEY`) | `backend/scripts/capture_fixtures.py` |
| `tsetmc_adjustment_sample.json` | adjustment comparison for cached symbols | `backend/scripts/check_adjustment.py --save-fixture ...` |

## Current status — NOT CAPTURED YET

The sandbox that wrote the Phase 1 code has **no network route** to `cdn.tsetmc.com`,
`search.codal.ir` or `BrsApi.ir` (every request returns HTTP 000 / connection error).
No fixture was fabricated. Capture them once from a host that can reach these
endpoints (for example your phone with Termux) and commit the files:

```bash
python3 backend/scripts/capture_fixtures.py
```

One-line adjustment check (needs a populated database; prints factor and can save a fixture):

```bash
python3 backend/scripts/check_adjustment.py --db /data/bourse.db --codes 46348559193224090,35425587644337450 --save-fixture backend/tests/fixtures/tsetmc_adjustment_sample.json
```

Each JSON file is wrapped as
`{"captured_at_utc", "request_url", "http_status", "error", "payload"}`.
Never edit a captured payload by hand; re-capture instead.
