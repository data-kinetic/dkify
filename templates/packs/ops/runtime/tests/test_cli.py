"""[FALSF] The CLI's exit code and its output agree with what actually happened.

A pack is used through its commands, so a command that prints a summary and returns 0 over a
ledger it could not read is the same silent-degradation failure as a figure rendered from a
missing feed — just one layer further out, where nobody is looking for it.

What these pin down: the warnings `ops facts` collects are printed rather than swallowed;
`ops show` fails loudly and usefully when the ledger has never been emitted; and an unknown
command is an error, not a help screen with a success code.
"""
from __future__ import annotations

import datetime as dt
import json

import pytest

from ops import __main__ as cli
from ops import facts


def _live(**cells):
    return {"record_status": "live", **cells}


def test_facts_writes_the_ledger_and_prints_its_warnings(wired, capsys):
    wired("vendors", [_live(vendor="A", status="active", annual_cost_usd="")])

    code = cli.main(["facts"])
    out = capsys.readouterr().out

    assert code == 0
    written = json.loads(wired.facts.read_text())
    assert written["figures"]["vendor_count"]["value"] == 1
    # The empty insurance and entity ledgers, and the unpriced vendor, all have to surface.
    assert "insurance.csv" in out and "annual_cost_usd" in out


def test_show_fails_loudly_when_the_ledger_was_never_emitted(wired, capsys):
    code = cli.main(["show"])
    out = capsys.readouterr().out

    assert code == 1
    assert "ops facts" in out          # the message names the command that fixes it


def test_show_reads_the_emitted_ledger_back(wired, capsys):
    wired("insurance", [_live(policy="Cyber", status="active", annual_premium_usd="14000")])
    cli.main(["facts"])
    capsys.readouterr()

    code = cli.main(["show"])
    out = capsys.readouterr().out

    assert code == 0
    assert "insurance_annual_premium_usd" in out
    assert "$14,000" in out


def test_renewals_lists_every_ledger_in_date_order(wired, capsys):
    wired("vendors", [_live(vendor="Cloud Co", status="active", contract_end="2026-07-15",
                            renewal_notice_days="30", auto_renew="yes")])
    wired("insurance", [_live(policy="Cyber", status="active", expiry_date="2026-06-20")])
    wired("entities", [_live(entity="Parent", status="active", good_standing="yes",
                             annual_report_due="2026-06-10")])

    code = cli.main(["renewals", "--today", "2026-06-01"])
    out = capsys.readouterr().out

    assert code == 0
    assert out.index("Parent") < out.index("Cyber") < out.index("Cloud Co")
    assert "auto-renews" in out         # the fact that makes a notice period urgent


def test_renewals_says_so_when_nothing_is_due(wired, capsys):
    """An empty list rendered as nothing reads as "the command did not run"."""
    wired("vendors", [_live(vendor="A", status="active", contract_end="2028-01-01")])

    cli.main(["renewals", "--today", "2026-06-01"])

    assert "nothing" in capsys.readouterr().out.lower()


def _example(**cells):
    return {"record_status": "example", **cells}


def test_renewals_says_when_its_to_do_list_is_made_of_example_rows(wired, capsys):
    """`renewals` was the one ledger-reading command that never printed this warning.

    It is also the one whose output is a to-do list somebody acts on — `vendors`, `insurance`
    and `entities` print a register you are reading, `renewals` prints dates you are going to
    put in a calendar and chase. A scaffolded row saying a policy lapses in July, printed with
    no mark on it, is the example data escaping into the real world by the shortest route this
    pack has, and it was the only route left unguarded.
    """
    wired("vendors", [_example(vendor="EXAMPLE — Cloud Co", status="active",
                               contract_end="2026-07-15")])

    assert cli.main(["renewals", "--today", "2026-06-01"]) == 0
    out = capsys.readouterr().out

    assert "EXAMPLE — Cloud Co" in out
    warned = [ln for ln in out.splitlines() if "⚠" in ln]
    assert warned, out
    # Named, because `renewals` spans three registers: "some ledger here is scaffolded" leaves
    # the reader to work out which of the dates in front of them they are allowed to trust.
    assert any("vendor" in ln and "record_status" in ln for ln in warned), warned


def test_renewals_warns_about_examples_even_when_nothing_falls_due(wired, capsys):
    """The empty case is the one that most needs it.

    "nothing falls due in this window" over a register of placeholders is a clean bill of
    health issued about a company nobody has written down yet — and unlike the populated case
    there is no odd-looking row on screen to prompt the reader to check.
    """
    wired("insurance", [_example(policy="EXAMPLE — Cyber", status="active",
                                 expiry_date="2028-01-01")])

    cli.main(["renewals", "--today", "2026-06-01"])
    out = capsys.readouterr().out

    assert "nothing falls due" in out
    assert any("⚠" in ln and "record_status" in ln for ln in out.splitlines()), out


