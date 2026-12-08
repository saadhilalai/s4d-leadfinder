# S4D Lead Finder

Finds the best leads for S4D's two offers among local service businesses:

- **Email Fix** ($250): putting a business's email settings right (fake-email
  protection and the approved senders list).
- **Never Miss a Job** ($495 setup + $297/month): an AI receptionist for the
  calls they can't take.

You give it a CSV of businesses exported from your tracker. It checks each
business's email settings and its own website, then writes a CSV with the
same 32 columns as your Google Sheet tracker (contact, problems found,
recommended package, 1-5 fit score, sample link, subject and first line),
a second CSV with the full details, and a short summary of the whole list.

**It never sends any email**, and it only reads public information: each
business's own website and the public DNS records of its domain.

**To run it, follow [RUN.md](RUN.md).** In short, on a Mac:

```bash
./leadfinder.sh --demo                  # try it offline on 16 made-up businesses
./leadfinder.sh my-data/tracker.csv     # check your own list
```


## What it checks

### Email settings (public DNS records only)

| Check | What counts |
|---|---|
| Mail server (MX) | Who handles their email (Google Workspace, Microsoft 365...). A "null MX" ("this domain takes no email") is not counted as a mail server. |
| Approved senders list (SPF) | Must be one valid record. Typos such as `inlcude:`, two or more SPF records, an invalid entry, more than 10 DNS lookups or an include that leads nowhere all count as **broken**. Ending in `+all` (approves everyone) is flagged. |
| Fake-email protection (DMARC) | **None** (no usable record), **watching only** (`p=none`, or `pct=0`), or **on** (`p=quarantine` or `p=reject`). On for less than 100% of email is "partly on". |
| Email signature (DKIM) | Selectors tried: google, selector1, selector2, default, k1, s1, s2, mail, dkim. Only counts as found when `p=` holds a real key; an empty `p=` is not found. Not found is **never** a problem, just "not confirmed". |

The domain checked is the business's own website domain. When the website is
on a shared builder address (Wix, Squarespace...), the domain of an email
address published on the site is used if it is their own; Gmail, Yahoo and
the like are never checked.

### Their own website

- **Pages read:** the homepage, the contact page it links to, and the about
  page only when looking for the owner's name. At most three pages per
  business.
- **Polite:** robots.txt is read first and obeyed (including any
  `Crawl-delay`), there are at least 2 seconds between two pages of the same
  site, and every request says who is asking:
  `S4D-LeadFinder/1.0.0 (business lead research; reads only the homepage, contact and about pages; contact: ...)`.
  Pages are only read, never submitted to; nothing is clicked.
- **Never visited:** Google Maps, Yelp, Facebook, Instagram, Angi,
  HomeAdvisor, Thumbtack, Houzz, BBB, Yellow Pages, Nextdoor and other
  directories or social sites (the full list is in `leadfinder/domains.py`;
  you can add more in `leadfinder.toml`). A website that forwards to one of
  them, or a link to one, is not followed.
- **Signals** (homepage and contact page): phone number shown, contact form,
  online booking, website chat, 24/7 or after-hours claims, emergency
  service, an answering service, a link to reviews. Each one says where it
  was seen, so you can check.
- **Public email:** only an address the business published on those pages
  (as text, a mailto link, hidden by Cloudflare's email protection, or written
  as "name [at] domain [dot] com"). Addresses are never guessed or built.
- **Owner first name:** only when their own site plainly says who the owner
  is ("Hi, I'm Mike, owner of...", "Mike Smith, Owner"). Two different owners,
  a review signed "Owner", or a founder from long ago: left blank. The sentence
  it came from is saved next to it.

### Scores and first lines

