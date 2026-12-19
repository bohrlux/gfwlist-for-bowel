#!/usr/bin/env python3
"""Convert gfwlist (Base64/plain AutoProxy) into Bowel / mihomo YAML rule sets.

Uses only the Python standard library so it runs cleanly in GitHub Actions
and locally with zero package installation.
"""

from __future__ import annotations

import argparse
import base64
import ipaddress
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_SOURCES = [
    "https://raw.githubusercontent.com/gfwlist/gfwlist/master/gfwlist.txt",
    "https://gcore.jsdelivr.net/gh/gfwlist/gfwlist@master/gfwlist.txt",
]

DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,}|xn--[a-z0-9-]+)$"
)
# Partial-label wildcard host (no path), allowed in mihomo DOMAIN-WILDCARD.
WILDCARD_HOST_RE = re.compile(
    r"^(?:[a-z0-9*-]+\.)+(?:[a-z]{2,}|xn--[a-z0-9-]+)$"
)
URL_SCHEME_PREFIX_RE = re.compile(r"^\^https\?://\[\^/\]\+")
SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)
PORT_SUFFIX_RE = re.compile(r":\d+$")


def fetch_source(sources: list[str], timeout: int = 30) -> tuple[bytes, str]:
    """Read from the first working URL or local file path."""
    errors: list[str] = []
    for src in sources:
        if src.startswith(("http://", "https://")):
            req = urllib.request.Request(
                src,
                headers={"User-Agent": "gfwlist-for-bowel/1.0"},
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"HTTP {resp.status}")
                    return resp.read(), src
            except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
                errors.append(f"{src}: {exc}")
        else:
            p = Path(src)
            if p.is_file():
                return p.read_bytes(), str(p)
            errors.append(f"{src}: file not found")
    raise RuntimeError("All sources failed:\n  " + "\n  ".join(errors))


def decode_autoproxy(raw: bytes) -> str:
    """Decode Base64 gfwlist.txt, or accept plaintext AutoProxy list.txt."""
    text = raw.decode("utf-8-sig", errors="replace").strip()
    if text.startswith("[AutoProxy"):
        return text

    compact = "".join(text.split())
    try:
        decoded_bytes = base64.b64decode(compact, validate=True)
    except ValueError as exc:
        raise ValueError(f"Input is neither plaintext AutoProxy nor valid Base64: {exc}") from exc

    decoded = decoded_bytes.decode("utf-8", errors="replace")
    if "[AutoProxy" not in decoded[:512]:
        raise ValueError("Decoded payload does not start with an [AutoProxy] header")
    return decoded


def has_non_root_path(rest: str) -> bool:
    """True when text after scheme contains a path segment beyond a trailing '/'."""
    no_trailing_slash = rest[:-1] if rest.endswith("/") else rest
    return "/" in no_trailing_slash


def normalize_host(raw: str) -> str:
    """Strip scheme, trailing slash, port, and trailing dot; lower/punycode host."""
    s = SCHEME_RE.sub("", raw.strip())
    s = s.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if s.startswith("[") and "]" in s:
        s = s[1 : s.index("]")]
    else:
        s = PORT_SUFFIX_RE.sub("", s)
    s = s.strip().rstrip(".").lower()
    if not s:
        return ""
    try:
        if any(ord(ch) > 127 for ch in s):
            s = s.encode("idna").decode("ascii")
    except UnicodeError:
        return ""
    return s


def parse_ip(host: str) -> str | None:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv4Address):
        return f"{ip}/32"
    return f"{ip}/128"


def load_excludes(path: Path | None) -> set[str]:
    if not path or not path.is_file():
        return set()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.split("#", 1)[0].strip().lower()
        if not line:
            continue
        line = line.removeprefix("+.").removeprefix(".").rstrip(".")
        if line:
            out.add(line)
    return out


def is_excluded(domain: str, excludes: set[str]) -> bool:
    if not excludes:
        return False
    cur = domain
    while True:
        if cur in excludes:
            return True
        if "." not in cur:
            return False
        cur = cur.split(".", 1)[1]