def test_an_unknown_command_is_an_error(capsys):
    assert cli.main(["insurence"]) == 2


def test_no_arguments_prints_a_usage_that_lists_every_command(capsys):
    """A dispatcher whose help drifts from its table is how a command becomes undiscoverable
    while still existing — the usual way a `renewals` nobody knows about goes unrun."""
    assert cli.main([]) == 0
    out = capsys.readouterr().out

    for name in cli._COMMANDS:
        assert f"  {name}" in out, name


def test_a_bad_today_is_rejected_rather_than_ignored(wired, capsys):
    """Silently falling back to the real today would make a dated report quietly undated."""
    assert cli.main(["renewals", "--today", "01/06/2026"]) == 2
    assert "ISO" in capsys.readouterr().out


def test_vendors_reports_the_register_including_what_it_cannot_price(wired, capsys):
    wired("vendors", [
        _live(vendor="Cloud Co", status="active", annual_cost_usd="24000"),
        _live(vendor="Unpriced Co", status="active", annual_cost_usd=""),
        _live(vendor="Gone Co", status="cancelled", annual_cost_usd="9000"),
    ])

    assert cli.main(["vendors"]) == 0
    out = capsys.readouterr().out

    assert "2 active" in out
    assert "$24,000" in out
    assert "Unpriced Co" in out        # named, not folded into a count
    assert "9,000" not in out          # a cancelled contract is not forward spend


def test_insurance_reports_the_programme_including_what_it_cannot_price(wired, capsys):
    """The same rule as `ops vendors`, on the command that was quietly not following it: a
    policy with no premium is not a policy that costs nothing, and a headline that sums the
    priced ones has to say how many that was."""
    wired("insurance", [
        _live(policy="Cyber", status="active", annual_premium_usd="14000"),
        _live(policy="Crime", status="active", annual_premium_usd=""),
    ])

    assert cli.main(["insurance"]) == 0
    out = capsys.readouterr().out

    assert "2 bound" in out
    assert "$14,000/yr" in out
    assert "1 priced" in out           # the premium is a floor, and the line says so
    assert "Crime" in out              # named, not folded into a count


def test_vendors_prints_no_spend_headline_when_not_one_active_row_is_priced(wired, capsys):
    """`sum([])` is 0, and the command printed it as money.

    Two active vendors nobody has priced came out as "$0/yr across 0 priced" with a zero exit
    code, which is the claim that two live contracts cost nothing — made out of no data, on the
    screen a human actually reads. `ops facts` over the same file already omitted the figure and
    said why; the command was the copy of the rule that had not been updated.
    """
    wired("vendors", [_live(vendor="A", status="active", annual_cost_usd=""),
                      _live(vendor="B", status="active", annual_cost_usd="")])

    assert cli.main(["vendors"]) == 0
    out = capsys.readouterr().out

    assert "2 active" in out
    assert "$0/yr" not in out           # the number that was never in the register
    assert "—/yr across 0 priced" in out
    warned = [ln for ln in out.splitlines() if "⚠" in ln]
    assert any("annual_cost_usd" in ln and "A, B" in ln for ln in warned), out


def test_insurance_prints_no_premium_headline_when_no_bound_policy_is_priced(wired, capsys):
    """The same absence on the programme. A quoted policy's premium is not the bound one's.

    `quoted` rows carry a price and are emphatically not cover, so a register whose only figure
    sits on an unbound quote must still say the bound programme is unpriced — otherwise the
    reassuring number on screen is the one thing the ledger says we have not bought.
    """
    wired("insurance", [
        _live(policy="Cyber", status="active", annual_premium_usd=""),
        _live(policy="D&O", status="quoted", annual_premium_usd="9500"),
    ])

    assert cli.main(["insurance"]) == 0
    out = capsys.readouterr().out

    assert "$0/yr" not in out
    assert "$9,500/yr" not in out       # a quote is not the premium of the bound programme
    assert "—/yr in premium across 0 priced" in out
    warned = [ln for ln in out.splitlines() if "⚠" in ln]
    assert any("annual_premium_usd" in ln and "Cyber" in ln for ln in warned), out


