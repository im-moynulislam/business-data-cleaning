Draft, not legal advice. Have a qualified person check it before use.

# Data Processing Agreement (Draft)

This draft describes how client data is handled during a RowMend data-cleaning job between:
- **Client (Controller):** ______________________________
- **Service Provider (Processor):** ______________________________
- **Effective Date:** ______________________________

## 1. Purpose and Instructions
The Processor will process the Client's data **only** to perform the cleaning, deduplication, formatting, and export work agreed in writing (intake form and approved quote). The Processor will not use the data for any other purpose.

## 2. Offline Processing — No Online AI
- All cleaning runs **offline** on the Processor's local computer.
- Client data is **never** pasted into or uploaded to online AI tools, language models, or public web services.
- Logs and console messages record counts and row numbers only, never client cell values.

## 3. No Third Parties
- Client data is **never** sold, rented, shared, or handed over to third parties or subcontractors unless the Client explicitly agrees in writing or the law requires it.
- Source files are never committed to Git or uploaded to public code repositories.

## 4. Security and Passwords
- Original input files are never altered.
- Password-protected files are unlocked only using a password supplied separately by the Client through a temporary environment variable; decrypted contents are held in memory only and never written unencrypted to disk.
- Access is limited to the Processor's device used for the job.

## 5. Processor Duties
- Follow the Client's written instructions (including unsubscribe/consent protection rules).
- Tell the Client without undue delay if a data loss, unauthorized access, or security incident affecting the Client's file is discovered.
- Never invent or guess missing personal data.

## 6. Return and Deletion
- After the Client confirms delivery (or after the agreed retention period of ___ days, whichever comes first), the Processor will delete the job's input files, intermediate files, run outputs, and delivery copies from local storage.
- The Client may request deletion earlier at any time in writing.

## 7. Signatures
- **Client:** ______________________________ **Date:** ______________
- **Processor:** ______________________________ **Date:** ______________
