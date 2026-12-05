"""Small builders for email and website results, used by several tests."""

from leadfinder.models import (
    Business,
    DkimResult,
    DmarcResult,
    EmailCheck,
    MxResult,
    Signal,
    SpfResult,
    WebsiteCheck,
)

DEFAULT_PROBLEMS = {
    "missing": ["No SPF record found."],
    "typo": ["'inlcude:_spf.google.com' is not valid (probably a typo of 'include')."],
    "multiple": ["There are 2 SPF records. There must be exactly one, so inboxes treat it as broken."],
}


def email(
    spf="ok",
    dmarc="on",
    pct=100,
    mx="found",
    kind="",
    anyone=False,
    dkim="found",
    domain="joes.test",
    provider="Google Workspace",
):
    """An EmailCheck as if the DNS checks had run.

    spf: ok / missing / broken / error; kind: why it is broken.
    dmarc: none / watching / on / error; pct: its pct= value.
    mx: found / none / null_mx / error.
    """
    if spf == "ok":
        problems = []
    elif spf == "error":
        problems = ["Couldn't look up the SPF record: timeout"]
    else:
        problems = DEFAULT_PROBLEMS.get(kind or spf, ["Something in it is not valid."])
    hosts = ["aspmx.l.google.com"] if mx == "found" else []
    return EmailCheck(
        domain=domain,
        mx=MxResult(mx, hosts=hosts, provider=provider if mx == "found" else ""),
        spf=SpfResult(spf, problems=problems, problem_kind=kind, allows_anyone=anyone),
        dmarc=DmarcResult(dmarc, policy={"on": "reject", "watching": "none"}.get(dmarc, ""), pct=None if dmarc in ("none", "error") else pct),
        dkim=DkimResult(dkim),
    )


def _signal(value, claim=False):
    """True/False/None as they are; a string means "yes", with that wording."""
    if isinstance(value, str):
        if claim:
            return Signal(True, 'says "%s" on the homepage' % value, quote=value)
        return Signal(True, "%s on the homepage" % value)
    return Signal(value, "")


def site(
    status="ok",
    phone=True,
    form=True,
    booking=False,
    chat=False,
    after_hours=False,
    emergency=False,
    answering=False,
    owner="",
    public_email="",
):
    """A WebsiteCheck. For a site that wasn't read, every signal is unknown."""
    if status != "ok":
        return WebsiteCheck(status=status, owner_first_name=owner, public_email=public_email)
    return WebsiteCheck(
        status="ok",
        phone_shown=_signal(phone),
        contact_form=_signal(form),
        online_booking=_signal(booking),
        chat_widget=_signal(chat),
        after_hours=_signal(after_hours, claim=True),
        emergency_service=_signal(emergency, claim=True),
        answering_service=_signal(answering, claim=True),
        owner_first_name=owner,
        public_email=public_email,
    )


def business(name="Joe's Plumbing", niche="Plumbing", city="Houston", website="joes.test"):
    return Business(2, name, website, niche, city)
