# Archived Zoho functions

One-time functions kept for reference. They are **not** listed in `zoho/functions.json`, so the deploy and drift-check workflows ignore them.

## backfill-linked-projects.dg

CRM standalone function `backfill_linked_projects`. On 2026-12-14 it filled in the Linked Projects links for 192 install projects created since Oct 2025: the project's SO Number, the Books SO's `cf_linked_projects` (208 SOs) and the CRM Quote's `Linked_Projects` (93 Quotes).

The list of projects is hard-coded in the `data` string as `KEY:projectId:soNumber:soId:quoteId` entries; rebuild that list before running it on other projects.

Arguments (JSON): `{"mode":"dry"|"apply"|"undo","keys":"CV-1234,CV-5678","from":0,"count":40}`. Default mode is `dry`, which changes nothing. `undo` removes only the lines and SO Numbers the function itself wrote.

To run it again:
1. Create a Standalone Deluge function named `backfill_linked_projects` in CRM.
2. Move the file back to `zoho/deluge/` and add it to `zoho/functions.json`; pushing to main then deploys it. You can also paste the code into the function editor instead.
3. Run it in batches of about 40 projects using `from` and `count`.
