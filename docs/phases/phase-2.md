# Phase 2: Import and resolver
- Implemented HR sheet import with column mapping and normalization.
- Implemented email validation with MX check (cached).
- Implemented fuzzy company matching.

## Files touched
- `backend/app/services/importer.py`
- `backend/app/services/resolver.py`
- `backend/tests/test_importer.py`
- `backend/tests/test_resolver.py`

## How to verify
`pytest backend/tests/test_importer.py backend/tests/test_resolver.py`

## Known issues
None.
