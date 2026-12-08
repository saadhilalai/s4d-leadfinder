"""The command line.

    ./leadfinder.sh my-data/tracker.csv
    ./leadfinder.sh --demo

See RUN.md for the step-by-step guide.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from . import __version__
from .config import REPO_DIR, ConfigError, Settings, find_config, load_settings
from .dns_client import CachingResolver, Resolver
from .fetcher import PoliteFetcher
from .inputs import InputError, read_businesses
from .models import Business, Lead
from .output import LeadCsvWriter, fields_markdown, input_column_of, plan_columns
from .pipeline import LeadChecker, check_all, finished_after_stop, user_agent
from .summary import format_summary

DEMO_INPUT = REPO_DIR / "examples" / "sample-businesses.csv"
DEMO_FIXTURES = REPO_DIR / "tests" / "fixtures"
DEMO_OUTPUT_DIR = REPO_DIR / "my-data"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="leadfinder",
        description=(
            "Checks local service businesses' email settings (public DNS records) and their own "
            "websites, then writes a CSV of scored leads with a first line for each. "
            "It never sends any email."
        ),
    )
    parser.add_argument("csv", nargs="?", help="the CSV of businesses (business name, website, niche, city)")
    parser.add_argument(
        "-o", "--output", metavar="FILE",
        help="where to save the results CSV for your tracker (default: next to your CSV, named "
             "...-leads-DATE-TIME.csv); the full details go next to it",
    )
    parser.add_argument("--config", metavar="FILE", help="the settings file to use (default: leadfinder.toml)")
    parser.add_argument("--limit", type=int, metavar="N", help="only check the first N businesses (for a quick test)")
    parser.add_argument(
        "--from-row", type=int, metavar="ROW",
        help="start at this row of your CSV (the row number your spreadsheet shows), to carry on after a stop",
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="try the tool on the sample list without the internet, using saved pages and DNS answers",
    )
    parser.add_argument("--list-fields", action="store_true", help="list everything that can go in a column")
    parser.add_argument("--version", action="version", version="S4D Lead Finder %s" % __version__)
    return parser


def _shown(path: Path) -> str:
    """A path for messages: from the current folder if it is inside it, else from your home folder."""
    path = Path(os.path.abspath(path))
    for base, prefix in ((Path.cwd(), ""), (Path.home(), "~/")):
        try:
            return prefix + str(path.relative_to(base))
        except ValueError:
            continue
    return str(path)


def _free_path(folder: Path, name: str, suffix: str) -> Path:
    path = folder / (name + suffix)
    number = 2
    while path.exists():
        path = folder / ("%s-%d%s" % (name, number, suffix))
        number += 1
    return path


def output_paths(
    input_path: Path, output: Optional[str], stamp: str, folder: Optional[Path] = None
) -> Tuple[Path, Path, Path]:
    """Where the tracker CSV, the full details CSV and the summary go."""
    if output:
        chosen = Path(output).expanduser()
        if chosen.is_dir():
            folder = chosen
        else:
            if chosen.suffix.lower() != ".csv":
                chosen = chosen.with_name(chosen.name + ".csv")
            return (chosen, chosen.with_name(chosen.stem + "-details.csv"),
                    chosen.with_name(chosen.stem + "-summary.txt"))
    folder = folder or input_path.parent
    return (
        _free_path(folder, "%s-leads-%s" % (input_path.stem, stamp), ".csv"),
        _free_path(folder, "%s-details-%s" % (input_path.stem, stamp), ".csv"),
        _free_path(folder, "%s-summary-%s" % (input_path.stem, stamp), ".txt"),
    )


def build_tools(settings: Settings, demo: bool) -> Tuple[PoliteFetcher, Resolver]:
    """The web fetcher and the DNS resolver: real ones, or saved answers for the demo."""
    agent = user_agent(settings.contact)
    if demo:
        from .fixtures import FixtureHttpClient, FixtureResolver

        client = FixtureHttpClient.from_manifest(DEMO_FIXTURES / "web" / "manifest.json")
        resolver: Resolver = FixtureResolver.from_dir(DEMO_FIXTURES / "dns")
        fetcher = PoliteFetcher(client, agent, min_delay=0.0, never_visit=settings.never_visit)
        return fetcher, resolver

    from .dns_client import DnsPythonResolver
    from .http_client import UrllibHttpClient

    client = UrllibHttpClient(agent, timeout=settings.timeout_seconds)
    resolver = CachingResolver(DnsPythonResolver(lifetime=min(10.0, settings.timeout_seconds)))
    fetcher = PoliteFetcher(client, agent, min_delay=settings.seconds_between_pages, never_visit=settings.never_visit)
    return fetcher, resolver


def _fit_word(lead: Lead) -> str:
    return "Email Fix: %s, Never Miss a Job: %s" % (lead.email_fix.label, lead.never_miss.label)


def _error(message: object) -> int:
    print("Problem: %s" % message, file=sys.stderr)
    return 2


def _say(text: str = "") -> None:
    """Show a message. If the messages can't be shown any more (the window
    was closed, or they were piped into "head"), carry on without them:
    the results file is what matters."""
    try:
        print(text, flush=True)
    except BrokenPipeError:
        _messages_go_nowhere()
    except ValueError:  # the output was already closed
        pass


def _messages_go_nowhere() -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except (OSError, ValueError):
        pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list_fields:
        print(fields_markdown())
        return 0
    if args.limit is not None and args.limit < 1:
        return _error("--limit needs a number of 1 or more.")
    if args.from_row is not None and args.from_row < 2:
        return _error("--from-row needs a row number of 2 or more (row 1 holds the column titles).")

    try:
        config_path = find_config(args.config)
        settings = load_settings(config_path)
    except ConfigError as exc:
        return _error(exc)

    if args.demo:
        input_path = Path(args.csv).expanduser() if args.csv else DEMO_INPUT
    elif args.csv:
        input_path = Path(args.csv).expanduser()
    else:
        parser.print_help()
        return 2

    try:
        input_file = read_businesses(input_path, settings.input_column_names)
    except InputError as exc:
        return _error(exc)
    candidates = input_file.businesses
    if args.from_row:
        candidates = [business for business in candidates if business.row_number >= args.from_row]
        if not candidates:
            return _error("There are no businesses from row %d on: the last one is on row %d."
                          % (args.from_row, input_file.businesses[-1].row_number))
    businesses = candidates[: args.limit] if args.limit else candidates

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    demo_folder = DEMO_OUTPUT_DIR if args.demo and not args.output else None
    if demo_folder is not None:
        demo_folder.mkdir(exist_ok=True)
    csv_path, details_path, summary_path = output_paths(input_path, args.output, stamp, demo_folder)
    if input_path.resolve() in (csv_path.resolve(), details_path.resolve()):
        return _error("The results would overwrite your input file. Choose another name with --output.")
    if not csv_path.parent.is_dir():
        return _error("The folder %s doesn't exist." % _shown(csv_path.parent))

    notes = list(input_file.notes)
    for _, name in list(settings.columns) + list(settings.details_columns):
        header = input_column_of(name)
        note = 'Your settings copy the column "%s", but this CSV has no such column, so it is blank.' % header
        if header is not None and header not in input_file.headers and note not in notes:
            notes.append(note)
    # The tracker CSV has exactly the columns of your tracker; the full
    # details CSV also keeps every other column of your input CSV.
    plan = plan_columns(settings.columns)
    details_plan = plan_columns(settings.details_columns, input_file.headers, settings.keep_other_input_columns,
                                input_file.used_headers)
    fetcher, resolver = build_tools(settings, args.demo)
    checker = LeadChecker(fetcher, resolver, read_about_page=settings.read_about_page)

    _say("S4D Lead Finder %s" % __version__)
    if args.demo:
        _say("Demo: using saved web pages and DNS answers (tests/fixtures). Nothing is fetched from the internet.")
    columns = ", ".join('%s = "%s"' % (key, header) for key, header in input_file.columns.items() if header)
    _say("Reading %s: %s (%s)." % (_shown(input_path), _count(len(input_file.businesses)), columns))
    if len(businesses) < len(input_file.businesses):
        _say("Checking %s: rows %d to %d." % (
            _count(len(businesses)), businesses[0].row_number, businesses[-1].row_number))
    _say("Settings: %s. Results: %s" % (_shown(config_path) if config_path else settings.source, _shown(csv_path)))
    if not args.demo:
        _say("Checking %d at a time, %s s between pages of the same website. Press Ctrl+C to stop; "
             "finished rows are kept." % (settings.businesses_at_once, settings.seconds_between_pages))
    _say("No emails are ever sent.\n")

    total = len(businesses)
    state = {"done": 0, "stopped": False}
    print_lock = threading.Lock()

    def progress(_: int, lead: Lead) -> None:
        with print_lock:
            if state["stopped"]:
                return
            state["done"] += 1
            name = lead.business.name or lead.business.website
            _say("[%*d/%d] %s - %s" % (len(str(total)), state["done"], total, name, _fit_word(lead)))

    leads: List[Lead] = []
    started = time.monotonic()
    with LeadCsvWriter(csv_path, plan) as writer, LeadCsvWriter(details_path, details_plan) as details:

        def save(lead: Lead) -> None:
            writer.write(lead)
            details.write(lead)
            leads.append(lead)

        results = check_all(businesses, checker, settings.businesses_at_once, on_finished=progress)
        try:
            for lead in results:
                save(lead)
        except KeyboardInterrupt:
            with print_lock:
                state["stopped"] = True
                _say("\nStopped. Saving the rows finished so far...")
            for lead in finished_after_stop(results):
                save(lead)

    carry_on = _carry_on_note(candidates, leads, bool(state["stopped"]), args.limit)
    if carry_on:
        notes.append(carry_on)
    summary = format_summary(
        leads,
        input_name=_shown(input_path),
        output_name="%s (full details: %s)" % (_shown(csv_path), _shown(details_path)),
        seconds=time.monotonic() - started,
        notes=notes,
        stopped_early=bool(state["stopped"]),
    )
    summary_path.write_text(summary, encoding="utf-8")
    _say("\n" + summary)
    _say("Saved the results for your tracker to %s" % _shown(csv_path))
    _say("Saved the full details to %s" % _shown(details_path))
    _say("Saved this summary to %s" % _shown(summary_path))
    return 130 if state["stopped"] else 0


def _count(number: int) -> str:
    return "%d business%s" % (number, "" if number == 1 else "es")


def _carry_on_note(candidates: Sequence[Business], leads: Sequence[Lead], stopped: bool,
                   limit: Optional[int]) -> str:
    """How to check the rows this run didn't get to (after Ctrl+C or --limit)."""
    checked = {lead.business.row_number for lead in leads}
    next_row = next((business.row_number for business in candidates if business.row_number not in checked), None)
    if next_row is None:
        return ""
    if stopped:
        why = "The run was stopped"
    elif limit:
        why = "--limit %d was used" % limit
    else:
        return ""
    return "%s, so rows from %d on were not checked. To carry on from there, run the same command again " \
        "with --from-row %d%s." % (why, next_row, next_row, " (and leave out --limit to check all the rest)" if limit else "")
