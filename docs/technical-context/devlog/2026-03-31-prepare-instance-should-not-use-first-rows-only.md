## Summary

`prepare_instance.py` originally used the dataset server `first-rows` endpoint. That only exposed the first page of the split, so many valid SWE-bench Lite instances could never be prepared.

## Impact

- Strict real-instance runs were artificially limited to the first small batch of records.
- Attempting to choose a smaller repo outside that first page failed even though the instance existed.
- Repeated ad-hoc querying also increased the chance of hitting dataset server rate limits.

## Resolution

- Switched instance lookup to the paginated `rows` endpoint.
- Added minimal retry/backoff for transient `429` and `5xx` responses.
- Added a unit test that verifies multi-page lookup.
