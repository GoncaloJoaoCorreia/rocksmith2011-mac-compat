#!/usr/bin/env python3
"""
convert_rs1_pack.py - turn the Rocksmith 2011 compatibility pack
(rs1compatibilitydlc_p.psarc, PC version) into per-song Mac packages
(*_m.psarc) that Rocksmith 2014 Remastered on macOS will load.

You must provide the pack yourself (it is copyrighted and not included):
see README.md for where to get it.

Interactive: just run `python3 convert_rs1_pack.py` and answer the
questions. If the pack file is not next to the script yet, the tool can
download it straight from Steam (Windows depot 221681 of app 221680)
using your own Steam login - no Windows machine needed. Requires the
pyrocksmith library (pip install -r requirements.txt) and, for the
download path, DepotDownloader or steamcmd (see README.md).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

from rocksmith.psarc import PSARC, convert as psarc_convert, read_source

RS1_KEY = "DLCRS1Key"
DLC_KEY = "DLCKey"

ARR_RE = re.compile(r"_(bass\d*|lead\d*|combo\d*|rhythm|vocals|showlights)$")
ALBUM_RE = re.compile(r"^album_(.+?)_\d+$")
URN_RE = re.compile(r"^<(urn:uuid:[0-9a-f-]+)>")
RELPATH_PRED = "<http://emergent.net/aweb/1.0/relpath>"

RS1_MANIFEST_DIR = "manifests/songs_rs1dlc"
HSAN_NAME = RS1_MANIFEST_DIR + "/songs_rs1dlc.hsan"
NT_NAME = "rs1compatibilitydlc_aggregategraph.nt"

DEFAULT_PACK = "rs1compatibilitydlc_p.psarc"
DEFAULT_OUT = os.path.join("out", "rs1_mac")

# Steam app/depot that carries the Windows pack:
# app 221680 = Rocksmith 2014 Remastered, depot 221681 = "Rocksmith 2014 PC"
# (contains dlc/rs1compatibilitydlc_p.psarc, ~32 MB).
STEAM_APP_ID = "221680"
RS1_DEPOT_ID = "221681"


def ask(prompt, default):
    suffix = " [%s]" % default if default else ""
    answer = input(prompt + suffix + ": ").strip()
    return answer or default


def is_pack_level(name):
    base = os.path.basename(name)
    return (
        base == "appid.appid"
        or name.startswith("flatmodels/")
        or base.endswith(".hsan")
        or base.endswith("_aggregategraph.nt")
    )


def song_key(name):
    if is_pack_level(name):
        return None
    stem = os.path.splitext(os.path.basename(name))[0]
    m = ALBUM_RE.match(stem)
    if m:
        return m.group(1)
    stem = re.sub(r"_fcp_dlc$", "", stem)
    stem = ARR_RE.sub("", stem)
    return stem or None


def sanitize(key):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", key).strip("_") or "song"


def dump_json(doc):
    return json.dumps(doc, indent=2, ensure_ascii=False).replace("\n", "\r\n").encode("utf-8")


def load_pack(path):
    """Load the pack and return its content converted to Mac layout.
    Accepts the PC (_p) or Mac (_m) version of the pack."""
    flags, platform = read_source(path)
    if platform == "mac":
        with open(path, "rb") as fh:
            return PSARC().parse_stream(fh)
    if platform != "pc":
        raise SystemExit("error: %s is a %s pack, need the PC (_p) or Mac (_m) one"
                         % (path, platform))
    with open(path, "rb") as fh:
        content = PSARC().parse_stream(fh)
    tmpdir = tempfile.mkdtemp(prefix="rs1convert")
    tmp = os.path.join(tmpdir, "pack_p.psarc")
    with open(tmp, "wb") as fh:
        PSARC(crypto=True, endian="<").build_stream(content, fh)
    converted = psarc_convert(tmp, "mac")
    with open(converted, "rb") as fh:
        content = PSARC().parse_stream(fh)
    os.remove(converted)
    os.remove(tmp)
    os.rmdir(tmpdir)
    return content


def filter_hsan(hsan_bytes, manifest_stems, dlc_key):
    doc = json.loads(hsan_bytes.decode("utf-8"))
    keep = {"urn:database:json-db:" + s for s in manifest_stems}
    doc["Entries"] = {
        pid: e
        for pid, e in doc.get("Entries", {}).items()
        if e.get("Attributes", {}).get("ManifestUrn") in keep
    }
    for e in doc["Entries"].values():
        attrs = e.get("Attributes", {})
        attrs.pop(RS1_KEY, None)
        attrs[DLC_KEY] = dlc_key
    return dump_json(doc)


def fix_manifest_json(data, dlc_key):
    doc = json.loads(data.decode("utf-8"))
    for entry in doc.get("Entries", {}).values():
        attrs = entry.get("Attributes", {})
        attrs.pop(RS1_KEY, None)
        attrs[DLC_KEY] = dlc_key
    return dump_json(doc)


def filter_nt(nt_bytes, kept_relpaths, rename):
    """Keep only the urns whose relpath belongs to this song, rename the
    manifest database to songs_dlc_<song>, and give the hsan a fresh urn."""
    lines = nt_bytes.decode("utf-8").split("\n")
    urn_of_relpath = {}
    for ln in lines:
        if RELPATH_PRED in ln:
            m = URN_RE.match(ln)
            if m:
                urn_of_relpath[m.group(1)] = ln.split('"')[1].lstrip("/")
    kept_urns = {u for u, r in urn_of_relpath.items() if r in kept_relpaths}
    new_hsan_urn = "urn:uuid:" + str(uuid.uuid4())
    out = []
    for ln in lines:
        if not ln.strip():
            continue
        m = URN_RE.match(ln)
        if not m or m.group(1) not in kept_urns:
            continue
        urn = m.group(1)
        if urn_of_relpath.get(urn) == HSAN_NAME:
            ln = ln.replace(urn, new_hsan_urn, 1)
        ln = ln.replace("songs_rs1dlc", rename)
        out.append(ln.rstrip("\r"))
    return ("\r\n".join(out) + "\r\n").encode("utf-8")


def build_package(groups, shared, key, outdir):
    files = groups[key]
    skey = sanitize(key)
    mdir = "manifests/songs_dlc_" + skey
    hname = mdir + "/songs_dlc_" + skey + ".hsan"
    manifest_stems = [
        os.path.splitext(os.path.basename(n))[0]
        for n in files
        if n.startswith("manifests/") and n.endswith(".json")
    ]
    pkg = {}
    for n, data in files.items():
        if n.startswith("manifests/") and n.endswith(".json"):
            data = fix_manifest_json(data, skey)
            n = mdir + "/" + os.path.basename(n)
        pkg[n] = data
    pkg.update({k: v for k, v in shared.items() if k not in (NT_NAME, HSAN_NAME)})
    pkg[hname] = filter_hsan(shared[HSAN_NAME], manifest_stems, skey)
    pkg[skey + "_aggregategraph.nt"] = filter_nt(
        shared[NT_NAME], set(files) | {HSAN_NAME}, "songs_dlc_" + skey)
    out = os.path.join(outdir, skey + "_m.psarc")
    with open(out, "wb") as fh:
        PSARC(crypto=True, endian="<").build_stream(pkg, fh)
    return out, pkg, len(manifest_stems)


def check_package(path, pkg):
    """Sanity-check a written package; return a list of problems."""
    problems = []
    flags, platform = read_source(path)
    if platform != "mac":
        problems.append("platform=%s" % platform)
    with open(path, "rb") as fh:
        content = PSARC().parse_stream(fh)
    nt = [n for n in content if n.endswith("_aggregategraph.nt")]
    if len(nt) != 1:
        problems.append("aggregategraph count %d" % len(nt))
        return problems
    relpaths = [l.split('"')[1].lstrip("/")
                for l in content[nt[0]].decode("utf-8").splitlines()
                if RELPATH_PRED in l]
    missing = [r for r in relpaths if r not in content]
    if missing:
        problems.append("unresolved nt relpaths: %s" % missing[:3])
    hsan = [n for n in content if n.endswith(".hsan")]
    jsons = {os.path.splitext(os.path.basename(n))[0]
             for n in content if n.startswith("manifests/") and n.endswith(".json")}
    if len(hsan) == 1:
        entries = json.loads(content[hsan[0]].decode("utf-8"))["Entries"]
        urns = {e["Attributes"]["ManifestUrn"].rsplit(":", 1)[1] for e in entries.values()}
        if urns != jsons:
            problems.append("hsan/manifest mismatch")
        for e in entries.values():
            if RS1_KEY in e["Attributes"]:
                problems.append("DLCRS1Key still present")
    else:
        problems.append("hsan count %d" % len(hsan))
    if "appid.appid" not in content:
        problems.append("no appid.appid")
    return problems


def find_downloader():
    for name in ("DepotDownloader", "depotdownloader"):
        path = shutil.which(name)
        if path:
            return "depotdownloader", path
    path = shutil.which("steamcmd")
    if path:
        return "steamcmd", path
    return None, None


def run_downloader(tool, path, username, dest_dir):
    if tool == "depotdownloader":
        # downloads just the depot; prompts for password/2FA on the terminal
        # (or use -qr for QR login with the Steam mobile app)
        cmd = [path, "-app", STEAM_APP_ID, "-depot", RS1_DEPOT_ID,
               "-dir", dest_dir, "-username", username]
    else:
        # steamcmd needs the depot's current manifest id
        probe = subprocess.run(
            [path, "+login", username, "+app_info_update", "1",
             "+app_info_print", STEAM_APP_ID, "+quit"],
            capture_output=True, text=True)
        m = re.search(r'"%s"\s*\{.*?"manifest"\s*"(\d+)"' % RS1_DEPOT_ID,
                      probe.stdout, re.S)
        if not m:
            raise RuntimeError(
                "could not find manifest for depot %s in app_info output "
                "(login failed?)" % RS1_DEPOT_ID)
        cmd = [path, "+@sSteamCmdForcePlatformType", "windows",
               "+login", username, "+force_install_dir", dest_dir,
               "+download_depot", STEAM_APP_ID, RS1_DEPOT_ID, m.group(1),
               "+quit"]
    print("Running: %s" % " ".join(cmd))
    return subprocess.run(cmd).returncode


def find_pack_file(root):
    for dirpath, _, filenames in os.walk(root):
        if DEFAULT_PACK in filenames:
            return os.path.join(dirpath, DEFAULT_PACK)
    return None


def fetch_pack(dest_path):
    """Download dlc/rs1compatibilitydlc_p.psarc from Steam using the user's
    own account (depot RS1_DEPOT_ID of app STEAM_APP_ID, ~32 MB). Returns
    True on success. A failed download is almost always a licensing issue
    (account does not own RS1/RS1 DLC), which we report friendly."""
    print()
    print("The tool can download the pack directly from Steam: depot %s of" % RS1_DEPOT_ID)
    print("app %s (~32 MB, Windows version). Steam checks server-side that" % STEAM_APP_ID)
    print("your account owns Rocksmith 2011 / its DLC before serving it.")
    tool, path = find_downloader()
    if tool is None:
        print()
        print("No Steam downloader found. Install one of:")
        print("  brew tap steamre/tools && brew install depotdownloader   (recommended)")
        print("  brew install steamcmd")
        print("Then run this script again, or copy %s manually from a" % DEFAULT_PACK)
        print("Windows Steam install: steamapps/common/Rocksmith2014/dlc/")
        return False
    username = ask("Your Steam username", "")
    if not username:
        return False
    tmpdir = tempfile.mkdtemp(prefix="rs1depot_")
    print("Downloading into %s ..." % tmpdir)
    print("(the downloader may ask for your Steam password / 2FA code -")
    print(" that goes straight to Steam, we never see or store it)")
    try:
        rc = run_downloader(tool, path, username, tmpdir)
    except Exception as e:
        print("download error: %s" % e)
        rc = 1
    found = find_pack_file(tmpdir)
    if rc != 0 or not found:
        print()
        print("The download did not produce %s." % DEFAULT_PACK)
        print("Most likely your Steam account is not licensed for the RS1")
        print("compatibility pack - you need to own Rocksmith 2011 and/or its")
        print("DLC (the RS1 import tool). Buy/own it on this account and retry,")
        print("or copy the file manually from a Windows Steam install:")
        print("  steamapps/common/Rocksmith2014/dlc/%s" % DEFAULT_PACK)
        shutil.rmtree(tmpdir, ignore_errors=True)
        return False
    flags, platform = read_source(found)
    if platform != "pc":
        print("downloaded file is not a PC pack (detected platform: %s)" % platform)
        shutil.rmtree(tmpdir, ignore_errors=True)
        return False
    shutil.copy(found, dest_path)
    shutil.rmtree(tmpdir, ignore_errors=True)
    print("Saved %s (%d bytes)" % (dest_path, os.path.getsize(dest_path)))
    return True


def print_next_steps(outdir, count):
    print()
    print("Done! %d packages written to %s" % (count, os.path.abspath(outdir)))
    print()
    print("Next steps:")
    print("  1. Copy the *_m.psarc files into the dlc folder of your Rocksmith 2014")
    print("     install, e.g.:")
    print("       .../steamapps/common/Rocksmith2014/dlc/")
    print("  2. Make sure rs1compatibilitydlc_m.psarc is NOT in that folder")
    print("     (move it aside if it is).")
    print("  3. Fully quit Steam (Cmd+Q) and relaunch it, logged into the Steam")
    print("     account that owns the Rocksmith 2011 DLC.")
    print("  4. Start Rocksmith 2014 Remastered (with the RSBypass patch applied)")
    print("     and check the UNFILTERED song list - the RS1 songs appear under")
    print('     the "Rocksmith" label, not "Rocksmith 2014".')
    print()


def main():
    print("Rocksmith 2011 DLC -> Rocksmith 2014 Remastered (Mac) converter")
    print("=================================================================")
    print()
    try:
        import rocksmith  # noqa: F401
    except ImportError:
        raise SystemExit("The pyrocksmith library is not installed.\n"
                         "Run:  pip install -r requirements.txt")

    default_pack = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PACK
    if os.path.exists(default_pack):
        pack_path = default_pack
        print("Using %s" % pack_path)
    else:
        mode = ask("No %s here - download it from Steam, or provide a path?"
                   " (download/have)" % DEFAULT_PACK, "download")
        if mode.lower().startswith("d"):
            if not fetch_pack(default_pack):
                pack_path = ask("Path to your %s" % DEFAULT_PACK, default_pack)
                if not os.path.exists(pack_path):
                    raise SystemExit("error: file not found: %s" % pack_path)
            else:
                pack_path = default_pack
        else:
            pack_path = ask("Path to your %s" % DEFAULT_PACK, default_pack)
            if not os.path.exists(pack_path):
                raise SystemExit("error: file not found: %s" % pack_path)
    outdir = ask("Output folder", DEFAULT_OUT)

    print()
    print("Reading %s ..." % pack_path)
    content = load_pack(pack_path)

    groups, shared = {}, {}
    for name, data in content.items():
        k = song_key(name)
        if k is None:
            shared[name] = data
        else:
            groups.setdefault(k, {})[name] = data
    print("Found %d songs, %d files total." % (len(groups), len(content)))

    scope = ask("Convert ALL songs, or only some for testing? (all / names)", "all")
    if scope.lower() != "all":
        wanted = {w.strip().lower() for w in scope.split(",") if w.strip()}
        selected = {k: v for k, v in groups.items() if k.lower() in wanted}
        missing = wanted - {k.lower() for k in selected}
        if missing:
            print("warning: not found in pack: %s" % ", ".join(sorted(missing)))
        if not selected:
            raise SystemExit("error: none of those songs are in the pack")
        groups = selected
        print("Converting %d selected songs." % len(groups))

    os.makedirs(outdir, exist_ok=True)
    print("Writing packages to %s ..." % os.path.abspath(outdir))
    failures = []
    done = 0
    for key in sorted(groups):
        out, pkg, narr = build_package(groups, shared, key, outdir)
        done += 1
        problems = check_package(out, pkg)
        if problems:
            failures.append((key, problems))
            print("  [%d/%d] %-30s FAILED: %s" % (done, len(groups), key, problems[:2]))
        else:
            print("  [%d/%d] %-30s ok (%d arrangements, %d bytes)"
                  % (done, len(groups), key, narr, os.path.getsize(out)))

    if failures:
        print()
        print("%d packages FAILED verification:" % len(failures))
        for key, problems in failures:
            print("  %s: %s" % (key, problems))
        raise SystemExit(1)
    print_next_steps(outdir, done)


if __name__ == "__main__":
    main()
