import hashlib
import html
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_LPX = ROOT / "X-AdBlock-Web.lpx"
APP_LPX = ROOT / "X-AdBlock-App.lpx"
SCRIPT_JS = ROOT / "scripts" / "x-adblock.js"
ICON_PNG = ROOT / "assets" / "x-icon.png"

RAW_BASE = "https://raw.githubusercontent.com/nnkk000023/X-loon/main"
EXPECTED_ICON_URL = f"{RAW_BASE}/assets/x-icon.png"
EXPECTED_SCRIPT_URL = f"{RAW_BASE}/scripts/x-adblock.js"
EXPECTED_WEB_URL = f"{RAW_BASE}/X-AdBlock-Web.lpx"
EXPECTED_APP_URL = f"{RAW_BASE}/X-AdBlock-App.lpx"

BUILTIN_VARS = {
    "url",
    "request.method",
    "response.status",
}
HEADER_VAR_RE = re.compile(r"^(?:request|response)\.header\['[^']+'\]$")
VALID_WITH_KEYS = {
    "enable",
    "tag",
    "img_url",
    "timeout",
    "debug",
    "requires_body",
    "binary_body_mode",
}
VALID_RULE_POLICIES = {
    "DIRECT",
    "PROXY",
    "REJECT",
    "REJECT-TINYGIF",
    "REJECT-200",
    "REJECT-NO-DROP",
    "REJECT-DROP",
    "REJECT-DICT",
    "REJECT-ARRAY",
    "REJECT-IMG",
    "REJECT-VIDEO",
}


def find_msedge() -> Path:
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError("Could not locate msedge.exe for JS verification")


def parse_lpx(path: Path):
    text = path.read_text(encoding="utf-8")
    headers = {}
    sections = {}
    current_section = None

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#!"):
            if "=" not in line:
                raise AssertionError(f"{path.name}:{line_no}: Invalid metadata header: {line}")
            k, v = line[2:].split("=", 1)
            headers[k.strip()] = v.strip()
            continue
        if line.startswith("#") or line.startswith("//") or line.startswith(";"):
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            current_section = m.group(1).strip()
            sections.setdefault(current_section, [])
            continue
        if current_section is None:
            raise AssertionError(f"{path.name}:{line_no}: Content outside section: {line}")
        sections[current_section].append((line_no, line))

    return headers, sections


def extract_regex_literals(expr: str):
    """Extract JS /pattern/flags literals from a condition expression outside quotes."""
    results = []
    i = 0
    n = len(expr)
    in_dq = False
    in_sq = False
    while i < n:
        ch = expr[i]
        if in_dq:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_dq = False
            i += 1
            continue
        if in_sq:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "'":
                in_sq = False
            i += 1
            continue
        if ch == '"':
            in_dq = True
            i += 1
            continue
        if ch == "'":
            in_sq = True
            i += 1
            continue
        if ch == "/":
            # Heuristic: check preceded by ~= or whitespace/paren
            j = i + 1
            escaped = False
            while j < n:
                c = expr[j]
                if escaped:
                    escaped = False
                    j += 1
                    continue
                if c == "\\":
                    escaped = True
                    j += 1
                    continue
                if c == "/":
                    break
                j += 1
            if j >= n:
                raise AssertionError(f"Unterminated regex literal in: {expr}")
            pattern = expr[i + 1 : j]
            k = j + 1
            while k < n and expr[k].isalpha():
                k += 1
            flags = expr[j + 1 : k]
            results.append((pattern, flags))
            i = k
            continue
        i += 1
    return results


def js_regex_to_python(pattern: str, flags: str):
    py_flags = 0
    for f in flags:
        if f == "i":
            py_flags |= re.IGNORECASE
        elif f == "m":
            py_flags |= re.MULTILINE
        elif f == "s":
            py_flags |= re.DOTALL
        else:
            raise AssertionError(f"Unsupported Loon regex flag '{f}' in /{pattern}/{flags}")
    return re.compile(pattern, py_flags)


def validate_icon():
    if not ICON_PNG.exists():
        raise AssertionError(f"Missing icon file: {ICON_PNG}")
    raw = ICON_PNG.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise AssertionError(f"Invalid PNG header in {ICON_PNG}")
    width, height = struct.unpack(">II", raw[16:24])
    if (width, height) != (256, 256):
        raise AssertionError(f"Expected 256x256 icon, got {width}x{height}")