Each lead gets a score from 0 to 100 for each offer (High 70+, Medium 45+,
Low 20+, Not a fit below 20, or Unknown when it couldn't be checked) and the
reason in plain words, for example:

> No fake-email protection (DMARC): anyone can send email that looks like it
> came from acmeplumbing.test. Approved-senders list (SPF) is broken:
> 'inlcude:_spf.google.com' is not valid (probably a typo of 'include').
> Their own emails can land in spam. They use email on this domain (Google
> Workspace).

The first line is written for a busy owner in plain English, for example:

> Right now anyone can send an email that looks like it came from
> acmeplumbing.test. There's also a small typo in your email settings, so
> your own emails can land in spam. Both are quick fixes.

Every line is checked against S4D's rules before it is used: never mention
DKIM or "signature"; only say emails "can land in spam" when SPF is missing or
broken; never "spam" in a subject line; no scare words, no made-up numbers, no
exclamation marks, short sentences. A line that fails falls back to a plain,
friendly one.


## The results

- **Tracker CSV** (`...-leads-....csv`): one row per business, in the order
  of your list, with exactly the columns of the Google Sheet tracker, in the
  same order and with the same titles, ready to paste in. Columns the tool
  can't fill are blank; Status is "New". See [RUN.md](RUN.md#3-reading-the-results)
  for what goes in each one.
- **Full details CSV** (`...-details-....csv`): everything else the tool
  found and worked out, plus your other columns (Status, Notes...) at the
  end, so nothing is lost.
- Both files' columns, order and titles are set in
  [`leadfinder.toml`](leadfinder.toml) (`[columns]` and `[details_columns]`);
  every possible column is described in [FIELDS.md](FIELDS.md). Both are
  saved row by row, so a stopped run keeps what it finished.
- **Summary**: how many were checked, how many have no fake-email protection,
  a broken or missing SPF, and so on; the best leads for each offer; and the
  rows to look at by hand.


## Your data

This repository is public. Keep your lists and results in the `my-data`
folder: its contents are never uploaded (see `.gitignore`). The example list
in `examples/` is made up, and the demo never goes on the internet.


## For developers

Python 3.9 or newer; the only outside packages are `dnspython`, `certifi`
and, on Python before 3.11, `tomli`. `leadfinder.sh` and `run-tests.sh` set up
a private `.venv` folder on first use.

```bash
./run-tests.sh            # every test
./run-tests.sh -k spf     # only some
```

The tests never use the internet: the network is switched off while they
run, and they use saved DNS answers (`tests/fixtures/dns/*.json`) and saved
web pages (`tests/fixtures/web/`). They cover every rule above, including the
edge cases (empty DKIM key, SPF typo, `pct=0`, null MX), a full run of the
demo, and safety checks on the code itself: nothing can send email, and only
`http_client.py` and `dns_client.py` can reach the internet.

| Module | What it does |
|---|---|
| `cli.py`, `__main__.py` | The command line. |
| `pipeline.py` | Checks each business from start to finish, a few at a time. |
| `inputs.py` | Reads your CSV and finds the name, website, niche and city columns. |
| `mx.py`, `spf.py`, `dmarc.py`, `dkim.py`, `taglist.py`, `emailcheck.py` | The email checks. |
| `dns_client.py` | Public DNS lookups (dnspython), with a cache. |
| `fetcher.py`, `robots.py`, `http_client.py` | Polite page reading: robots.txt, pauses, redirects. |
| `domains.py` | Website addresses, directories never to visit, website builders. |
| `website.py`, `html_page.py`, `signals.py`, `contacts.py`, `first_names.py` | What their website shows: signals, emails, owner name. |
| `fit.py` | The two fit scores and their reasons. |
| `outreach.py` | The first lines and subject lines, and the rules they must pass. |
| `tracker.py` | The extra tracker columns: contact role, by-hand note, problems found, package, 1-5 score, sample link, notes. |
| `output.py`, `config.py`, `summary.py` | The results CSVs, the settings file and the summary. |
| `models.py` | What each check finds, as plain data. |
| `fixtures.py` | Saved DNS answers and pages, for the tests and the demo. |