def prune_subdomains(domains: set[str]) -> tuple[set[str], list[str]]:
    """Drop subdomains already covered by a parent suffix in the same set."""
    kept: set[str] = set()
    pruned: list[str] = []
    for d in sorted(domains):
        parts = d.split(".")
        covered = False
        for i in range(1, len(parts) - 1):
            if ".".join(parts[i:]) in domains:
                covered = True
                break
        if covered:
            pruned.append(d)
        else:
            kept.add(d)
    return kept, pruned


def yaml_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def render_yaml(payload: list[str], header_comments: list[str] | None = None) -> str:
    lines: list[str] = []
    if header_comments:
        lines.extend(f"# {c}" for c in header_comments)
    lines.append("payload:")
    for item in payload:
        lines.append(f"  - {yaml_quote(item)}")
    return "\n".join(lines) + "\n"


def convert_regex_for_mihomo(line: str) -> str | None:
    """Convert simple URL regexes anchored on scheme into hostname regexes."""
    if not (line.startswith("/") and line.endswith("/") and len(line) > 2):
        return None
    pattern = line[1:-1]
    # Example in gfwlist: /^https?:\/\/[^\/]+blogspot\.(.*)/
    unescaped = pattern.replace(r"\/", "/")
    if URL_SCHEME_PREFIX_RE.match(unescaped):
        tail = URL_SCHEME_PREFIX_RE.sub("", unescaped, count=1)
        if tail and "/" not in tail:
            # Match both subdomain (foo.blogspot.com) and apex (blogspot.com).
            return r"(?:^|\.)" + tail.lstrip("^")
    return None


