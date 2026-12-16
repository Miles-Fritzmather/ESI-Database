# Watersheds Site Reconciliation Report

Cross-references the authoritative site-code columns in the source spreadsheets against the seeded registry, to show why sites are unresolved and the specific fix for each group.

## 1. Current database state

- Total sites: **485**
- With a site_code (resolved): **323**
- Unresolved (no code, auto-created): **162**
- Missing lat/long: **179**
- Missing watershed: **42**

## 2. Unresolved sites by source

| Source | Unresolved | Have coords | Status |
|---|---:|---:|---|
| banner_hs_v1 | 69 | 3 | fix scraper / add codes |
| christian_supp | 67 | 36 | fix scraper / add codes |
| boggy | 16 | 10 | fix scraper / add codes |
| waller | 4 | 4 | fix scraper / add codes |
| libbing | 3 | 0 | fix scraper / add codes |
| master | 3 | 2 | fix scraper / add codes |

## 3. Authoritative code-column reconciliation

For sources whose registry code lives in a known column, how the distinct codes line up with the seeded registry once we resolve on that column:

### Banner (col D map number)  (`Banner_Master_110524HS.xlsx`)

- Rows carrying a code: **506**
- Distinct codes: **94**
- **Resolvable: 94/94**
  - exact match: 60
  - via punctuation fold: 4  ['BUC-1', 'BUC-2', 'BUC-4', 'BUC-8']
  - via trailing-T fold (Bull): 6  ['BUC-3', 'BUC-5', 'BUC-6', 'BUC-7', 'SLC-3', 'WAC-4']
  - via OC->ONC fold (Onion): 23  ['OC-1', 'OC-10', 'OC-11', 'OC-12', 'OC-13', 'OC-14', 'OC-15', 'OC-16', 'OC-17', 'OC-18', 'OC-19', 'OC-2', 'OC-20', 'OC-21', 'OC-22', 'OC-23', 'OC-3', 'OC-4', 'OC-5', 'OC-6', 'OC-7', 'OC-8', 'OC-9']
  - via code-alias: 1  ['WAC-8']
- **Missing from registry: 0**  

### Christian Supp (col CH map number)  (`Christian Supp Data.xlsx`)

- Rows carrying a code: **328**
- Distinct codes: **167**
- **Resolvable: 165/167**
  - exact match: 129
  - via punctuation fold: 4  ['BUC-1', 'BUC-2', 'BUC-4', 'BUC-8']
  - via trailing-T fold (Bull): 6  ['BUC-3', 'BUC-5', 'BUC-6', 'BUC-7', 'SLC-3', 'WAC-4']
  - via OC->ONC fold (Onion): 25  ['OC-1', 'OC-10', 'OC-11', 'OC-12', 'OC-13', 'OC-14', 'OC-15', 'OC-16', 'OC-17', 'OC-18', 'OC-19', 'OC-2', 'OC-20', 'OC-21', 'OC-22', 'OC-23', 'OC-3', 'OC-4', 'OC-5', 'OC-6', 'OC-7', 'OC-8', 'OC-9', 'OC19.1T', 'OC19.2T']
  - via code-alias: 1  ['WAC-8']
- **Missing from registry: 2**  ['BLN-1', 'BLN-2']

## 4. Normalization rules to implement in the resolver

1. **Resolve on the code column, not the description.** Extractors must pass the Map Number (Banner col D / Christian col CH) as the site code.
2. **Punctuation-insensitive code match** (`BUC-1` = `BUC1`).
3. **Trailing-`T` fold** for Bull tributaries (`BUC-7` = `BUC7T`).
4. **`OC` -> `ONC` fold** for Onion Creek (`OC-15` = `ONC-15`).

## 5. Excluded from builds

- **ac** - Austin Community household study (not watershed sites)
- **mirasol** - Mirasol Springs (no site codes yet)
- **joslyn** - REU 2024 summary (sites not yet determined)

## 6. Registry additions needed

Codes used in the data but with no registry entry (need coordinates): **2** - see `registry_codes_to_add.csv`.

`BLN-1, BLN-2`
