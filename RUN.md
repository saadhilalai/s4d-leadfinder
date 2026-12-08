# How to run S4D Lead Finder on your Mac

You give it a CSV of businesses (name, website, niche, city). For each one it
checks the email settings of their domain and reads a few pages of their own
website. Then it writes a CSV with the **same columns as your Google Sheet
tracker**, in the same order, ready to paste in: the contact details, the
problems found, the package to offer (**Email Fix** or **Never Miss a
Job**), a 1-5 fit score, a link to your sample page, and a ready-made subject
and first line for your email. A second "full details" CSV keeps everything
else it found.

**It never sends any email.** It only reads public information: each
business's own website (homepage, contact page and sometimes the about page)
and the public DNS records of their domain. It never visits Google Maps,
Yelp, Facebook or any other directory.


## 1. One-time setup (about 5 minutes)

**Get the folder onto your Mac.** On the repository's GitHub page
(github.com/saadhilalai/s4d-leadfinder), click the green **Code** button,
then **Download ZIP**. Double-click the ZIP in your Downloads folder to unzip
it, and move the folder to your Documents folder. (It may be called
`s4d-leadfinder-main`; that's fine.)

**Open Terminal.** Press Cmd+Space, type `Terminal` and press Return.

**Go to the folder.** In Terminal, type `cd` and a space (don't press Return
yet), then drag the folder from Finder onto the Terminal window and press
Return.

**Try the demo.** Type this and press Return:

```bash
./leadfinder.sh --demo
```

The first time, it sets itself up, which needs the internet and takes a
minute or two. If a window pops up asking to install the *command line
developer tools*, click **Install**, wait until it finishes, then run the
same command again.

The demo checks 16 made-up businesses using saved web pages, so it doesn't
use the internet at all. You'll see a line for each business, then a
summary:

```
[ 1/16] Acme Plumbing - Email Fix: High, Never Miss a Job: High
[ 2/16] Picky Pest Control - Email Fix: High, Never Miss a Job: High
...
Saved the results for your tracker to my-data/sample-businesses-leads-20261205-1403.csv
Saved the full details to my-data/sample-businesses-details-20261205-1403.csv
Saved this summary to my-data/sample-businesses-summary-20261205-1403.txt
```

Open the first file to see what the results look like. If you got this far,
everything works.


## 2. Run it on your list

**1. Export your list as a CSV.** In Google Sheets, open the tab with the
businesses and choose **File > Download > Comma-separated values (.csv)**. In
Excel, use **File > Save As** and pick **CSV UTF-8**.

**2. Put it in the `my-data` folder** inside the tool's folder, and give it a
short name such as `tracker.csv`. Keep all your lists and results in
`my-data`: the repository on GitHub is public, and this folder is set up so
its contents are never uploaded.

**3. Try the first 5 businesses**, to check that the columns are picked up
correctly:

```bash
./leadfinder.sh my-data/tracker.csv --limit 5
```

**4. Then run the whole list:**

```bash
./leadfinder.sh my-data/tracker.csv
```

**5. Find the results** next to your CSV in `my-data`:

- `tracker-leads-20261205-1403.csv`: **for your tracker.** One row per
  business, with exactly the 32 columns of your Google Sheet tracker, in the
  same order and with the same titles (see section 3).
- `tracker-details-20261205-1403.csv`: **the full details.** Everything the
  tool found and worked out (each score and reason, each email check, each
  website signal...), plus all the columns from your own CSV. Use it when you
  want to know *why* a row says what it says.
- `tracker-summary-20261205-1403.txt`: the short summary (the same one shown
  at the end of the run).

The date and time are part of the name, so a new run never replaces an
earlier one.

**To add the rows to your Google Sheet tracker:**

1. In Google Sheets, choose **File > Import > Upload**, pick the
   `...-leads-....csv` file, and choose **Insert new sheet(s)**.
2. In that new tab, click the row number **2**, then press Cmd+Shift+Down
   to select every row below the titles. Press Cmd+C to copy.
3. Go to your tracker tab, click the first empty cell in column A, and press
   Cmd+V. The columns line up because they are the same, in the same order.
4. Delete the import tab when you are done.

### What your CSV needs

- A first row with column titles.
- A **business name** column and a **website** column. Titles such as
  "Business Name", "Company", "Website" or "URL" are found automatically.
- **Niche** and **city** columns are optional but help: the trade is used
  for the Never Miss a Job score, and both are used in the first lines.
- Any other columns (Status, Notes, Phone...) are copied to the end of the
  full details file, so nothing from your list is lost. (The file for your
  tracker keeps exactly the tracker's columns.)
- A website can be written any way: `joesplumbing.com`, `www.joesplumbing.com`
  or `https://joesplumbing.com/`.

If your titles are different, the tool says so and lists the columns it
found. Rename the column in your sheet, or tell the tool which column to use
in `leadfinder.toml` (see section 4).

### How long it takes

It checks 4 businesses at a time and waits 2 seconds between two pages of the
same website, to be polite. As a rough guide, count a few minutes per 100
businesses. Websites that are slow or down take longer: the tool waits up to
15 seconds for a page before giving up on it.

### Stopping and carrying on

Press **Ctrl+C** to stop. The rows already finished are kept in both
results files, and the summary says which row to carry on from, for example:

```bash
./leadfinder.sh my-data/tracker.csv --from-row 39
```

Row numbers are the ones your spreadsheet shows (row 1 is the titles).


## 3. Reading the results

### The file for your tracker

The columns are exactly the ones in your Google Sheet tracker. Columns the
tool can't fill are left blank for you.

| # | Column | What the tool puts in it |
|---|---|---|
| 1 | Lead ID | Blank (you fill it in). |
| 2 | Business name | From your CSV. |
| 3 | Niche | From your CSV. |
| 4 | City | From your CSV. |
| 5 | Website | From your CSV. |
| 6 | Contact name | The owner's first name, **only** if their own website clearly says it. Otherwise blank. |
| 7 | Contact role | "Owner" only if the website says that person is the owner. Blank otherwise (for example, when the site only says "founded by"). |
| 8 | Email | An address published on their own website. Never guessed or made up. |
| 9 | Phone | The phone number shown on their website. |
| 10 | Where we found them | The web address of the page the email was found on. |
| 11 | Approx. team size | Blank. |
| 12 | What they do by hand now | A short note from their website, e.g. "No online booking, no chat, phone and contact form only." |
| 13 | Problems we found | The email check results in plain words, e.g. "No fake-email protection. Typo in SPF." "None found." when the email setup looks fine. |
| 14 | Recommended package | "Email Fix" or "Never Miss a Job": whichever fit score is higher. Email Fix when they are equal. |
| 15 | Sample or proof link | `https://s4dcorp.com/?d=DOMAIN&n=FIRSTNAME` when we have a real first name, otherwise `https://s4dcorp.com/?d=DOMAIN`. Blank when they have no web address of their own (for example, only a Facebook page) or their domain doesn't exist. |
| 16 | Email subject | A subject line for your email. |
| 17 | Email body | The greeting and the first line. You write the rest. |
| 18 | Fit score (1-5) | The higher of the two fit scores: 85 or more = 5, 70-84 = 4, 45-69 = 3, 20-44 = 2, under 20 = 1. Blank when neither could be worked out. |
| 19-20 | Vetted by, Vetted date | Blank. |
| 21 | Status | "New". |
| 22-29 | Date sent, Follow-up 1 date, Follow-up 2 date, Reply date, Reply summary, Next step, Setup value $, Monthly value $ | Blank. |
| 30 | Notes | Both fit scores with the reasons in plain words, and the exact sentence from their website that the owner's name came from (so you can check it). |
| 31-32 | Follow-up 1 (day 3), Follow-up 2 (day 7) | Blank. |

### The full details file

This has everything else, including:

| Column | What it means |
|---|---|
| Email Fix Fit / Score / Reason | How good a lead this is for the Email Fix (0-100), and why. |
| Never Miss Fit / Score / Reason | The same for Never Miss a Job. |
| Lead With | Which offer the first line is written for. |
| Greeting, First Line | The two parts of the Email body. |
| Email Fix Line, Never Miss Line | The opening line for each offer, if you want the other one. |
| Owner Name Source | The exact sentence the owner's name came from. |
| Other Emails | Any other addresses published on their website. |
| Fake-Email Protection (DMARC) | None, Watching only, Partly on, or On. |
| Approved Senders (SPF) | OK, Missing or Broken. SPF Problem says what is wrong, in plain words. |
| Email Signature (DKIM) | Found or Not confirmed. Not confirmed is **not** a problem: it is never held against a lead. |
| Website Status | Read, or why it wasn't (no website, robots.txt said no, couldn't reach...). |
| Online Booking, Chat Widget, 24/7 or After-Hours... | Each thing seen on their website, with the words that showed it. |
| Notes | Anything worth knowing about that row. |
| (your own columns) | Every other column from your CSV, at the end. |

**Fit labels** (in the Notes and the full details): High is 70 to 100,
Medium 45 to 69, Low 20 to 44, Not a fit below 20. Unknown means it couldn't be checked (for example, the domain
doesn't exist, or only a Yelp link was listed).

**What makes a good Email Fix lead:** no fake-email protection (the biggest
reason), protection that is only watching or only partly on, an approved
senders list (SPF) that is missing or broken, and the business actually using
email on that domain. A domain that is already protected, or that takes no
email at all, scores low.

**What makes a good Never Miss a Job lead:** the website promises 24/7,
after-hours or emergency service; the phone number is the main way in (no
online booking, no website chat); and an urgent-call trade such as plumbing,
HVAC, electrical, locksmith or roofing. Businesses that already use an
answering service score low.

**The first lines** follow these rules: they never mention DKIM or
"signature"; they only say emails "can land in spam" when the approved
senders list (SPF) is missing or broken; subject lines never use the word
"spam"; no scare words, no made-up numbers, no exclamation marks, short
sentences. If a line can't meet the rules, a plain, friendly line is used
instead. Read each line before you send it: you know the business better
than the tool does.


## 4. Changing the columns and other settings

All the settings are in **`leadfinder.toml`** in the tool's folder. Open it
with TextEdit (right-click the file > **Open With** > **TextEdit**). Every
setting has a short note above it.

**The columns of the file for your tracker** are listed under `[columns]`,
one per line, in order. They are already set to match your Google Sheet
tracker, so you only need to change them if you change the tracker:

```toml
"Lead ID"         = ""
"Business name"   = "name"
"Status"          = "text: New"
```

**The columns of the full details file** are listed the same way under
`[details_columns]`.

- To **move** a column, move its line up or down.
- To **rename** a column, change the title on the left.
- To **leave a column out**, delete its line.
- To **keep a column but leave it blank**, write `""` on the right, like
  "Lead ID" above.
- To **write the same text in every row**, write `text:` and the text, like
  "Status" above.
- To **copy a column from your own CSV**, write `input:` and its title, for
  example `"Rep" = "input: Rep"`.

Everything that can go in a column is listed in `FIELDS.md` (or run
`./leadfinder.sh --list-fields`). Save the file and run the tool again; if
something in it is wrong, the tool says what before it checks anything.

**Other settings** you may want:

- `contact`: your website, shown to the sites the tool visits so their
  owners can see who was reading. Worth filling in.
- `never_visit`: extra sites to never visit, on top of the built-in list of
  directories and social media.
- `businesses_at_once` and `seconds_between_pages`: how fast it goes.
- Under `[input]`: which of your columns holds the name, website, niche and
  city, if the tool doesn't find them by itself.


## 5. If something goes wrong

- **"permission denied: ./leadfinder.sh"**: run `chmod +x leadfinder.sh run-tests.sh`
  once, then try again.
- **A window asks to install the command line developer tools**: click
  Install, wait until it finishes, then run the command again.
- **"Couldn't find the name column"** (or website column): rename that
  column in your sheet, or set `name_column` / `website_column` under
  `[input]` in `leadfinder.toml`.
- **"...is a spreadsheet file, not a CSV"**: download it as CSV (step 2.1).
- **Accents look wrong**: save the CSV as CSV UTF-8.
- **Many rows say the website couldn't be reached**: check your internet
  connection (and VPN), then run those rows again.
- **"The email lookups failed - try again later"**: a temporary hiccup. Run
  that row again with `--from-row` and `--limit 1`.
- **Setup went wrong**: delete the `.venv` folder inside the tool's folder
  (press Cmd+Shift+. in Finder to see hidden folders) and run the command
  again.


## 6. All the options

```
./leadfinder.sh my-data/tracker.csv              check every business
./leadfinder.sh my-data/tracker.csv --limit 5    only the first 5
./leadfinder.sh my-data/tracker.csv --from-row 39   start at row 39
./leadfinder.sh my-data/tracker.csv -o my-data/december.csv   name the results december.csv
                                                 (plus december-details.csv and december-summary.txt)
./leadfinder.sh --demo                           try it on the made-up list, offline
./leadfinder.sh --list-fields                    everything that can go in a column
./leadfinder.sh --help                           this list
```

To run the automatic tests: `./run-tests.sh`. They use saved web pages and
DNS answers, never the internet (the first time, it downloads the test tool).