def parse_gfwlist(
    decoded: str,
    *,
    include_path_hosts: bool = False,
    widen_wildcards: bool = False,
    keep_subdomains: bool = False,
    excludes: set[str] | None = None,
) -> dict:
    excludes = excludes or set()
    meta: dict[str, str] = {}
    domains: set[str] = set()
    whitelist: set[str] = set()
    ips: set[str] = set()
    wildcard_rules: set[str] = set()
    regex_rules: set[str] = set()

    stats = {
        "total_lines": 0,
        "comments_and_blank": 0,
        "exact_duplicates": 0,
    }
    seen_clean_domains: set[str] = set()

    skipped: dict[str, list[str]] = {
        "single_label": [],
        "path_rules": [],
        "wildcard_host": [],
        "wildcard_path": [],
        "regex": [],
        "whitelist_other": [],
        "other": [],
        "excluded": [],
    }
    converted_wildcards: list[str] = []
    converted_path_hosts: list[str] = []
    converted_regexes: list[tuple[str, str]] = []

    def add_domain(d: str) -> None:
        if d in seen_clean_domains:
            stats["exact_duplicates"] += 1
        seen_clean_domains.add(d)
        if is_excluded(d, excludes):
            skipped["excluded"].append(d)
            return
        domains.add(d)

    def handle_wildcard_or_path(raw_line: str, body: str) -> None:
        # Remove scheme for structural inspection
        rest = SCHEME_RE.sub("", body)
        has_path = has_non_root_path(rest)
        host_part = rest.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        host_part = PORT_SUFFIX_RE.sub("", host_part).strip().rstrip(".").lower()

        if "*" in host_part and has_path:
            skipped["wildcard_path"].append(raw_line)
            return
        if "*" in rest and has_path:
            skipped["wildcard_path"].append(raw_line)
            return

        if has_path:
            if include_path_hosts and DOMAIN_RE.match(host_part):
                add_domain(host_part)
                converted_path_hosts.append(f"{raw_line} -> +.{host_part}")
            else:
                skipped["path_rules"].append(raw_line)
            return

        if "*" in host_part:
            # Pure leading subdomain wildcard like *.wordpress.com -> +.wordpress.com
            if host_part.startswith("*.") and "*" not in host_part[2:]:
                parent = host_part[2:]
                if DOMAIN_RE.match(parent):
                    add_domain(parent)
                    converted_wildcards.append(f"{raw_line} -> +.{parent}")
                    return

            if WILDCARD_HOST_RE.match(host_part):
                if not is_excluded(host_part, excludes):
                    wildcard_rules.add(host_part)
                if widen_wildcards:
                    # Drop labels containing '*' to widen safely to the suffix after them.
                    labels = host_part.split(".")
                    last_wc = max(i for i, lbl in enumerate(labels) if "*" in lbl)
                    parent = ".".join(labels[last_wc + 1 :])
                    if DOMAIN_RE.match(parent):
                        add_domain(parent)
                        converted_wildcards.append(f"{raw_line} -> +.{parent} (widened)")
                        return
                skipped["wildcard_host"].append(raw_line)
                return

            skipped["other"].append(raw_line)
            return

        skipped["other"].append(raw_line)

    for raw in decoded.splitlines():
        stats["total_lines"] += 1
        line = raw.strip()
        if not line:
            stats["comments_and_blank"] += 1
            continue
        if line.startswith("[AutoProxy"):
            meta["Header"] = line
            stats["comments_and_blank"] += 1
            continue
        if line.startswith("!"):
            stats["comments_and_blank"] += 1
            if ":" in line[1:]:
                k, v = line[1:].split(":", 1)
                k = k.strip()
                if k in {"Title", "Last Modified", "Checksum", "Expires", "HomePage"}:
                    meta[k] = v.strip()
            continue

        # Whitelist rules (@@...)
        if line.startswith("@@"):
            body = line[2:]
            if body.startswith("||"):
                rest = body[2:]
                if "*" in rest or has_non_root_path(rest):
                    skipped["whitelist_other"].append(line)
                    continue
                host = normalize_host(rest)
                if DOMAIN_RE.match(host):
                    whitelist.add(host)
                else:
                    skipped["whitelist_other"].append(line)
            elif body.startswith(("|http://", "|https://")):
                rest = SCHEME_RE.sub("", body[1:])
                if "*" in rest or has_non_root_path(rest):
                    skipped["whitelist_other"].append(line)
                    continue
                host = normalize_host(body[1:])
                if DOMAIN_RE.match(host):
                    whitelist.add(host)
                else:
                    skipped["whitelist_other"].append(line)
            else:
                skipped["whitelist_other"].append(line)
            continue

        # Regex rules (/.../)
        if line.startswith("/") and line.endswith("/"):
            skipped["regex"].append(line)
            mihomo_rx = convert_regex_for_mihomo(line)
            if mihomo_rx:
                regex_rules.add(mihomo_rx)
                converted_regexes.append((line, mihomo_rx))
            continue

        # Double-pipe domain anchor (||...)
        if line.startswith("||"):
            body = line[2:]
            rest = SCHEME_RE.sub("", body)
            if "*" in rest or has_non_root_path(rest):
                handle_wildcard_or_path(line, body)
                continue
            host = normalize_host(body)
            ip_cidr = parse_ip(host)
            if ip_cidr:
                ips.add(ip_cidr)
            elif DOMAIN_RE.match(host):
                add_domain(host)
            elif host and "." not in host and re.match(r"^[a-z0-9-]+$", host):
                skipped["single_label"].append(line)
            else:
                skipped["other"].append(line)
            continue

        # Single-pipe URL anchor (|http://... or |https://...)
        if line.startswith(("|http://", "|https://")):
            body = line[1:]
            rest = SCHEME_RE.sub("", body)
            if "*" in rest or has_non_root_path(rest):
                handle_wildcard_or_path(line, body)
                continue
            host = normalize_host(body)
            ip_cidr = parse_ip(host)
            if ip_cidr:
                ips.add(ip_cidr)
            elif DOMAIN_RE.match(host):
                add_domain(host)
            elif host and "." not in host and re.match(r"^[a-z0-9-]+$", host):
                skipped["single_label"].append(line)
            else:
                skipped["other"].append(line)
            continue

        # Leading-dot domain rule (.example.com)
        if line.startswith("."):
            body = line[1:]
            if "*" in body or has_non_root_path(body):
                handle_wildcard_or_path(line, body)
                continue
            host = normalize_host(body)
            if DOMAIN_RE.match(host):
                add_domain(host)
            else:
                skipped["other"].append(line)
            continue

        # Plain IP / CIDR / domain / wildcard / path
        try:
            net = ipaddress.ip_network(line, strict=False)
            ips.add(str(net))
            continue
        except ValueError:
            pass

        if "*" in line or has_non_root_path(line):
            handle_wildcard_or_path(line, line)
            continue

        host = normalize_host(line)
        if DOMAIN_RE.match(host):
            add_domain(host)
        else:
            skipped["other"].append(line)

    pruned_subdomains: list[str] = []
    if not keep_subdomains:
        domains, pruned_subdomains = prune_subdomains(domains)

    # Also prune whitelist subdomains just in case.
    if not keep_subdomains:
        whitelist, _ = prune_subdomains(whitelist)

    cn_domains = sorted(d for d in domains if d.endswith(".cn"))

    return {
        "meta": meta,
        "stats": stats,
        "domains": sorted(domains),
        "whitelist": sorted(whitelist),
        "ips": sorted(ips),
        "wildcard_rules": sorted(wildcard_rules),
        "regex_rules": sorted(regex_rules),
        "pruned_subdomains": pruned_subdomains,
        "converted_wildcards": sorted(converted_wildcards),
        "converted_path_hosts": sorted(converted_path_hosts),
        "converted_regexes": converted_regexes,
        "skipped": skipped,
        "cn_domains": cn_domains,
    }


