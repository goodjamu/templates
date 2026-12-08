#!/usr/bin/env python3
"""Proves the checker still works. Run after every change to rules.json or check.py.
  python3 -I test_rules.py   -> exit 0 when everything passes

1. Every rule catches each of its 'bad' examples and lets its 'good' ones pass.
2. A corpus of everyday harmless Good Jamu text raises no BLOCK in any scope
   (false alarms teach people to skip the tool).
3. Input handling: HTML attributes, Liquid strings, markdown links, line breaks,
   entities; and exit codes (empty input, missing file, --allow trace).
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from check import SCOPES, check, load_rules, to_text, validate, RulesError  # noqa: E402

HARMLESS = [
    "Vragen? Ons team helpt bij elke bestelling.",
    "Anna helps with packing every Friday.",
    "We gaan zorgvuldig om met de bescherming van je gegevens. Lees onze privacyverklaring.",
    "Je bestelling 8915770123 is onderweg en komt morgen aan.",
    "The cap protects the bottle in transit.",
    "Aanbevolen door vrienden, gemaakt door Anna.",
    "20% minder verpakking dan vorig jaar.",
    "Verzending binnen Nederland en België is altijd gratis.",
    "Island Ginger, 500 ml concentraat. Meng een deel met vijf delen water.",
    "Biologisch, vegan en alcoholvrij. Gemaakt in Nederland.",
    "Your order has shipped. Track it here.",
    "Bitter, warm and a little spicy. One shot in 200 ml water, every morning.",
    "Two people, one family drink, five years of building it.",
    "Today: EkoPlaza, STACH and our own bar at events.",
    "Pittig, fris, met een rijke smaak van specerijen.",
    "Drink it ice cold from the can, over ice or as an alcohol-free spritz.",
    "Ah, that first sip.",
    "Low in calories.",
]


def unit():
    fails = []
    rules = load_rules(os.path.join(HERE, "rules.json"))
    for r in rules:
        if not r.get("bad") or not r.get("good"):
            fails.append(f"{r['id']}: needs at least one bad and one good example")
            continue
        for scope in r.get("scopes", SCOPES):
            for ex in r["bad"]:
                f, _ = check(to_text(ex), scope, [r])
                if not f:
                    fails.append(f"{r['id']} [{scope}] missed bad example: {ex!r}")
            for ex in r["good"]:
                f, _ = check(to_text(ex), scope, [r])
                if f:
                    fails.append(f"{r['id']} [{scope}] flagged good example: {ex!r}")
    for text in HARMLESS:
        for scope in SCOPES:
            f, _ = check(to_text(text), scope, rules)
            blocks = [x["rule"] for x in f if x["severity"] == "block"]
            if blocks:
                fails.append(f"harmless text BLOCKED [{scope}] by {blocks}: {text!r}")
    return rules, fails


def extraction(rules):
    fails = []
    cases = [
        ('<img alt="Boost your immune system">', "health-claim-hard"),
        ('<meta name="description" content="Detox drink">', "health-claim-hard"),
        ("{{ 'Boost your immune system' | t }}", "health-claim-hard"),
        ("{% assign h = 'Detox in a bottle' %}", "health-claim-hard"),
        ("blood <strong>sugar</strong> levels", "health-claim-body"),
        ("Good for your<br>body", "health-claim-body"),
        ("good for your\nbody", "health-claim-body"),
        ("<p>I <3 jamu, it will boost your immune system.</p>", "health-claim-hard"),
        ('{"text": "Jamu \\u2014 tradition"}', "dash"),
        ("Diëtist approved", "expert-endorsement"),
        ('/* auto-generated */\n{"sections": {"a": {"heading": "Jamu \\u2014 tradition"}}}', "dash"),
    ]
    for src, rid in cases:
        f, _ = check(to_text(src), "social", rules)
        if not any(x["rule"] == rid for x in f):
            fails.append(f"extraction missed {rid} in {src!r}")
    if any(x["rule"] == "health-claim-hard" for x in check(to_text("[great](https://x.com/boost-immune)"), "social", rules)[0]):
        fails.append("URL slug was checked as copy")
    if check(to_text("{% schema %}{\"name\": \"Transform\"}{% endschema %}<p>Hi</p>"), "website", rules)[0]:
        fails.append("{% schema %} JSON was checked as copy")
    # relax: body claim on website with a research link on the same line drops to warn
    f, _ = check(to_text('<p>Traditionally drunk for digestion <a href="https://pubmed.example">study</a></p>'), "website", rules)
    if any(x["severity"] == "block" for x in f if x["rule"] == "health-claim-body"):
        fails.append("relax: linked website claim still blocked")
    f, _ = check(to_text("<p>Traditionally drunk for digestion</p>"), "website", rules)
    if not any(x["severity"] == "block" for x in f if x["rule"] == "health-claim-body"):
        fails.append("relax: unlinked website claim not blocked")
    for bad in ([{"id": "x", "pattern": "a", "severity": {"default": "blok"}}],
                [{"id": "x", "pattern": "a", "severity": {"webiste": "warn"}}],
                [{"id": "x", "type": "nope"}]):
        try:
            validate(bad)
            fails.append(f"validate accepted bad rule {bad}")
        except RulesError:
            pass
    return fails


def cli():
    fails = []
    py = [sys.executable, "-I", os.path.join(HERE, "check.py")]

    def run(args, stdin=""):
        p = subprocess.run(py + args, input=stdin.encode(), capture_output=True)
        return p.returncode, p.stdout.decode() + p.stderr.decode()

    rc, _ = run(["--scope", "social", "-"], "")
    if rc != 2:
        fails.append(f"empty input exit {rc}, expected 2")
    rc, _ = run(["--scope", "social", "/nonexistent/file.txt"])
    if rc != 2:
        fails.append(f"missing file exit {rc}, expected 2")
    rc, out = run(["--scope", "social", "--allow", "health-claim-hard", "-"], "Detox in a bottle")
    if "ALLOWED: health-claim-hard" not in out:
        fails.append("--allow left no trace in the output")
    rc, out = run(["--scope", "social", "-"], "Boost je dag")
    if rc != 1 or "sha=" not in out:
        fails.append(f"block exit {rc} or missing sha")
    rc, out = run(["--scope", "social", "-"], "Bali mornings")
    if rc != 0 or not out.startswith("CHECK"):
        fails.append("warnings did not produce a CHECK verdict")
    with tempfile.NamedTemporaryFile("wb", suffix=".txt", delete=False) as t:
        t.write(b"\xff\xfe\x00bad")
    rc, _ = run(["--scope", "social", t.name])
    os.unlink(t.name)
    if rc != 2:
        fails.append(f"non-UTF-8 file exit {rc}, expected 2")
    return fails


def main():
    try:
        rules, fails = unit()
    except RulesError as e:
        print(f"FAIL rules.json: {e}")
        return 1
    fails += extraction(rules)
    fails += cli()
    n = sum(len(r.get("bad", [])) + len(r.get("good", [])) for r in rules)
    if fails:
        print(f"FAIL  {len(fails)} problem(s)")
        for f in fails:
            print("  " + f)
        return 1
    print(f"PASS  {len(rules)} rules, {n} examples, {len(HARMLESS)} harmless texts, input and exit-code tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
