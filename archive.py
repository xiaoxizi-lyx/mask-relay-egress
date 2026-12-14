"""Publish one UTC+8 geofeed snapshot to GitHub Releases. Run via archive.yml."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from report import CSV_NAME, DIFF_NAME, SOURCE, parse, render

LOCAL = timezone(timedelta(hours=8))


def gh(*args, data=None):
    return subprocess.run(["gh", *args], input=data, stdout=subprocess.PIPE, check=True).stdout


def api(path, method="GET", **fields):
    options, data = [], None
    if fields:
        options = ["--input", "-"]
        data = json.dumps(fields, ensure_ascii=False).encode()
    return json.loads(gh("api", path, "--method", method, *options, data=data))


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def asset(release, name=CSV_NAME):
    return next((a for a in release["assets"] if a["name"] == name and a["state"] == "uploaded"), None)


def matches(item, raw):
    return item and item["size"] == len(raw) and item["digest"] == "sha256:" + sha256(raw)


def download(item):
    if not item:
        raise ValueError("归档中缺少原始 CSV，无法可靠对比")
    raw = gh("api", item["url"], "-H", "Accept: application/octet-stream")
    if not matches(item, raw):
        raise ValueError("下载的归档与 GitHub 记录的大小或 SHA-256 不符")
    return raw


def fetch_apple(path):
    # Do not send GitHub credentials to Apple. curl checks incomplete transfers.
    subprocess.run([
        "curl", "--fail", "--silent", "--show-error", "--retry", "4", "--retry-all-errors",
        "--connect-timeout", "15", "--max-time", "90", "--output", str(path), SOURCE,
    ], check=True, env={"PATH": os.environ["PATH"]})


def find_releases(repo, day):
    """Take the latest earlier published snapshot. Include today's drafts for recovery."""
    today, earlier = None, {}
    page = 1
    while True:
        releases = api(f"repos/{repo}/releases?per_page=30&page={page}")
        for release in releases:
            try:
                tag = date.fromisoformat(release["tag_name"])
            except (TypeError, ValueError):
                continue
            if release["prerelease"] or tag.isoformat() != release["tag_name"]:
                continue
            if tag == day:
                today = release
            elif tag < day and not release["draft"]:
                earlier[tag] = release
        if earlier or len(releases) < 30 or (today and not today["draft"]):
            break
        page += 1
    return today, earlier.get(max(earlier, default=None))


def snapshot(raw):
    records = parse(raw)
    if {n.version for n in records} != {4, 6}:
        raise ValueError("数据不完整，需要同时包含 IPv4 和 IPv6")
    return records


def publish(repo, day, today, previous, folder):
    # Resume from an already uploaded draft CSV instead of changing the day's snapshot.
    uploaded = asset(today) if today else None
    source = folder / CSV_NAME
    if uploaded:
        source.write_bytes(download(uploaded))
    else:
        fetch_apple(source)
    raw = source.read_bytes()
    current = snapshot(raw)
    previous_day, before = None, None
    if previous:
        previous_day = date.fromisoformat(previous["tag_name"])
        baseline = download(asset(previous))
        before = current if baseline == raw else snapshot(baseline)
    title, notes = render(day, repo, current, sha256(raw), folder, previous_day, before)
    print(title, flush=True)

    endpoint = f"repos/{repo}/releases"
    if today is None:
        today = api(endpoint, "POST", tag_name=str(day), target_commitish=os.environ["GITHUB_SHA"],
                    name=title, draft=True)
    if not today["draft"]:
        raise ValueError("拒绝覆盖已经发布的归档")
    files = [p for p in (folder / CSV_NAME, folder / DIFF_NAME) if p.is_file()]
    for path in files:
        if not matches(asset(today, path.name), path.read_bytes()):
            # Only a draft can have an interrupted or partial upload replaced.
            gh("release", "upload", str(day), str(path), "--repo", repo, "--clobber")
    path = f"{endpoint}/{today['id']}"
    draft = api(path)
    if not draft["draft"] or not all(matches(asset(draft, p.name), p.read_bytes()) for p in files):
        raise ValueError("草稿附件校验失败，停止发布")
    return api(path, "PATCH", name=title, body=notes, draft=False, make_latest="true")


def update_index(repo, release):
    """Keep a small machine-readable pointer. Releases remain the source of truth."""
    item = asset(release)
    if not item or not item.get("digest") or not item["size"] or release["draft"]:
        raise ValueError("已发布的归档缺少有效的原始 CSV")
    index = {
        "date": release["tag_name"], "title": release["name"], "published_at": release["published_at"],
        "release": release["html_url"], "csv": item["browser_download_url"],
        "size": item["size"], "sha256": item["digest"].removeprefix("sha256:"),
    }
    content = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
    path = Path("latest.json")
    if path.exists() and path.read_bytes() == content:
        return
    # A rerun may use a checkout from before the previous index commit.
    files = api(f"repos/{repo}/contents")
    existing = next((f for f in files if f["name"] == path.name), None)
    params = {}
    if existing:
        fingerprint = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
        if fingerprint == existing["sha"]:
            return
        params["sha"] = existing["sha"]
    api(f"repos/{repo}/contents/latest.json", "PUT", message=f"归档 {release['name']}",
        content=base64.b64encode(content).decode(), **params)


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    day = datetime.now(LOCAL).date()
    today, previous = find_releases(repo, day)
    if today and not today["draft"]:
        print(f"{day} 已归档，保留原文件。")
        release = today
    else:
        with tempfile.TemporaryDirectory() as tmp:
            release = publish(repo, day, today, previous, Path(tmp))
    print(release["html_url"], flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### [{release['name']}]({release['html_url']})\n\n{release['body']}\n")
    update_index(repo, release)


if __name__ == "__main__":
    main()
