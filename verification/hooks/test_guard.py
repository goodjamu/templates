#!/usr/bin/env python3
"""Tests for one_way_door_guard.py. Run: python3 -I test_guard.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "one_way_door_guard.py")

CASES = [
    # (name, tool_name, tool_input, expected: "ask" | "deny" | "none")
    ("clean post asks", "mcp__claude_ai_Postiz__integrationSchedulePostTool",
     {"posts": [{"value": "In Indonesia jamu is what coffee is here."}]}, "ask"),
    ("claim post denied", "mcp__claude_ai_Postiz__integrationSchedulePostTool",
     {"posts": [{"value": "Boost your immune system this winter"}]}, "deny"),
    ("theme publish asks", "mcp__claude_ai_Shopify__theme_publish", {"themeId": "1"}, "ask"),
    ("copy-theme commit free", "mcp__claude_ai_Shopify__theme_commit",
     {"themeId": "gid://shopify/OnlineStoreTheme/213064646998"}, "none"),
    ("live-theme commit asks", "mcp__claude_ai_Shopify__theme_commit",
     {"themeId": "gid://shopify/OnlineStoreTheme/211455181142"}, "ask"),
    ("store mutation with claim denied", "mcp__Shopify__graphql_mutation",
     {"query": "mutation x { productUpdate }", "variables": {"d": "gewone frisdrank zit rond de 10 g"}}, "deny"),
    ("clean store mutation asks", "mcp__Shopify__graphql_mutation",
     {"query": "mutation x { productUpdate }", "variables": {"d": "Biologisch en vegan."}}, "ask"),
    ("email template claim denied", "mcp__Klaviyo__update_email_template",
     {"id": "Xy12", "html": "<p>Detox na de feestdagen</p>"}, "deny"),
    ("clean email template free", "mcp__Klaviyo__update_email_template",
     {"id": "Xy12", "html": "<p>Dank je wel voor je bestelling.</p>"}, "none"),
    ("campaign send asks", "mcp__Klaviyo__send_campaign", {"id": "01HABC"}, "ask"),
    ("gmail send asks", "mcp__claude_ai_Gmail__send_message", {"to": "x"}, "ask"),
    ("blog plugin publish asks", "mcp__plugin_shopify-blog-publisher_shopify__shopify_publish_article",
     {"id": "1", "body": "Anna's story"}, "ask"),
    ("read tool ignored", "mcp__Shopify__graphql_query", {"query": "{ shop { name } }"}, "none"),
    ("non-mcp ignored", "Read", {"file_path": "/x"}, "none"),
]


def run(payload, home):
    p = subprocess.run([sys.executable, "-I", GUARD], input=payload.encode(), capture_output=True,
                       env={**os.environ, "HOME": home, "PYTHONDONTWRITEBYTECODE": "1"})
    if p.returncode == 2:
        return "deny"
    if p.returncode == 0 and p.stdout.strip():
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"]
    return "none" if p.returncode == 0 else f"exit{p.returncode}"


def main():
    fails = []
    with tempfile.TemporaryDirectory() as home:
        for name, tool, inp, want in CASES:
            got = run(json.dumps({"tool_name": tool, "tool_input": inp}), home)
            if got != want:
                fails.append(f"{name}: got {got}, want {want}")
        if run("not json", home) != "ask":
            fails.append("unreadable input should fail closed (ask)")
        if not os.path.exists(os.path.join(home, ".claude", "good-jamu-guard.log")):
            fails.append("no log written")
    if fails:
        print("FAIL")
        for f in fails:
            print("  " + f)
        return 1
    print(f"PASS  {len(CASES) + 1} guard cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
