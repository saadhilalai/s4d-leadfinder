# Fields you can put in the results CSV

Each line of the `[columns]` part (your tracker CSV) or the `[details_columns]`
part (the full details CSV) of `leadfinder.toml` puts one of these fields in a
column: `"Column title" = "field"`. You can also copy a
column of your input CSV as it is with `"Status" = "input: Status"`, write the
same text in every row with `"Status" = "text: New"`, or leave a column
blank with `"Lead ID" = ""`.

This list is made from the code (`./leadfinder.sh --list-fields` shows it too).

## From your CSV

| Field | What it holds |
| --- | --- |
| `row` | Row number in your CSV (the header is row 1). |
| `name` | Business name, as in your CSV. |
| `website` | Website, as in your CSV. |
| `niche` | Niche, as in your CSV. |
| `city` | City, as in your CSV. |

## Fit and opening lines

| Field | What it holds |
| --- | --- |
| `email_fix_fit` | Email Fix fit: High, Medium, Low, Not a fit or Unknown. |
| `email_fix_score` | Email Fix score from 0 to 100 (blank when Unknown). |
| `email_fix_reason` | Why, in plain words. |
| `never_miss_fit` | Never Miss a Job fit: High, Medium, Low, Not a fit or Unknown. |
| `never_miss_score` | Never Miss a Job score from 0 to 100 (blank when Unknown). |
| `never_miss_reason` | Why, in plain words. |
| `lead_with` | The offer the first line is about: Email Fix, Never Miss a Job, or blank for a general line. |
| `greeting` | "Hi Mike," when their own website names the owner, otherwise "Hi there,". |
| `first_line` | The personal first line, for the offer in lead_with. |
| `subject_line` | A subject line (it never says "spam"). |
| `email_fix_line` | A first line about the Email Fix (blank when there is nothing to fix). |
| `never_miss_line` | A first line about Never Miss a Job (blank when it isn't a fit). |

## Contact details from their own website

| Field | What it holds |
| --- | --- |
| `owner_first_name` | The owner's first name, only when their own website clearly says it. |
| `owner_source` | Where their website names the owner, in its own words. |
| `public_email` | An email address published on their website (never guessed or made up). |
| `other_emails` | Other addresses published on their website. |
| `phone` | The phone number shown on their website. |

## Website (homepage, contact page and, when needed, about page)

| Field | What it holds |
| --- | --- |
| `website_status` | Whether the website was read, in plain words. |
| `website_read` | The web address the tool read (after any forwarding). |
| `website_builder` | Website builder (Wix, Squarespace...) when the site is on a shared address. |
| `phone_shown` | Is a phone number shown? Yes / No / Unknown. |
| `contact_form` | Is there a contact form? Yes / No / Unknown. |
| `online_booking` | Can customers book online? Yes / No / Unknown. |
| `online_booking_detail` | The booking system or button that was found. |
| `chat_widget` | Is there a chat box on the website? Yes / No / Unknown. |
| `chat_widget_detail` | The chat service that was found. |
| `after_hours` | Does the site claim "24/7" or after-hours service? Yes / No / Unknown. |
| `after_hours_quote` | Their own words, e.g. "24/7 Emergency Plumbing". |
| `emergency_service` | Does the site mention emergency service? Yes / No / Unknown. |
| `emergency_quote` | Their own words about emergencies. |
| `answering_service` | Does the site mention an answering service or live receptionist? Yes / No / Unknown. |
| `answering_quote` | Their own words about answering calls. |
| `reviews_link` | Does the site link to its reviews? Yes / No / Unknown. |
| `reviews_link_detail` | Where the reviews link goes (Google, Yelp, their own page...). |

## Email settings (public DNS records only)

| Field | What it holds |
| --- | --- |
| `email_domain` | The domain whose email settings were checked. |
| `email_check` | Checked / Not checked / Domain doesn't exist / Lookups failed. |
| `email_provider` | Who handles their email (Google Workspace, Microsoft 365...). |
| `fake_email_protection` | DMARC in plain words: None / Watching only / Partly on / On / Couldn't check. |
| `dmarc_record` | The DMARC record as published. |
| `spf` | Approved-senders list (SPF): OK / Missing / Broken / Couldn't check. |
| `spf_problem` | What is wrong with the SPF record, in plain words. |
| `spf_record` | The SPF record as published. |
| `dkim` | Email signature (DKIM): Found, or Not confirmed. Not confirmed is not a problem. |

## For your tracker

| Field | What it holds |
| --- | --- |
| `contact_role` | "Owner" when the sentence that names them says they are the owner, else blank. |
| `email_found_on` | The web address of the page the published email address was found on. |
| `by_hand_note` | How customers reach them now, from the website, e.g. "No online booking, no chat, phone and contact form only." |
| `problems_found` | The email check results in plain words, e.g. "No fake-email protection. Typo in SPF." (never DKIM). |
| `recommended_package` | "Email Fix" or "Never Miss a Job", whichever fit score is higher (Email Fix when tied). |
| `fit_score_1_to_5` | The higher of the two scores on a 1-5 scale: 85+ = 5, 70-84 = 4, 45-69 = 3, 20-44 = 2, under 20 = 1, blank when both are Unknown. |
| `proof_link` | https://s4dcorp.com/?d=DOMAIN&n=FIRSTNAME, without &n= when the owner's first name isn't known; blank when they have no domain of their own. |
| `email_body` | The greeting and the first line, ready for you to finish the email. |
| `fit_notes` | Both fit scores with their reasons, and the sentence the owner's name came from (one per line). |

## Other

| Field | What it holds |
| --- | --- |
| `notes` | Anything worth knowing about the row: pages that couldn't be read, lookups that failed... |
| `checked_at` | When the row was checked. |