def validate_lpx(path: Path, is_app: bool):
    headers, sections = parse_lpx(path)

    for req_hdr in ("name", "desc", "author", "homepage", "icon", "source", "system", "loon_version", "date", "type"):
        if not headers.get(req_hdr):
            raise AssertionError(f"{path.name}: Missing required header #!{req_hdr}")

    expected_name = "X去广告 (全量版)" if is_app else "X去广告"
    if headers["name"] != expected_name:
        raise AssertionError(f"{path.name}: Expected #!name = {expected_name}, got {headers['name']}")
    if headers["icon"] != EXPECTED_ICON_URL:
        raise AssertionError(f"{path.name}: Expected #!icon = {EXPECTED_ICON_URL}, got {headers['icon']}")
    raw_url = EXPECTED_APP_URL if is_app else EXPECTED_WEB_URL
    expected_sha256 = hashlib.sha256(raw_url.encode("utf-8")).hexdigest()
    if headers["source"] != expected_sha256:
        raise AssertionError(f"{path.name}: Expected #!source = {expected_sha256}, got {headers['source']}")
    if headers["loon_version"] != "3.5.1(983)":
        raise AssertionError(f"{path.name}: Expected #!loon_version = 3.5.1(983), got {headers['loon_version']}")
    if headers["type"] != "normal":
        raise AssertionError(f"{path.name}: Expected #!type = normal, got {headers['type']}")

    for sec in ("Argument", "Rule", "Rewrite", "Script", "Mitm"):
        if sec not in sections or not sections[sec]:
            raise AssertionError(f"{path.name}: Missing or empty [{sec}] section")

    # 1. Validate [Argument]
    declared_args = {}
    for line_no, line in sections["Argument"]:
        if "=" not in line:
            raise AssertionError(f"{path.name}:{line_no}: Invalid Argument line: {line}")
        arg_name, rest = [x.strip() for x in line.split("=", 1)]
        parts = [p.strip() for p in rest.split(",")]
        if len(parts) < 3 or parts[0] != "switch" or parts[1] not in ("true", "false"):
            raise AssertionError(f"{path.name}:{line_no}: Expected boolean switch argument: {line}")
        if "type=boolean" not in parts:
            raise AssertionError(f"{path.name}:{line_no}: Missing type=boolean in: {line}")
        declared_args[arg_name] = parts[1]

    # 2. Validate [Rule]
    for line_no, line in sections["Rule"]:
        cols = [c.strip() for c in line.split(",")]
        if len(cols) < 3 or cols[2].upper() not in VALID_RULE_POLICIES:
            raise AssertionError(f"{path.name}:{line_no}: Invalid plugin rule/policy: {line}")

    # 3. Validate [Rewrite] v2
    rewrite_url_regexes = []
    for line_no, line in sections["Rewrite"]:
        m = re.match(r"^(request|response)\s+if\s+(.+?)\s+then\s+(.+)$", line)
        if not m:
            raise AssertionError(f"{path.name}:{line_no}: Invalid Rewrite v2 syntax: {line}")
        phase, cond, action = m.groups()
        if phase != "request":
            raise AssertionError(f"{path.name}:{line_no}: Expected request phase for reject_dict")
        if not re.match(r"^reject_dict\((\d+)\)$", action):
            raise AssertionError(f"{path.name}:{line_no}: Expected reject_dict(<status>) action, got: {action}")
        status_code = int(re.match(r"^reject_dict\((\d+)\)$", action).group(1))
        if not (100 <= status_code <= 599):
            raise AssertionError(f"{path.name}:{line_no}: Invalid status code in reject_dict: {status_code}")

        # Verify variables
        for var in re.findall(r"\$\{([^}]+)\}", cond):
            if var not in BUILTIN_VARS and not HEADER_VAR_RE.match(var) and var not in declared_args:
                raise AssertionError(f"{path.name}:{line_no}: Undeclared variable ${{{var}}} in Rewrite")

        regexes = extract_regex_literals(cond)
        if not regexes:
            raise AssertionError(f"{path.name}:{line_no}: Missing URL regex in Rewrite")
        for pat, flg in regexes:
            rewrite_url_regexes.append((pat, flg, js_regex_to_python(pat, flg)))

    # 4. Validate [Script] v2
    script_url_regexes = []
    for line_no, line in sections["Script"]:
        m = re.match(
            r'^response\s+if\s+(.+?)\s+then\s+script\("([^"]+)",\s*\{((?:[^{}]|\$\{[^}]+\})+)\}\)\s+with\s+(.+)$',
            line,
        )
        if not m:
            raise AssertionError(f"{path.name}:{line_no}: Invalid Script v2 syntax: {line}")
        cond, script_path, obj_args_raw, with_raw = m.groups()
        if script_path != EXPECTED_SCRIPT_URL:
            raise AssertionError(f"{path.name}:{line_no}: Expected remote script URL {EXPECTED_SCRIPT_URL}, got {script_path}")

        # Check top-level URL Guard: ${url} ~= /.../ must be joined by && (not top-level ||)
        if "${url} ~=" not in cond:
            raise AssertionError(f"{path.name}:{line_no}: Missing Response URL Guard (${{url}} ~= ...)")
        if "||" in cond and not re.search(r"^\$\{url\}\s*~=\s*/.+?/[ims]*\s*&&", cond):
            raise AssertionError(f"{path.name}:{line_no}: URL Guard must be top-level necessary condition")

        # Check variables in condition
        for var in re.findall(r"\$\{([^}]+)\}", cond):
            if var not in BUILTIN_VARS and not HEADER_VAR_RE.match(var) and var not in declared_args:
                raise AssertionError(f"{path.name}:{line_no}: Undeclared variable ${{{var}}} in Script condition")

        # Extract URL regex specifically
        url_match = re.search(r"\$\{url\}\s*~=\s*/((?:\\.|[^/\\])+)/([ims]*)", cond)
        if not url_match:
            raise AssertionError(f"{path.name}:{line_no}: Failed to parse ${{url}} regex")
        script_url_regexes.append((url_match.group(1), url_match.group(2), js_regex_to_python(url_match.group(1), url_match.group(2))))

        for pat, flg in extract_regex_literals(cond):
            js_regex_to_python(pat, flg)

        # Validate object argument {${a}, ${b}, ...}
        obj_items = [x.strip() for x in obj_args_raw.split(",") if x.strip()]
        if not obj_items:
            raise AssertionError(f"{path.name}:{line_no}: Object argument cannot be empty")
        seen_obj_args = set()
        for item in obj_items:
            am = re.match(r"^\$\{([A-Za-z0-9_]+)\}$", item)
            if not am:
                raise AssertionError(f"{path.name}:{line_no}: Invalid object argument item: {item}")
            aname = am.group(1)
            if aname not in declared_args:
                raise AssertionError(f"{path.name}:{line_no}: Object argument ${{{aname}}} not in [Argument]")
            if aname in seen_obj_args:
                raise AssertionError(f"{path.name}:{line_no}: Duplicate object argument ${{{aname}}}")
            seen_obj_args.add(aname)

        # Validate with options
        with_pairs = [x.strip() for x in with_raw.split(",") if x.strip()]
        seen_with = set()
        for pair in with_pairs:
            if "=" not in pair:
                raise AssertionError(f"{path.name}:{line_no}: Invalid with option: {pair}")
            wk, wv = [x.strip() for x in pair.split("=", 1)]
            if wk not in VALID_WITH_KEYS:
                raise AssertionError(f"{path.name}:{line_no}: Invalid with key '{wk}' (must be lowercase snake_case)")
            if wk in seen_with:
                raise AssertionError(f"{path.name}:{line_no}: Duplicate with key '{wk}'")
            seen_with.add(wk)
            if wk == "requires_body" and wv != "true":
                raise AssertionError(f"{path.name}:{line_no}: requires_body must be literal true, got {wv}")
            if wk in ("enable", "debug"):
                vm = re.match(r"^\$\{([A-Za-z0-9_]+)\}$", wv)
                if vm and vm.group(1) not in declared_args:
                    raise AssertionError(f"{path.name}:{line_no}: Undeclared variable in with {wk}={wv}")
        if "requires_body" not in seen_with:
            raise AssertionError(f"{path.name}:{line_no}: Missing requires_body=true in Script with options")

    # 5. Validate [Mitm]
    mitm_hosts = []
    for line_no, line in sections["Mitm"]:
        if line.startswith("hostname"):
            _, rhs = line.split("=", 1)
            mitm_hosts.extend([h.strip() for h in rhs.split(",") if h.strip()])
    for web_host in ("x.com", "mobile.x.com", "twitter.com", "mobile.twitter.com"):
        if web_host not in mitm_hosts:
            raise AssertionError(f"{path.name}: Missing {web_host} in [Mitm]")

    if is_app:
        for app_host in ("api.x.com", "api.twitter.com"):
            if app_host not in mitm_hosts:
                raise AssertionError(f"{path.name}: App variant must include {app_host} in [Mitm]")
    else:
        for app_host in ("api.x.com", "api.twitter.com"):
            if app_host in mitm_hosts:
                raise AssertionError(f"{path.name}: Web-safe variant MUST NOT include {app_host} in [Mitm]")

    # 6. Validate sample URL matching
    web_script_urls = [
        "https://x.com/i/api/graphql/abc123/HomeTimeline?variables=%7B%7D",
        "https://mobile.x.com/i/api/graphql/xyz/TweetDetail?focalTweetId=1",
        "https://twitter.com/i/api/graphql/def/SearchTimeline",
        "https://x.com/i/api/graphql/ghi/ExplorePage",
        "https://x.com/i/api/graphql/jkl/ImmersiveMedia",
        "https://x.com/i/api/1.1/videos/tweet/config/123456.json",
        "https://x.com/i/api/2/timeline/home.json",
    ]
    app_script_urls = [
        "https://api.x.com/graphql/abc123/HomeTimeline?variables=%7B%7D",
        "https://api.twitter.com/graphql/xyz/TweetDetail",
        "https://api.x.com/1.1/videos/tweet/config/123456.json",
        "https://api.x.com/2/timeline/home.json",
    ]
    web_rewrite_urls = [
        "https://x.com/i/api/1.1/promoted_content/log.json",
        "https://x.com/i/api/1.1/jot/client_event.json",
        "https://mobile.twitter.com/i/api/1.1/jot/ces/p2?foo=1",
    ]
    app_rewrite_urls = [
        "https://api.x.com/1.1/promoted_content/log.json",
        "https://api.twitter.com/1.1/jot/client_event.json",
    ]
    never_match_urls = [
        "https://x.com/i/api/1.1/dm/user_updates.json",
        "https://x.com/i/api/1.1/live_pipeline/events",
        "https://x.com/i/api/2/badge_count/badge_count.json",
        "https://api.x.com/1.1/live_pipeline/events",
    ]

    for u in web_script_urls:
        if not any(rx.search(u) for _, _, rx in script_url_regexes):
            raise AssertionError(f"{path.name}: Script regex failed to match Web URL: {u}")
    for u in app_script_urls:
        matched = any(rx.search(u) for _, _, rx in script_url_regexes)
        if is_app and not matched:
            raise AssertionError(f"{path.name}: App Script regex failed to match App URL: {u}")
        if not is_app and matched:
            raise AssertionError(f"{path.name}: Web Script regex unexpectedly matched App URL: {u}")

    for u in web_rewrite_urls:
        if not any(rx.search(u) for _, _, rx in rewrite_url_regexes):
            raise AssertionError(f"{path.name}: Rewrite regex failed to match Web tracking URL: {u}")
    for u in app_rewrite_urls:
        matched = any(rx.search(u) for _, _, rx in rewrite_url_regexes)
        if is_app and not matched:
            raise AssertionError(f"{path.name}: App Rewrite regex failed to match App tracking URL: {u}")
        if not is_app and matched:
            raise AssertionError(f"{path.name}: Web Rewrite regex unexpectedly matched App tracking URL: {u}")

    for u in never_match_urls:
        if any(rx.search(u) for _, _, rx in script_url_regexes) or any(rx.search(u) for _, _, rx in rewrite_url_regexes):
            raise AssertionError(f"{path.name}: Protected URL should NOT be matched: {u}")

    return script_url_regexes + rewrite_url_regexes


