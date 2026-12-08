#!/usr/bin/env python3
"""Good Jamu brand and claims checker.

Usage:
  python3 -I check.py --scope social caption.txt
  echo "text" | python3 -I check.py --scope website -
  python3 -I check.py --scope blog --allow java-bali-story page.html
  python3 -I check.py --scope email --json draft.md

Scopes: social, ads, email, website, blog.
Verdicts: PASS (clean), CHECK (warnings a person must clear), BLOCKED.
Exit code: 0 = PASS or CHECK, 1 = BLOCKED, 2 = error (missing file, empty text,
bad rules.json, unknown rule id). An error never looks like a pass.

The verdict line carries a hash of the checked text. Put it in the handoff, so
the text Milad approves is provably the text that was checked.

Rules live in rules.json next to this file. Optional private-terms.json (same
folder, never committed) adds names that must never appear (e.g. partners).
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import unicodedata
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
SCOPES = ["social", "ads", "email", "website", "blog"]
SEVERITIES = {"block", "warn"}
TYPES = {"regex", "first_lines_emoji", "first_line_question"}
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⌀-⏿⬀-⯿️]"
)
LINK_MARK = " [link] "
BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
              "tr", "td", "section", "article", "blockquote", "header", "footer"}
TEXT_ATTRS = {"alt", "title", "aria-label", "placeholder"}


class RulesError(Exception):
    pass


# ---------------------------------------------------------------- rules

def load_rules(path=None):
    path = path or os.path.join(HERE, "rules.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            rules = json.load(f)["rules"]
    except (OSError, ValueError, KeyError) as e:
        raise RulesError(f"cannot read {path}: {e}")
    private = os.path.join(HERE, "private-terms.json")
    if path == os.path.join(HERE, "rules.json") and os.path.exists(private):
        try:
            with open(private, encoding="utf-8-sig") as f:
                rules += json.load(f)["rules"]
        except (OSError, ValueError, KeyError) as e:
            raise RulesError(f"cannot read {private}: {e}")
    validate(rules)
    return rules


def validate(rules):
    seen = set()
    for r in rules:
        rid = r.get("id")
        if not rid or rid in seen:
            raise RulesError(f"missing or duplicate rule id: {rid!r}")
        seen.add(rid)
        kind = r.get("type", "regex")
        if kind not in TYPES:
            raise RulesError(f"{rid}: unknown type {kind!r}")
        sev = r.get("severity", {"default": "block"})
        for k, v in sev.items():
            if k != "default" and k not in SCOPES:
                raise RulesError(f"{rid}: unknown scope in severity: {k!r}")
            if v not in SEVERITIES:
                raise RulesError(f"{rid}: unknown severity {v!r}")
        for s in r.get("scopes", []):
            if s not in SCOPES:
                raise RulesError(f"{rid}: unknown scope {s!r}")
        relax = r.get("relax")
        if relax:
            for s in relax.get("scopes", []):
                if s not in SCOPES:
                    raise RulesError(f"{rid}: unknown scope in relax: {s!r}")
        if kind == "regex":
            try:
                re.compile(r["pattern"])
            except (KeyError, re.error) as e:
                raise RulesError(f"{rid}: bad pattern: {e}")


# ---------------------------------------------------------------- text extraction

class _Extractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
            return
        if tag in BLOCK_TAGS:
            self.out.append("\n")
        a = dict(attrs)
        for k in TEXT_ATTRS:
            if a.get(k):
                self.out.append(f"\n{a[k]}\n")
        if tag == "meta" and a.get("content") and (a.get("name") or a.get("property")):
            self.out.append(f"\n{a['content']}\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if tag == "a":
            self.out.append(LINK_MARK)
        if tag in BLOCK_TAGS:
            self.out.append("\n")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def _liquid_strings(m):
    inner = m.group(0)
    quoted = re.findall(r"'([^']*)'|\"([^\"]*)\"", inner)
    return " " + " ".join(a or b for a, b in quoted) + " "


def to_text(raw):
    """Plain text from md/txt/html/liquid/json input. Links become a [link] marker."""
    raw = raw.lstrip("﻿")
    raw = re.sub(r"^\s*/\*.*?\*/", "", raw, flags=re.S)  # Shopify JSON templates start with a comment
    s = raw.lstrip()
    if s[:1] in "{[":
        try:
            data = json.loads(raw)
            out = []

            def walk(x):
                if isinstance(x, str):
                    out.append(x)
                elif isinstance(x, dict):
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)

            walk(data)
            raw = "\n".join(out)
        except ValueError:
            pass
    # Liquid: drop schema/comment blocks, keep quoted strings from tags.
    raw = re.sub(r"(?is)\{%-?\s*(schema|comment)\s*-?%\}.*?\{%-?\s*end\1\s*-?%\}", " ", raw)
    raw = re.sub(r"(?s)\{%.*?%\}|\{\{.*?\}\}", _liquid_strings, raw)
    # Markdown links: keep the text, mark the link, drop the URL.
    raw = re.sub(r"\[([^\]]*)\]\((https?://[^)\s]+)\)", lambda m: m.group(1) + LINK_MARK, raw)
    if re.search(r"<[a-zA-Z!/][^>]*>", raw):
        p = _Extractor()
        p.feed(raw)
        p.close()
        raw = "".join(p.out)
    raw = html.unescape(raw)
    raw = re.sub(r"https?://\S+", LINK_MARK, raw)
    raw = unicodedata.normalize("NFC", raw)
    return raw


def _flatten(text):
    """Collapse whitespace (incl. newlines) to single spaces, keeping a map from
    each character back to its line, so patterns match across line breaks."""
    flat, lines, line, prev_space = [], [], 1, False
    for ch in text:
        if ch.isspace():
            if not prev_space:
                flat.append(" ")
                lines.append(line)
            prev_space = True
            if ch == "\n":
                line += 1
        else:
            flat.append(ch)
            lines.append(line)
            prev_space = False
    return "".join(flat), lines


# ---------------------------------------------------------------- checking

def severity_for(rule, scope):
    sev = rule.get("severity", {"default": "block"})
    return sev.get(scope, sev.get("default", "block"))


def check(text, scope, rules=None, allow=()):
    """Return (findings, suppressed). Suppressed = hits of --allow'ed rules."""
    rules = rules if rules is not None else load_rules()
    findings, suppressed = [], []
    flat, linemap = _flatten(text)
    src_lines = text.splitlines() or [text]
    nonempty = [l for l in src_lines if l.strip()]
    for rule in rules:
        if "scopes" in rule and scope not in rule["scopes"]:
            continue
        sev = severity_for(rule, scope)
        target = suppressed if rule["id"] in allow else findings
        kind = rule.get("type", "regex")
        if kind == "regex":
            flags = 0 if rule.get("case_sensitive") else re.IGNORECASE
            rx = re.compile(rule["pattern"], flags)
            relax = rule.get("relax")
            for m in rx.finditer(flat):
                n = linemap[m.start()] if linemap else 1
                ctx = src_lines[n - 1] if n - 1 < len(src_lines) else ""
                s = sev
                if relax and scope in relax.get("scopes", []) and re.search(relax["if_line_matches"], ctx):
                    s = relax.get("to", "warn")
                target.append(_f(rule, s, n, ctx, m.group(0)))
        elif kind == "first_lines_emoji":
            for n, line in enumerate(nonempty[: rule.get("lines", 3)], 1):
                m = EMOJI.search(line)
                if m:
                    target.append(_f(rule, sev, n, line, m.group(0)))
        elif kind == "first_line_question":
            first = nonempty[0] if nonempty else ""
            stripped = re.sub(r"[\s\"'“”‘’)\]]+$", "", EMOJI.sub("", first))
            if stripped.endswith("?"):
                target.append(_f(rule, sev, 1, first, first.strip()))
    return findings, suppressed


