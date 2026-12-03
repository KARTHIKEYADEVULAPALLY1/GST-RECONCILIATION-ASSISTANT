# Privacy and data-retention note — TEMPLATE

> **Draft for legal review. This is not legal advice.**
> This template was written by the software's developers to describe what the software does with data. It has **not** been reviewed by a lawyer. Before you publish or rely on it, have a qualified lawyer check it against the Digital Personal Data Protection Act, 2023, the Digital Personal Data Protection Rules, 2025 (including which provisions are in force on the date you use it), the CGST Act, 2017, and your engagement terms with clients.
> Replace everything in `[square brackets]` and delete this box when done.

---

**[Firm name]** ("we") uses the GST Reconciliation Assistant to reconcile clients' purchase registers with GSTR-2B. This note explains what personal data the service holds, why, for how long, and how to contact us.

Last updated: [date]

## 1. Who is responsible

- **Data Fiduciary:** [Firm name], [address]. For data in our clients' purchase registers and GSTR-2B, [our client / we] decide why and how it is processed: [confirm with your lawyer, for each kind of data, whether the firm acts as Data Fiduciary or as a Data Processor for its client, and reflect it in your engagement letter].
- **Contact for privacy questions and requests:** [name / role], [email], [phone].
- **Hosting:** the service runs on [our own server at … / cloud provider and region, e.g. "AWS Mumbai (ap-south-1)"].

## 2. What data the service holds

| Data | Whose | Why |
|---|---|---|
| Name, work email, role, hashed password, sign-in and activity records (audit log, including IP address) | Our staff and other users of the service | To give access, keep accounts secure and keep a record of who did what |
| Client name and GSTIN | Our clients | To organise reconciliation work by client |
| Purchase-register and GSTR-2B rows: supplier GSTIN and name, invoice numbers and dates, taxable value and tax amounts | Our clients and their suppliers. A GSTIN or trade name can identify an individual (e.g. a sole proprietor), so treat these rows as potentially containing personal data | To reconcile input tax credit and prepare reports, supplier follow-ups and IMS action lists |
| Reviewer decisions and notes | Our staff | To document the reconciliation |

The service does not use cookies for tracking or advertising, and does not sell or share data for marketing.

Uploaded files are read in memory and are not kept as files; the extracted rows are stored in the database.

## 3. Who else processes the data