def build_js_test_html(script_src: str, regex_pairs) -> str:
    regex_json = json.dumps([[p, f] for p, f in regex_pairs])
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>X-AdBlock Test Runner</title></head>
<body>
<pre id="test-output">PENDING</pre>
<script>
{script_src}
</script>
<script>
(function () {{
  function assert(cond, msg) {{
    if (!cond) throw new Error(msg || "Assertion failed");
  }}
  function assertEq(a, b, msg) {{
    if (a !== b) throw new Error((msg || "Expected equality") + ": got " + JSON.stringify(a) + ", expected " + JSON.stringify(b));
  }}

  var results = [];
  function test(name, fn) {{
    try {{
      fn();
      results.push({{ name: name, ok: true }});
    }} catch (e) {{
      results.push({{ name: name, ok: false, error: String(e && e.stack ? e.stack : e) }});
    }}
  }}

  var api = globalThis.__XAdBlock;
  assert(api && typeof api.processResponse === "function" && typeof api.parseArguments === "function", "Missing __XAdBlock export");

  test("JS RegExp Syntax Check", function () {{
    var pairs = {regex_json};
    for (var i = 0; i < pairs.length; i++) {{
      new RegExp(pairs[i][0], pairs[i][1]);
    }}
  }});

  test("1. HomeTimeline GraphQL", function () {{
    var payload = {{
      data: {{
        home: {{
          home_timeline_urt: {{
            instructions: [
              {{
                type: "TimelineAddEntries",
                entries: [
                  {{ entryId: "tweet-1001", content: {{ entryType: "TimelineTimelineItem", itemContent: {{ __typename: "TimelineTweet", tweet_results: {{ result: {{ rest_id: "1001" }} }} }} }} }},
                  {{ entryId: "promoted-tweet-999", content: {{ entryType: "TimelineTimelineItem", itemContent: {{ __typename: "TimelineTweet", promotedMetadata: {{ impressionId: "imp1" }}, tweet_results: {{ result: {{ rest_id: "999" }} }} }} }} }},
                  {{ entryId: "tweet-1002", content: {{ entryType: "TimelineTimelineItem", itemContent: {{ __typename: "TimelineTweet", tweet_results: {{ result: {{ rest_id: "1002", promotedMetadata: {{ impressionId: "imp2" }} }} }} }} }} }},
                  {{ entryId: "premium-upsell-1", content: {{ __typename: "TimelinePrompt", headerText: {{ text: "Subscribe to Premium" }} }} }},
                  {{ entryId: "messageprompt-2", content: {{ __typename: "TimelineMessagePrompt", clientEventInfo: {{ component: "security_notice" }}, headerText: {{ text: "Security alert" }} }} }},
                  {{ entryId: "who-to-follow-1", content: {{ __typename: "TimelineTimelineModule", items: [] }} }},
                  {{ entryId: "cursor-top-1", content: {{ entryType: "TimelineTimelineCursor", value: "TOP" }} }},
                  {{ entryId: "cursor-bottom-1", content: {{ __typename: "TimelineTimelineCursor", value: "BOTTOM" }} }}
                ]
              }}
            ]
          }}
        }}
      }}
    }};

    var outDefault = JSON.parse(api.processResponse("https://x.com/i/api/graphql/q1/HomeTimeline", JSON.stringify(payload), {{
      remove_promoted_tweets: true,
      remove_promoted_trends: true,
      remove_video_ads: true,
      remove_upsell: true,
      remove_recommendations: false,
      debug_log: false
    }}));
    var idsDefault = outDefault.data.home.home_timeline_urt.instructions[0].entries.map(function (e) {{ return e.entryId; }});
    assertEq(JSON.stringify(idsDefault), JSON.stringify(["tweet-1001", "messageprompt-2", "who-to-follow-1", "cursor-top-1", "cursor-bottom-1"]), "Default HomeTimeline filtering");

    var outNoRec = JSON.parse(api.processResponse("https://x.com/i/api/graphql/q1/HomeTimeline", JSON.stringify(payload), {{
      remove_promoted_tweets: true,
      remove_promoted_trends: true,
      remove_video_ads: true,
      remove_upsell: true,
      remove_recommendations: true,
      debug_log: false
    }}));
    var idsNoRec = outNoRec.data.home.home_timeline_urt.instructions[0].entries.map(function (e) {{ return e.entryId; }});
    assertEq(JSON.stringify(idsNoRec), JSON.stringify(["tweet-1001", "messageprompt-2", "cursor-top-1", "cursor-bottom-1"]), "HomeTimeline with remove_recommendations=true");
  }});

  test("2. TweetDetail GraphQL modules & replies", function () {{
    var payload = {{
      data: {{
        threaded_conversation_with_injections_v2: {{
          instructions: [
            {{
              type: "TimelineAddEntries",
              entries: [
                {{ entryId: "tweet-focal", content: {{ itemContent: {{ tweet_results: {{ result: {{ rest_id: "focal" }} }} }} }} }},
                {{
                  entryId: "conversationthread-1",
                  content: {{
                    __typename: "TimelineTimelineModule",
                    items: [
                      {{ entryId: "conversationthread-1-tweet-201", item: {{ itemContent: {{ tweet_results: {{ result: {{ rest_id: "201" }} }} }} }} }},
                      {{ entryId: "conversationthread-1-promoted-tweet-202", item: {{ itemContent: {{ promotedMetadata: {{ impressionId: "imp" }}, tweet_results: {{ result: {{ rest_id: "202" }} }} }} }} }}
                    ]
                  }}
                }},
                {{
                  entryId: "conversationthread-ad-only",
                  content: {{
                    __typename: "TimelineTimelineModule",
                    items: [
                      {{ entryId: "promoted-tweet-301", item: {{ itemContent: {{ promotedMetadata: {{ impressionId: "imp3" }} }} }} }}
                    ]
                  }}
                }},
                {{ entryId: "cursor-showmore-1", content: {{ __typename: "TimelineTimelineCursor", value: "NEXT" }} }}
              ]
            }}
          ]
        }}
      }}
    }};

    var out = JSON.parse(api.processResponse("https://x.com/i/api/graphql/q2/TweetDetail", JSON.stringify(payload), null));
    var entries = out.data.threaded_conversation_with_injections_v2.instructions[0].entries;
    assertEq(entries.length, 3, "All-promoted module should be dropped while keeping focal, thread-1, cursor");
    assertEq(entries[1].entryId, "conversationthread-1");
    assertEq(entries[1].content.items.length, 1);
    assertEq(entries[1].content.items[0].entryId, "conversationthread-1-tweet-201");
    assertEq(entries[2].entryId, "cursor-showmore-1");
  }});

  test("3. ExplorePage & SearchTimeline GraphQL", function () {{
    var payload = {{
      data: {{
        explore_page: {{
          body: {{
            initialTimeline: {{
              timeline: {{
                timeline: {{
                  instructions: [
                    {{
                      type: "TimelineAddEntries",
                      entries: [
                        {{ entryId: "trend-1", content: {{ itemContent: {{ __typename: "TimelineTrend", name: "#OrganicTrend" }} }} }},
                        {{ entryId: "promoted-trend-2", content: {{ itemContent: {{ __typename: "TimelineTrend", promotedMetadata: {{ advertiser_id: "1" }}, name: "#AdTrend" }} }} }},
                        {{ entryId: "hero-ad", content: {{ itemContent: {{ advertiser_results: {{ result: {{ rest_id: "adv1" }} }} }} }} }},
                        {{ entryId: "search-tweet-1", content: {{ itemContent: {{ __typename: "TimelineTweet", clientEventInfo: {{ component: "promoted_tweet" }} }} }} }}
                      ]
                    }}
                  ]
                }}
              }}
            }}
          }}
        }}
      }}
    }};

    var out = JSON.parse(api.processResponse("https://x.com/i/api/graphql/q3/ExplorePage", JSON.stringify(payload), null));
    var entries = out.data.explore_page.body.initialTimeline.timeline.timeline.instructions[0].entries;
    assertEq(entries.length, 1);
    assertEq(entries[0].entryId, "trend-1");
  }});

  test("4. ImmersiveMedia GraphQL", function () {{
    var payload = {{
      data: {{
        immersiveMedia: {{
          timeline: {{
            instructions: [
              {{
                type: "TimelineAddEntries",
                entries: [
                  {{ entryId: "tweet-v1", content: {{ itemContent: {{ tweet_results: {{ result: {{ rest_id: "v1" }} }} }} }} }},
                  {{ entryId: "tweet-vad", content: {{ itemContent: {{ promotedMetadata: {{ impressionId: "v_imp" }}, tweet_results: {{ result: {{ rest_id: "vad" }} }} }} }} }}
                ]
              }}
            ]
          }}
        }}
      }}
    }};
    var out = JSON.parse(api.processResponse("https://x.com/i/api/graphql/q4/ImmersiveMedia", JSON.stringify(payload), null));
    var entries = out.data.immersiveMedia.timeline.instructions[0].entries;
    assertEq(entries.length, 1);
    assertEq(entries[0].entryId, "tweet-v1");
  }});

  test("5. Video Config /1.1/videos/tweet/config/", function () {{
    var payload = {{
      track: {{
        contentId: "vid-123",
        playbackUrl: "https://video.twimg.com/ext_tw_video/123/pu/vid/720x1280/abc.mp4",
        playbackType: "video/mp4",
        durationMs: 15000,
        vmapUrl: "https://video.twimg.com/ad.vmap",
        dynamic_ads: true,
        preroll: {{ id: "pre1" }}
      }},
      posterImage: "https://pbs.twimg.com/poster.jpg"
    }};
    var out = JSON.parse(api.processResponse("https://x.com/i/api/1.1/videos/tweet/config/123.json", JSON.stringify(payload), null));
    assertEq(out.track.playbackUrl, payload.track.playbackUrl);
    assertEq(out.track.durationMs, 15000);
    assertEq(out.track.contentId, "vid-123");
    assert(!("vmapUrl" in out.track), "vmapUrl must be removed");
    assert(!("dynamic_ads" in out.track), "dynamic_ads must be removed");
    assert(!("preroll" in out.track), "preroll must be removed");
  }});

  test("6. Legacy v2 /2/timeline/home.json", function () {{
    var payload = {{
      timeline: {{
        instructions: [
          {{
            addEntries: {{
              entries: [
                {{ entryId: "tweet-leg-1", content: {{ item: {{ content: {{ tweet: {{ id: "leg-1" }} }} }} }} }},
                {{ entryId: "promotedTweet-leg-2", content: {{ item: {{ content: {{ tweet: {{ id: "leg-2", promotedMetadata: {{ impressionId: "imp_leg" }} }} }} }} }} }},
                {{ entryId: "tweet-leg-3", content: {{ item: {{ content: {{ tweet: {{ id: "leg-3", promotedMetadata: {{ impressionId: "imp_leg3" }} }} }} }} }} }}
              ]
            }}
          }}
        ]
      }}
    }};
    var out = JSON.parse(api.processResponse("https://x.com/i/api/2/timeline/home.json", JSON.stringify(payload), null));
    var entries = out.timeline.instructions[0].addEntries.entries;
    assertEq(entries.length, 1);
    assertEq(entries[0].entryId, "tweet-leg-1");
  }});

  test("7. Unmodified JSON payload returns null & $done empty object", function () {{
    var payload = {{
      data: {{
        home: {{
          home_timeline_urt: {{
            instructions: [
              {{
                type: "TimelineAddEntries",
                entries: [
                  {{ entryId: "tweet-clean-1", content: {{ itemContent: {{ tweet_results: {{ result: {{ rest_id: "clean1" }} }} }} }} }}
                ]
              }}
            ]
          }}
        }}
      }}
    }};
    var raw = JSON.stringify(payload);
    assertEq(api.processResponse("https://x.com/i/api/graphql/q1/HomeTimeline", raw, null), null);

    // Simulate real Loon globals with Function wrapper
    var doneArg = null;
    var fn = new Function("$request", "$response", "$argument", "$done", {json.dumps(script_src)});
    fn({{ url: "https://x.com/i/api/graphql/q1/HomeTimeline" }}, {{ body: raw }}, {{}}, function (res) {{ doneArg = res; }});
    assert(doneArg && Object.keys(doneArg).length === 0, "Expected $done({{}}) for unmodified JSON");
  }});

  test("8. Malformed / non-JSON body returns null & $done empty object", function () {{
    assertEq(api.processResponse("https://x.com/i/api/graphql/q1/HomeTimeline", "<html>not json</html>", null), null);
    assertEq(api.processResponse("https://x.com/i/api/graphql/q1/HomeTimeline", "", null), null);

    var doneArg = null;
    var fn = new Function("$request", "$response", "$argument", "$done", {json.dumps(script_src)});
    fn({{ url: "https://x.com/i/api/graphql/q1/HomeTimeline" }}, {{ body: "{{bad json" }}, null, function (res) {{ doneArg = res; }});
    assert(doneArg && Object.keys(doneArg).length === 0, "Expected $done({{}}) for malformed JSON");
  }});

  test("9. $argument formats (Object, null, legacy query string)", function () {{
    var objCfg = api.parseArguments({{ remove_promoted_tweets: false, remove_recommendations: true, debug_log: true }});
    assertEq(objCfg.remove_promoted_tweets, false);
    assertEq(objCfg.remove_recommendations, true);
    assertEq(objCfg.debug_log, true);
    assertEq(objCfg.remove_video_ads, true);

    var nullCfg = api.parseArguments(null);
    assertEq(nullCfg.remove_promoted_tweets, true);
    assertEq(nullCfg.remove_recommendations, false);

    var qsCfg = api.parseArguments("remove_promoted_tweets=false&remove_recommendations=true&debug_log=1");
    assertEq(qsCfg.remove_promoted_tweets, false);
    assertEq(qsCfg.remove_recommendations, true);
    assertEq(qsCfg.debug_log, true);

    // Also verify Loon $done({{ body }}) when ad is removed via query-string $argument
    var doneArg = null;
    var fn = new Function("$request", "$response", "$argument", "$done", {json.dumps(script_src)});
    var adPayload = JSON.stringify({{
      data: {{ instructions: [{{ type: "TimelineAddEntries", entries: [{{ entryId: "promoted-tweet-1" }}, {{ entryId: "tweet-2" }}] }}] }}
    }});
    fn({{ url: "https://x.com/i/api/graphql/q1/HomeTimeline" }}, {{ body: adPayload }}, "remove_promoted_tweets=true", function (res) {{ doneArg = res; }});
    assert(doneArg && typeof doneArg.body === "string", "Expected $done({{ body }}) when ads removed");
    var parsed = JSON.parse(doneArg.body);
    assertEq(parsed.data.instructions[0].entries.length, 1);
    assertEq(parsed.data.instructions[0].entries[0].entryId, "tweet-2");
  }});

  document.getElementById("test-output").textContent = JSON.stringify(results);
}})();
</script>
</body>
</html>
"""


def run_js_tests(regex_pairs):
    msedge = find_msedge()
    script_src = SCRIPT_JS.read_text(encoding="utf-8")
    test_html = build_js_test_html(script_src, regex_pairs)

    with tempfile.TemporaryDirectory() as tmpdir:
        html_path = Path(tmpdir) / "runner.html"
        html_path.write_text(test_html, encoding="utf-8")
        proc = subprocess.run(
            [
                str(msedge),
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--dump-dom",
                html_path.as_uri(),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Edge headless failed ({proc.returncode}): {proc.stderr}")

        m = re.search(r'<pre id="test-output">(.*?)</pre>', proc.stdout, re.S)
        if not m:
            raise RuntimeError(f"Could not find test output in Edge DOM:\n{proc.stdout[:1000]}")
        results = json.loads(html.unescape(m.group(1)))
        return results


def main():
    print("Validating icon and Loon 3.5.1+ plugins...")
    validate_icon()
    print(f"PASS: {ICON_PNG.name} (256x256 valid PNG)")

    web_regexes = validate_lpx(WEB_LPX, is_app=False)
    print(f"PASS: {WEB_LPX.name} (Loon 3.5.1+ syntax, MitM boundary, URL regexes)")

    app_regexes = validate_lpx(APP_LPX, is_app=True)
    print(f"PASS: {APP_LPX.name} (Loon 3.5.1+ syntax, MitM hostnames, URL regexes)")

    all_regex_pairs = [(p, f) for p, f, _ in (web_regexes + app_regexes)]
    print("Running JavaScript unit tests in headless Edge (V8)...")
    js_results = run_js_tests(all_regex_pairs)

    failed = 0
    for item in js_results:
        if item["ok"]:
            print(f"PASS: {item['name']}")
        else:
            failed += 1
            print(f"FAIL: {item['name']} -> {item['error']}")

    if failed:
        print(f"FAILED: {failed} test(s) failed")
        sys.exit(1)

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