@pytest.mark.parametrize("name,command,key,rows", [
    ("vendors", "vendors", "vendor_annual_spend_usd", [
        # priced, unpriced, and a recorded 0 — the three things a money cell can be.
        _live(vendor="Priced Co", status="active", annual_cost_usd="24000"),
        _live(vendor="Unpriced Co", status="active", annual_cost_usd=""),
        _live(vendor="Free Co", status="active", annual_cost_usd="0"),
    ]),
    ("insurance", "insurance", "insurance_annual_premium_usd", [
        _live(policy="Cyber", status="active", annual_premium_usd=""),
        _live(policy="Crime", status="active", annual_premium_usd=""),
    ]),
    ("vendors", "vendors", "vendor_annual_spend_usd", [
        _live(vendor="Gone Co", status="cancelled", annual_cost_usd="9000"),
    ]),
])
def test_the_command_and_the_emitted_ledger_never_disagree_about_a_money_total(
        wired, capsys, name, command, key, rows):
    """Whether there is a total is one question, so it must have one answer.

    Not "the CLI prints what facts.json holds" — the two render differently on purpose — but the
    weaker claim that broke: a figure `build()` refuses to publish must not appear as money in
    the command over the same register, and one it does publish must not be a dash. That is the
    class the "$0 across 0 priced" defect belonged to, and it survived the first fix because the
    rule lived in `facts.py` while the commands kept a sum of their own.
    """
    wired(name, rows)

    built = facts.build(today=dt.date(2026, 6, 1))
    assert cli.main([command]) == 0
    headline = capsys.readouterr().out.splitlines()[0]

    if key in built.envelope["figures"]:
        assert built.envelope["figures"][key]["display"] in headline, headline
    else:
        assert "—/yr" in headline, headline
        assert "$" not in headline, headline


def test_insurance_says_in_words_when_bound_cover_has_no_expiry_date(wired, capsys):
    """`expires —` beside `active` reads as "does not lapse". It means nobody wrote it down.

    This is the register whose own header says silent lapse is the failure it exists to
    prevent, and the vendor command already writes "no term recorded" for the same gap. An
    em-dash was the quietest possible rendering of the one thing the command is for.

    A quote keeps the dash. A quoted policy has no dates on purpose — a quote with an effective
    date in it reads as cover that exists — so nagging about its missing expiry would push a
    curator to invent exactly the dates D008 keeps out of the file.
    """
    wired("insurance", [
        _live(policy="Rolling Cover", status="active", expiry_date=""),
        _live(policy="D&O quoted", status="quoted", expiry_date=""),
    ])

    assert cli.main(["insurance"]) == 0
    out = capsys.readouterr().out

    assert "no expiry recorded" in out
    assert "expires —" in out                    # the quoted row, and only the quoted row
    warned = [ln for ln in out.splitlines() if "⚠" in ln]
    assert any("Rolling Cover" in ln for ln in warned), out
    assert not any("D&O quoted" in ln for ln in warned), out


def test_entities_does_not_print_a_never_filled_cell_as_the_answer_unknown(wired, capsys):
    """`unknown` is an answer this register can give, so a default must not also give it.

    entities.csv's header makes `unknown` first-class on purpose — a curator who has chased the
    certificate and cannot get one needs somewhere honest to say so, or `yes` gets typed by
    someone who has seen nothing. `r["good_standing"] or "unknown"` then printed the same word
    for a cell nobody has touched, which reads as work that was done. The two rows below differ
    in the ledger and have to differ on screen.
    """
    wired("entities", [
        _live(entity="Looked At Co", status="active", jurisdiction="DE", good_standing="unknown"),
        _live(entity="Never Filled Co", status="active", jurisdiction="DE", good_standing=""),
    ])

    assert cli.main(["entities"]) == 0
    out = capsys.readouterr().out
    rows = {ln.split()[0]: ln for ln in out.splitlines() if ln.startswith("    ")}

    assert "standing: unknown" in rows["Looked"]
    assert "standing: unknown" not in rows["Never"], rows["Never"]
    assert "standing:" in rows["Never"], rows["Never"]        # it still says something
    # Both remain unconfirmed — neither row says `yes`, and that part was never wrong.
    assert "2 entit(ies) with unconfirmed good standing" in out


def test_a_ledger_that_will_not_parse_stops_the_command_with_a_message(wired, capsys):
    """A traceback is an acceptable failure; a summary printed over an unreadable ledger is
    not. The command must not be the thing that swallows it."""
    wired("vendors", raw="vendor,category\nA,saas\n")

    code = cli.main(["vendors"])
    out = capsys.readouterr().out

    assert code == 1
    assert "vendors.csv" in out


def test_the_dates_a_command_is_given_reach_the_ledger_it_writes(wired):
    cli.main(["facts", "--today", "2026-06-01"])

    assert json.loads(wired.facts.read_text())["generated"] == "2026-06-01"
    assert dt.date.fromisoformat("2026-06-01")