[Delete those you don't use and add any others.]

- **Hosting provider:** [name, location].
- **Email provider** (password-reset and confirmation emails, which contain the recipient's name, email and firm name): [name, location].
- **Error monitoring (Sentry), if enabled:** receives technical error reports. The software is set not to send request contents, uploaded data, local variables or user details. [Location of the Sentry project.]
- **Backups:** stored [on the same server / at …] and copied to [location].

We have written contracts with these providers that require them to protect the data. [Confirm with your lawyer.]

## 4. How long we keep data

| Data | Kept for | Reason |
|---|---|---|
| Reconciliation data and reports for a financial year | [Until 72 months from the due date of the annual return for that year, or longer while an appeal, revision or other proceeding about that period is pending] | Section 36 of the CGST Act, 2017 requires registered persons to keep books and records for 72 months from the due date of the annual return for the year, and longer while proceedings are pending. [Confirm with your lawyer whether, and for how long, this applies to the firm's working copies or only to the client's own records, and align it with your engagement letter and professional record-keeping obligations.] |
| User accounts | While the person has access, then [24] months after the account is deactivated. The name and email are then replaced with "Former user" and the account can't be used; the record of what they did stays in the audit log | Account security, and traceability of reviews and sign-offs |
| Audit log | [Indefinitely / N years: the software does not delete audit entries, including the record of deleted sessions] | Evidence of who reviewed and signed off |
| Password-reset and email-confirmation links | Single use; expire after 60 minutes (reset) or 48 hours (confirmation). The records (a hash of the link, the time and the requesting IP address) are deleted [30] days after the link was used or expired | Account security |
| Backups | 14 days on the server (`BACKUP_KEEP_DAYS`), [N days] off-site | Recovery after loss or damage |

**How the software applies retention** (describe what you have configured):

- The software follows Section 36 of the CGST Act. Each month's reconciliation belongs to a financial year (April to March). It is kept for the client's retention period (default **72 months**, set by an Administrator on the *Data retention* page; every change is audited) counted from the **due date of the annual return for that financial year**.
- The due date is taken as 31 December after the financial year ends (for example, FY 2024-25 → 31 December 2025, so every month from April 2024 to March 2025 is kept until 31 December 2031). Where the government extended the due date, an Administrator enters the extended date for that year. It can only be moved later, never earlier, and every change is audited. [List the years for which you entered an extended date, and the notification relied on.]
- A session can be placed on **legal hold** with a reason (e.g. "assessment pending" or "appeal filed"). Held sessions are never deleted, by hand or automatically. When the appeal, revision or other proceeding is finally disposed of, the Administrator releases the hold and enters the disposal date. The session is then kept until its normal expiry or **12 months after the disposal date**, whichever is later. Placing and releasing holds is audited.
- The *Data retention* page shows, for each session, how its expiry date was worked out (e.g. "FY 2024-25, annual return due 31 Dec 2025, + 72 months").
  > **For your lawyer:** please confirm (a) whether Section 36 applies to the firm's working copies or only to the client's own books and records; (b) that counting from 31 December, or from the extended date where one was notified, is right for each financial year the firm holds; (c) that "12 months after final disposal" is the right period for proceedings involving the firm's working papers; and (d) any longer period required by the engagement letter or professional record-keeping rules, in which case set a longer retention period for the affected clients.
- At the end of the period, an Administrator deletes the data from the *Data retention* page [or: the firm has turned on automatic deletion, and a daily job deletes past-retention sessions that are not on hold]. Deletion removes the session's books rows, GSTR-2B rows, match results and IMS decisions. Uploaded files are never stored.
- The audit log is kept: each deletion adds one entry recording the client, period, row counts, who deleted it (or that the daily job did), when, and why. [Decide how long audit entries are kept and how they are removed; the software keeps them indefinitely.]
- When a staff member leaves, an Administrator deactivates their account. [24] months later (the firm's setting on the *Data retention* page) the software replaces their name and email with "Former user", makes the password unusable and deletes their email-link records [automatically / when an Administrator does it]. An Administrator can do this earlier, for example when the person asks for erasure. The account record and the audit log are kept, so the firm can still show who reviewed and signed off each reconciliation: the audit log keeps the email address recorded against each past action.
  > **For your lawyer:** please confirm that keeping the former user's email address in the audit log (as evidence of who reviewed and signed off) is acceptable after their account details are removed, and the right period for former users' details.
- Deleted data remains in backups until they age out ([14] days on the server, [N] days off-site).

[Describe your review process, e.g. "An Administrator reviews the Data retention page each April and places holds for any period under assessment, appeal or other proceedings before anything is deleted."]

## 5. How we protect the data

- Access only for named staff with their own accounts, with roles (Administrator, Reviewer, Viewer).
- Passwords stored as bcrypt hashes. Repeated failed sign-ins are blocked for a time. Password resets use single-use, time-limited links, and a reset signs out all other devices.
- Each firm's data kept separate in the database; every request is checked against the user's firm.
- Connections encrypted with HTTPS; [disk / database encryption at rest: describe].
- Daily backups; a record of reviews, sign-offs, downloads and account changes in the audit log.
- [Your internal measures: staff confidentiality, device security, access reviews, etc.]

## 6. Personal data breaches

If a breach of personal data occurs, we will [inform affected people and the Data Protection Board of India as the DPDP Rules require, including a detailed report to the Board within 72 hours of becoming aware of it, and report cyber-security incidents to CERT-In within its timelines]. [Confirm the current obligations and timelines with your lawyer, and who in the firm is responsible.]

## 7. Your rights

Under the DPDP Act you can ask us for a summary of your personal data we process, ask us to correct, complete, update or erase it, and nominate someone to act for you. Where we keep data because the law requires it (see section 4), we may not be able to erase it until that period ends. [Confirm with your lawyer which rights are in force on the date of publication.]

To make a request or a complaint, contact [contact from section 1]. We will reply within [N days]. If you are not satisfied, you can complain to the Data Protection Board of India.

## 8. Changes

We will update this note when the way we handle data changes, and show the date at the top.

---

### Sources used for this template

- Digital Personal Data Protection Act, 2023 and Digital Personal Data Protection Rules, 2025 (notified 14 November 2025, with a phased commencement over about 18 months): Ministry of Electronics and IT, Press Information Bureau release, November 2025 — https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf
- Section 36, CGST Act, 2017 (period of retention of accounts: 72 months from the due date of the annual return for the year; for a person party to an appeal, revision or other proceeding, one year after its final disposal or the 72-month period, whichever is later): text and commentary at https://taxguru.in/goods-and-service-tax/accounts-records-maintained-gst-sec-35-36-rules-56-58-cgst-act.html and the Institute of Cost Accountants of India study material at https://icmai.in/upload/Taxation/Courses/ACCGST_Accounts_Records_GST.pdf; check the official text on the CBIC website.
- Annual return (GSTR-9) due date of 31 December after the financial year (section 44 of the CGST Act and rule 80 of the CGST Rules) and its extensions for early years: see the CBIC notifications listed in `docs/DEPLOYMENT.md`, section 6.
