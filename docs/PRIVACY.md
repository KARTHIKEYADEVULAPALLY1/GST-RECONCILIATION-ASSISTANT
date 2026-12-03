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
| User accounts | While the person has access, then [N months] | Account security and audit |
| Audit log | [Indefinitely / N years: the software does not delete audit entries, including the record of deleted sessions] | Evidence of who reviewed and signed off |
| Password-reset and email-confirmation links | Single use; expire after 60 minutes (reset) or 48 hours (confirmation). [Old link records are deleted after N days.] | Account security |
| Backups | 14 days on the server (`BACKUP_KEEP_DAYS`), [N days] off-site | Recovery after loss or damage |

**How the software applies retention** (describe what you have configured):

- Each client has a retention period in months (default 72), set by an Administrator on the *Data retention* page. Every change is recorded in the audit log.
- A month's reconciliation is *past retention* when the last day of that tax month plus the client's retention period has passed. The software counts from the **end of the tax period**, not from the annual return's due date.
  > **For your lawyer:** Section 36 counts 72 months from the *due date of the annual return*, which for GSTR-9 is normally 31 December after the financial year, often extended. That is up to about 20 months after the end of a tax month: April 2023 ends on 30 April 2023, but the FY 2023-24 annual return was due on 31 December 2024. A 72-month setting can therefore end up to about 20 months **before** the statutory period. To cover it, set a longer period (e.g. [92] months covers every month of a financial year when the due date is 31 December and not extended), or confirm that the firm's working copies are not subject to Section 36.
- A session can be placed on **legal hold** with a reason (e.g. "assessment pending"). Held sessions are never deleted, by hand or automatically, until an Administrator releases the hold. Placing and releasing holds is audited.
- At the end of the period, an Administrator deletes the data from the *Data retention* page [or: the firm has turned on automatic deletion, and a daily job deletes past-retention sessions that are not on hold]. Deletion removes the session's books rows, GSTR-2B rows, match results and IMS decisions. Uploaded files are never stored.
- The audit log is kept: each deletion adds one entry recording the client, period, row counts, who deleted it (or that the daily job did), when, and why. [Decide how long audit entries are kept and how they are removed; the software keeps them indefinitely.]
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
- Section 36, CGST Act, 2017 (period of retention of accounts): text and commentary at https://taxguru.in/goods-and-service-tax/accounts-records-maintained-gst-sec-35-36-rules-56-58-cgst-act.html; check the official text on the CBIC website.