def _f(rule, sev, n, line, hit):
    return {
        "rule": rule["id"],
        "severity": sev,
        "line": n,
        "match": hit,
        "context": line.strip()[:160],
        "message": rule["message"],
        "fix": rule.get("fix", ""),
    }


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def report(findings, suppressed, scope, name, text):
    blocks = [f for f in findings if f["severity"] == "block"]
    warns = [f for f in findings if f["severity"] != "block"]
    verdict = "BLOCKED" if blocks else ("CHECK" if warns else "PASS")
    out = [f"{verdict}  {name}  scope={scope}  blocks={len(blocks)} warnings={len(warns)}  sha={digest(text)}"]
    for f in blocks + warns:
        out.append(
            f"  [{f['severity'].upper()}] {f['rule']} line {f['line']}: \"{f['match']}\"\n"
            f"      in: {f['context']}\n      why: {f['message']}\n      fix: {f['fix']}"
        )
    by_rule = {}
    for f in suppressed:
        by_rule.setdefault(f["rule"], []).append(f)
    for rid, hits in by_rule.items():
        out.append(f"  ALLOWED: {rid} ({len(hits)} hit(s) suppressed, give the reason in the handoff)")
        for f in hits:
            out.append(f"      line {f['line']}: \"{f['match']}\" in: {f['context']}")
    if verdict == "CHECK":
        out.append("  CHECK is not green: clear every warning in the handoff, one line each.")
    return verdict, "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", help="files to check, or - for stdin")
    ap.add_argument("--scope", required=True, choices=SCOPES)
    ap.add_argument("--allow", action="append", default=[], help="rule id to suppress (still listed; say why in the handoff)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        rules = load_rules()
    except RulesError as e:
        print(f"ERROR rules: {e}", file=sys.stderr)
        return 2
    known = {r["id"] for r in rules}
    bad = [x for x in a.allow if x not in known]
    if bad:
        print(f"ERROR unknown rule id(s): {', '.join(bad)}", file=sys.stderr)
        return 2
    worst, results = 0, []
    for path in a.files:
        name = "stdin" if path == "-" else path
        try:
            if path == "-":
                raw = sys.stdin.buffer.read().decode("utf-8-sig")
            else:
                with open(path, encoding="utf-8-sig") as f:
                    raw = f.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"ERROR {name}: {e}", file=sys.stderr)
            return 2
        text = to_text(raw)
        if not text.strip():
            print(f"ERROR {name}: no text to check (empty, or only markup)", file=sys.stderr)
            return 2
        findings, suppressed = check(text, a.scope, rules, a.allow)
        verdict, out = report(findings, suppressed, a.scope, name, text)
        results.append({"file": path, "verdict": verdict, "sha": digest(text),
                        "findings": findings, "allowed": suppressed})
        if not a.json:
            print(out)
        if verdict == "BLOCKED":
            worst = 1
    if a.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return worst


if __name__ == "__main__":
    sys.exit(main())
