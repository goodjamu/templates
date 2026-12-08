# Good Jamu verification kit

Built 8 Dec 2026 from Nate Herk's "5 new rules of building with AI". Every piece of
Good Jamu work goes through this before Milad sees it.

| File | Rule | What it does |
|---|---|---|
| `check.py` + `rules.json` | 1, 5 | Automatic brand and claims check. PASS, CHECK or BLOCKED. |
| `test_rules.py` | 5 | Proves every rule still catches its bad examples and lets its good ones pass. |
| `reviewer-prompt.md` | 3 | Prompt for a fresh reviewer that never saw the draft. |
| `one-way-doors.md` | 4 | What always needs Milad's yes. |

## Daily use

```
V=/mnt/project-files/verification
PYTHONDONTWRITEBYTECODE=1 python3 -I $V/check.py --scope social caption.txt      # social | ads | email | website | blog
echo "text" | PYTHONDONTWRITEBYTECODE=1 python3 -I $V/check.py --scope email -
PYTHONDONTWRITEBYTECODE=1 python3 -I $V/check.py --scope blog --allow java-bali-story anna-story.html
```

Verdicts: **PASS** (clean), **CHECK** (warnings: clear each one in the handoff, one
line each; CHECK is not green), **BLOCKED** (does not go to Milad). Exit code 2 is an
error (missing file, empty text, broken rules.json), never a pass.
`--allow <rule>` suppresses a rule but still lists its hits as ALLOWED; give the reason
in the handoff. Every verdict carries `sha=`: quote it in the handoff and in any
one-way-door question, so the approved text is provably the checked text.

What it reads: .txt, .md, HTML (incl. alt, title, aria-label and meta descriptions),
Liquid (quoted strings), Shopify JSON templates. Links become a `[link]` marker: a
body claim on website/blog drops from BLOCK to WARN only when the same line links to
the research. Line numbers refer to the extracted text, which for HTML can differ
slightly from the source file.

What it can't see: text inside images or Figma frames, and what Postiz or Klaviyo will
actually send. For those, paste the final text from the tool itself, not the draft.

## Definition of done (rule 1, proof per output)

- **Caption / carousel / email:** checker PASS + reviewer verdict SHIP + the Figma visual or rendered preview attached.
- **Website change:** checker PASS on the changed copy + screenshots of the changed page on mobile (390 px) and desktop from the copy-theme preview link + every link and button on that page clicked + the preview link in the report.
- **Report or numbers:** every figure traced back to its source (Sandcastles, Shopify, Notion) in the report.

## When Milad corrects something (rule 5)

1. Add or extend a rule in `rules.json` with at least one `bad` example (his
   correction) and one `good` example (the fixed version).
2. Run `python3 -I test_rules.py`. It must say PASS. It also runs a corpus of
   harmless everyday text (order emails, privacy footer) that must never BLOCK;
   add to that corpus whenever a false alarm shows up.
3. Mention the new rule id in the reply.

Adding or tightening a rule is fine without asking. Removing one, lowering a
severity or widening an exception needs Milad's yes.

Names that must never appear (the production partner, people without consent) go in
`private-terms.json` next to check.py, same format as rules.json. That file is never
committed to git; check.py loads it when present.

## Known open points

- `resilience`: banned in voice.md, but Milad chose it for the English website
  (29 Nov). The checker blocks it outside the website and warns on it there.
- Albert Heijn: facts.md (24 Aug snapshot) still lists it as the biggest stockist;
  the website work says Good Jamu is no longer there. The checker treats it as gone.
- Turmeric Soda shows 18 kcal on one live page and 17 kcal on another. Needs the label.
- Rules carry `review_by: 2027-03-01`: re-check hard-coded facts (stockists, figures)
  against Notion by then.

## History

- 8 Dec 2026 v1 (27 rules). Same day v2 after a self-check and an independent review
  by Fable 5.2: HTML/Liquid extraction rewritten, matching across line breaks,
  error exit codes, ALLOWED trace, sha, CHECK verdict, 37 rules, 210 examples,
  harmless-text corpus, partner name moved out of the repo.

## Hard enforcement (Claude Code hook)

`hooks/one_way_door_guard.py` is a Claude Code PreToolUse hook. On every MCP tool call:
- Publishable text (Postiz posts, Shopify mutations and articles, Klaviyo templates and
  messages) goes through `check.py` first. BLOCKED means the call is refused and Claude
  gets the findings back.
- One-way doors (see `one-way-doors.md`: publish, schedule, send, delete, live-theme
  edits, store changes, subscribers, money, sharing, routines) always show Milad a
  confirmation prompt, even in auto mode. The prompt names the action and the sha.
- Edits on the copy theme, reads and drafts pass through untouched.
- If the guard fails it asks (fails closed). Every decision is logged in
  `~/.claude/good-jamu-guard.log`.

Tests: `python3 -I hooks/test_guard.py`.

Install on the Mac (once):
1. `git clone -b claude/project-thread-3tp893 https://github.com/goodjamu/templates ~/good-jamu-verification`
2. Copy `private-terms.json` from the project folder into
   `~/good-jamu-verification/verification/` (it is not in git).
3. Merge `hooks/settings-snippet.json` into `~/.claude/settings.json` (user level, so it
   covers every project), keeping any hooks already there.
4. Run both test files, then restart Claude Code and check `/hooks` lists the guard.
5. Update later with `git -C ~/good-jamu-verification pull`.

Limits: it guards Claude Code on that Mac only. Claude in the browser, the desktop
chat and project threads still rely on the skill and the project instructions.
