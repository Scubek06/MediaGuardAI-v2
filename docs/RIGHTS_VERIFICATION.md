# Verifying a planned release

1. Process the media and review the detected elements. Enter the release date, territories, channels, commercial use and planned modifications.
2. Review the extracted terms against the original documents. Correct the source span, owner, effective dates, territory and permitted media. Use separate comma-separated territory names or codes. Mark perpetual grants explicitly with a duration of "perpetual" or "in perpetuity".
3. In Rights, choose the asset. Link each detected element to the confirmed or corrected clauses granting its use. Check the actual subject of the grant. This association is a human judgment. An unrelated grant in the same project does not supply evidence.
4. Run verification. Inspect each flagged combination and source. Save the decision and review note. Re-run after changes to the plan, inventory or clauses. Earlier results describe the earlier inputs.

The API accepts an element_clauses object in POST /api/rights/verify. Keys are detected element IDs from the selected media's content profile. Values are arrays of approved clause IDs. Omitting the object leaves every element unlinked and requires review. Clients should refresh IDs after reprocessing media. The release_plan in a new result includes the reviewed terms used for that run. Treat snapshots as confidential whenever a linked contract is confidential.

Each requested territory and channel pair needs a matching grant for the release date and use. For example, an India YouTube grant and a Canada television grant do not cover an India television release. Dates are inclusive. Use the same channel names in the plan and clauses. Matching ignores case. Territory aliases include IN, US, USA, UK and CA. Free-text exceptions, duties and conflicting terms require review. A clear result applies only to recorded elements and terms. It cannot establish ownership or authorize publication.