def build_report(result: dict, source_used: str, classical_count: int) -> str:
    meta = result["meta"]
    skipped = result["skipped"]
    lines = [
        "# GFWList → Bowel 规则集转换报告",
        "",
        f"- **来源**: `{source_used}`",
        f"- **上游 Last Modified**: `{meta.get('Last Modified', 'N/A')}`",
        f"- **上游 Checksum**: `{meta.get('Checksum', 'N/A')}`",
        f"- **原始总行数**: {result['stats']['total_lines']}",
        f"- **输出 `gfwlist.yaml`（`behavior: domain`）**: **{len(result['domains'])}** 条",
        f"- **输出 `gfwlist-whitelist.yaml`（`behavior: domain`）**: **{len(result['whitelist'])}** 条",
        f"- **输出 `gfwlist-classical.yaml`（`behavior: classical`）**: **{classical_count}** 条"
        f"（含 {len(result['wildcard_rules'])} 条 `DOMAIN-WILDCARD`、{len(result['ips'])} 条 `IP-CIDR`、"
        f"{len(result['regex_rules'])} 条 `DOMAIN-REGEX`）",
        "",
        "## 处理明细",
        "",
        f"- 重复域名去重: {result['stats']['exact_duplicates']}",
        f"- 冗余子域折叠: {len(result['pruned_subdomains'])}"
        + (f"（`{'`, `'.join(result['pruned_subdomains'])}`）" if result["pruned_subdomains"] else ""),
        f"- 转为 `+.domain` 的纯前缀通配符: {len(result['converted_wildcards'])}",
        f"- 转为 `+.domain` 的路径规则宿主: {len(result['converted_path_hosts'])}",
        f"- `exclude.txt` 排除: {len(set(skipped['excluded']))}",
        f"- 保留在代理列表中的 `.cn` 域名: {len(result['cn_domains'])}"
        + (f"（`{'`, `'.join(result['cn_domains'])}`）" if result["cn_domains"] else ""),
        "",
        "## `domain` 模式未纳入的条目",
        "",
        f"- 单标签规则（{len(skipped['single_label'])}）: "
        + (", ".join(f"`{x}`" for x in skipped["single_label"]) or "无"),
        f"- IP 规则（{len(result['ips'])}，仅 `classical` 模式包含）: "
        + (", ".join(f"`{x}`" for x in result["ips"]) or "无"),
        f"- 正则规则（{len(skipped['regex'])}）: "
        + (", ".join(f"`{x}`" for x in skipped["regex"]) or "无"),
        f"- 路径规则（{len(skipped['path_rules'])}）: "
        + (", ".join(f"`{x}`" for x in skipped["path_rules"]) or "无"),
        f"- 局部通配符（{len(skipped['wildcard_host'])}，仅 `classical` 模式包含）: "
        + (", ".join(f"`{x}`" for x in skipped["wildcard_host"]) or "无"),
        f"- 通配符+路径（{len(skipped['wildcard_path'])}）: "
        + (", ".join(f"`{x}`" for x in skipped["wildcard_path"]) or "无"),
        f"- 其他白名单例外（{len(skipped['whitelist_other'])}）: "
        + (", ".join(f"`{x}`" for x in skipped["whitelist_other"]) or "无"),
        f"- 其他无法解析（{len(skipped['other'])}）: "
        + (", ".join(f"`{x}`" for x in skipped["other"]) or "无"),
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        action="append",
        dest="sources",
        help="Upstream URL or local file path (repeatable for fallbacks).",
    )
    parser.add_argument(
        "--out-dir",
        default="dist",
        help="Directory to write generated YAML files and report.md (default: dist).",
    )
    parser.add_argument(
        "--exclude",
        default="exclude.txt",
        help="Optional exclude list file, one domain suffix per line (default: exclude.txt if present).",
    )
    parser.add_argument(
        "--include-path-hosts",
        action="store_true",
        help="Convert non-wildcard URL path rules (e.g. |http://www.dmm.com/netgame) to whole-domain rules.",
    )
    parser.add_argument(
        "--widen-wildcards",
        action="store_true",
        help="Convert partial-label host wildcards (e.g. ||cdn*.i-scmp.com) to their parent domain suffix.",
    )
    parser.add_argument(
        "--keep-subdomains",
        action="store_true",
        help="Do not prune subdomains already covered by a parent suffix in the same set.",
    )
    parser.add_argument(
        "--min-rules",
        type=int,
        default=1000,
        help="Fail without writing outputs if fewer than N domain rules are parsed (default: 1000).",
    )
    args = parser.parse_args()

    sources = args.sources if args.sources else DEFAULT_SOURCES
    exclude_path = Path(args.exclude) if args.exclude else None
    excludes = load_excludes(exclude_path)

    raw, source_used = fetch_source(sources)
    decoded = decode_autoproxy(raw)
    result = parse_gfwlist(
        decoded,
        include_path_hosts=args.include_path_hosts,
        widen_wildcards=args.widen_wildcards,
        keep_subdomains=args.keep_subdomains,
        excludes=excludes,
    )

    if len(result["domains"]) < args.min_rules:
        print(
            f"ERROR: Only {len(result['domains'])} domain rules parsed (min required: {args.min_rules}). Aborting.",
            file=sys.stderr,
        )
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Recommended domain-behavior YAML (zero skipped in Bowel, fastest matching).
    # Intentionally omit volatile timestamps from YAML headers so unchanged rules keep clean git diffs.
    domain_payload = [f"+.{d}" for d in result["domains"]]
    (out_dir / "gfwlist.yaml").write_text(
        render_yaml(
            domain_payload,
            [
                "Generated from https://github.com/gfwlist/gfwlist for Bowel / mihomo",
                "behavior: domain",
            ],
        ),
        encoding="utf-8",
    )

    # 2. Whitelist exceptions (@@||subdomain), useful if routing default -> DIRECT.
    whitelist_payload = [f"+.{d}" for d in result["whitelist"]]
    (out_dir / "gfwlist-whitelist.yaml").write_text(
        render_yaml(
            whitelist_payload,
            [
                "Whitelist exceptions (@@||...) from https://github.com/gfwlist/gfwlist",
                "behavior: domain",
            ],
        ),
        encoding="utf-8",
    )

    # 3. Classical-behavior YAML (adds partial-label DOMAIN-WILDCARD, IP-CIDR, DOMAIN-REGEX).
    classical_payload = [f"DOMAIN-SUFFIX,{d}" for d in result["domains"]]
    classical_payload.extend(f"DOMAIN-WILDCARD,{w}" for w in result["wildcard_rules"])
    classical_payload.extend(f"DOMAIN-REGEX,{rx}" for rx in result["regex_rules"])
    for cidr in result["ips"]:
        kind = "IP-CIDR6" if ":" in cidr else "IP-CIDR"
        classical_payload.append(f"{kind},{cidr},no-resolve")

    (out_dir / "gfwlist-classical.yaml").write_text(
        render_yaml(
            classical_payload,
            [
                "Generated from https://github.com/gfwlist/gfwlist for Bowel / mihomo",
                "behavior: classical",
            ],
        ),
        encoding="utf-8",
    )

    report = build_report(result, source_used, len(classical_payload))
    (out_dir / "report.md").write_text(report, encoding="utf-8")

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")

    print(
        f"Done: domain={len(domain_payload)}, whitelist={len(whitelist_payload)}, "
        f"classical={len(classical_payload)}, source={source_used}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
