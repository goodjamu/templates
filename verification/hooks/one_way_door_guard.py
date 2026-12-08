#!/usr/bin/env python3
"""Good Jamu one-way-door guard: a Claude Code PreToolUse hook.

What it does, for every tool call that matches the hook's matcher:
1. If the call carries publishable text (a post, an article, an email template,
   a Shopify mutation), it runs check.py on that text. BLOCKED -> the call is
   refused and Claude gets the findings back.
2. If the call is a one-way door (publish, schedule, send, delete, live-theme
   edit, store change, money, sharing), Claude Code must ask Milad to confirm
   it on screen, even in auto mode. The reason shown names the action and the
   checker's sha, so Milad sees what exactly he approves.
3. Everything it decides is appended to ~/.claude/good-jamu-guard.log.

If the guard itself fails (missing checker, bad input) it fails closed: it asks.
Install: see verification/README.md, section "Hard enforcement".
"""
import datetime
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(os.path.dirname(HERE), "check.py")
LOG = os.path.expanduser("~/.claude/good-jamu-guard.log")
LIVE_THEME_ID = "211455181142"  # Shopify live theme on 29 Nov 2026

# (tool-name regex, label, checker scope or None). First match wins.
# Tool names look like mcp__<server>__<tool>; the server part differs per setup,
# so match on the tool part.
DOORS = [
    (r"Postiz.*__(integrationSchedulePostTool|triggerTool)$", "publish or schedule a social post", "social"),
    (r"Postiz.*__(deletePostTool|integrationConnectTool)$", "delete a post or (dis)connect an account", None),
    (r"__theme_publish$", "publish a Shopify theme (make it live)", None),
    (r"__shopify_publish_article$", "publish a blog article on goodjamu.com", "blog"),
    (r"__shopify_create_draft_article$", None, "blog"),  # draft: content check only
    (r"Shopify.*__graphql_mutation$", "change store data on goodjamu.com (products, prices, pages, translations, discounts...)", "website"),
    (r"Shopify.*__(bulk-update-product-status|upload_file|publish-digital-product)$", "change live store data", None),
    (r"Klaviyo.*__(send_campaign|schedule_campaign_message|update_campaign_message_schedule|create_template_preview_send_job)$", "send or schedule an email", None),
    (r"Klaviyo.*__(update_flow|update_flow_action|publish_form|unpublish_form|create_flow|delete_flow)$", "change a live flow or sign-up form", None),
    (r"Klaviyo.*__(add_profiles_to_list|bulk_import_profiles|create_event|bulk_create_events|subscribe_profile_to_marketing|unsubscribe_profile_from_marketing|bulk_suppress_profiles|bulk_unsuppress_profiles|merge_profiles|request_profile_deletion)$", "change subscribers (can trigger a live flow)", None),
    (r"Klaviyo.*__(create_coupon\w*|bulk_create_coupon_codes|update_coupon\w*|update_review|create_sending_domain\w*|delete_\w+|create_text_messaging\w*|create_push_token)$", "Klaviyo money, review, domain, SMS or delete action", None),
    (r"Klaviyo.*__(update_email_template|create_email_template|create_or_update_dnd_email_template|create_or_update_universal_content|update_campaign_message|create_campaign_message|assign_template_to_campaign_variation)$", None, "email"),
    (r"Gmail.*__(send_message|reply|forward|trash_\w+|mark_\w+_spam)$", "send, reply, forward or trash email", None),
    (r"Slack.*__(slack_send_message|slack_schedule_message)$", "post in Slack", None),
    (r"Google_Drive.*__(share_file|trash_file)$", "share or trash a Drive file", None),
    (r"Google_Calendar.*__(create_event|update_event|delete_event)$", "change a calendar event (guests get emails)", None),
    (r"Notion.*__(notion-delete-pages|notion-delete-databases)$", "delete in Notion", None),
    (r"Canva.*__publish-brand-template$", "publish a Canva brand template", None),
    (r"Channeldock.*__(create_shipping_label|manage_orders|manage_shipments|manage_sales_invoices)$", "orders, shipping or invoices", None),
    (r"__(create_trigger|update_trigger|delete_trigger|fire_trigger)$", "create, change or run a scheduled routine", None),
]
# theme_commit is a one-way door only on the live theme.
THEME_COMMIT = r"__theme_commit$"


def strings(x, out):
    if isinstance(x, str):
        out.append(x)
    elif isinstance(x, dict):
        for v in x.values():
            strings(v, out)
    elif isinstance(x, list):
        for v in x:
            strings(v, out)
    return out


def log(entry):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def decide(decision, reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}))
    return 0


def run_check(text, scope):
    p = subprocess.run([sys.executable, "-I", CHECK, "--scope", scope, "-"],
                       input=text.encode("utf-8"), capture_output=True, timeout=30,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")


def main():
    try:
        event = json.load(sys.stdin)
        tool = event.get("tool_name", "")
        tool_input = event.get("tool_input", {}) or {}
    except (ValueError, AttributeError):
        return decide("ask", "Good Jamu guard could not read this tool call, so it needs your OK.")

    label, scope = None, None
    for rx, lab, sc in DOORS:
        if re.search(rx, tool):
            label, scope = lab, sc
            break
    else:
        if re.search(THEME_COMMIT, tool) and LIVE_THEME_ID in json.dumps(tool_input):
            label = "edit the LIVE Shopify theme"
        else:
            return 0  # not ours: no opinion

    sha, verdict = "", "not checked"
    if scope:
        text = "\n".join(s for s in strings(tool_input, []) if not re.fullmatch(r"[\w:/.\-]{1,80}", s))
        if text.strip():
            try:
                rc, out = run_check(text, scope)
            except (OSError, subprocess.SubprocessError) as e:
                log({"t": datetime.datetime.now().isoformat(), "tool": tool, "decision": "ask", "why": f"checker failed: {e}"})
                return decide("ask", f"Good Jamu guard: checker could not run ({e}). Needs your OK to {label or 'continue'}.")
            m = re.search(r"sha=(\w+)", out)
            sha = m.group(1) if m else ""
            verdict = out.split()[0] if out.strip() else "error"
            if rc == 1:
                log({"t": datetime.datetime.now().isoformat(), "tool": tool, "decision": "deny", "sha": sha, "verdict": verdict})
                print(f"Good Jamu checker BLOCKED this text (scope {scope}). Fix it, re-run check.py, then try again.\n{out}", file=sys.stderr)
                return 2
            if rc == 2:
                log({"t": datetime.datetime.now().isoformat(), "tool": tool, "decision": "ask", "verdict": "error"})
                return decide("ask", f"Good Jamu guard: checker error, needs your OK.\n{out[:500]}")

    entry = {"t": datetime.datetime.now().isoformat(), "tool": tool, "sha": sha, "verdict": verdict}
    if label:
        entry["decision"] = "ask"
        log(entry)
        return decide("ask", f"One-way door: {label}. Checker: {verdict}{' sha=' + sha if sha else ''}. Approve only if Milad said yes to exactly this.")
    entry["decision"] = "allow-checked"
    log(entry)
    return 0  # content check passed, no door: normal permission flow


if __name__ == "__main__":
    sys.exit(main())
