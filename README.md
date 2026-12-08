# Rocksmith 2011 songs in Rocksmith 2014 Remastered on Mac

Rocksmith 2011 was never released for Mac, so Steam never delivers the Mac
version of the RS1 compatibility pack to Mac players. This tool converts the
**PC** version of that pack (`rs1compatibilitydlc_p.psarc`) into per-song Mac
packages (`*_m.psarc`) that Rocksmith 2014 Remastered on macOS will load, so you
can play the RS1 songs you legally own.

The pack itself is copyrighted and **not included** — you provide your own
copy (see below).

The code in this repository is released into the public domain under the
[Unlicense](https://unlicense.org/) (see `UNLICENSE`). The game files you
convert remain yours and are not distributed here.

## What you need

- A Mac with Rocksmith 2014 Remastered installed via Steam
- The [RSBypass](https://github.com/aik002/RSBypass) patch applied to the game
  (`RUN_PATCH_RS.command`)
- A Steam account that owns Rocksmith 2011 and/or its DLC (the RS1 import
  tool) — Steam only serves the pack to licensed accounts
- Python 3.10+ with pip
- To let the tool download the pack for you (no Windows machine needed):
  `brew tap steamre/tools && brew install depotdownloader` (recommended) or
  `brew install steamcmd`

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Getting `rs1compatibilitydlc_p.psarc`

The pack is copyrighted, so it is never shipped with this tool. Three ways to
get it:

1. **Automatic (recommended):** when you run the converter and the file isn't
   next to the script yet, choose `download`. The tool downloads just the
   Windows depot that contains the pack (Steam app 221680, depot 221681,
   ~32 MB) using **your own Steam login** — DepotDownloader will ask for your
   password/2FA on the terminal (or start it with `-qr` yourself for QR login
   via the Steam mobile app); steamcmd prompts the same way. Nothing is
   stored by this tool. If the download fails, it's almost always because the
   Steam account isn't licensed for the RS1 compatibility pack — own Rocksmith
   2011 / its DLC on that account and retry.
2. **From a Windows PC or VM:** install Rocksmith 2014 there with Steam; for
   accounts that own RS1 DLC the pack appears in
   `steamapps/common/Rocksmith2014/dlc/rs1compatibilitydlc_p.psarc` — copy that
   file next to the script.
3. **Manually with steamcmd** (macOS/Linux, no Windows needed):
   ```bash
   steamcmd +@sSteamCmdForcePlatformType windows +login <user> \
     +force_install_dir ./rs2014win +download_depot 221680 221681 <manifest> +quit
   ```
   Get the current `<manifest>` id from <https://steamdb.info/depot/221681/>.
   (Using `+app_update 221680 validate` instead downloads the whole Windows
   game — much bigger.)

## Run

```bash
python3 convert_rs1_pack.py
```

Answer the questions (press Enter for the defaults; you can convert just a few
songs first to test). The finished packages are written to `out/rs1_mac/`.

## Install into the game

1. Copy all `out/rs1_mac/*_m.psarc` files into the `dlc` folder of your
   Rocksmith 2014 install, e.g.
   `.../steamapps/common/Rocksmith2014/dlc/`
2. If `rs1compatibilitydlc_m.psarc` is in that folder, move it aside first
3. Fully quit Steam (Cmd+Q) and relaunch it, **logged into the Steam account
   that owns the RS1 DLC**
4. Start Rocksmith 2014 Remastered and check the **unfiltered** song list —
   the RS1 songs appear under the "Rocksmith" label, not "Rocksmith 2014"

## Troubleshooting

- Songs don't appear: make sure Steam is running and logged into the owning
  account when the game launches, that the RSBypass patch is applied
  (`libRSBypass.dylib` present in `Rocksmith2014.app/Contents/MacOS/`), and
  that you're looking at the unfiltered list / "Rocksmith" section.
- If your CDLC still shows up, the dlc folder is being scanned correctly and
  the issue is elsewhere.

---

## Dev notes

- How it works: `convert_rs1_pack.py` parses the flat multi-song psarc with
  [pyrocksmith](https://github.com/0x0L/rocksmith), converts the PC layout to
  Mac, then splits the pack into one psarc per song (grouped by filename
  prefix). Each package's `songs_dlc_<song>.hsan` and `<song>_aggregategraph.nt`
  are filtered down to just that song, and the manifests are moved into a
  per-song `manifests/songs_dlc_<song>/` folder with `DLCKey` set to the song
  id and `DLCRS1Key` removed, while `appid.appid` stays at 221680 — exactly the
  shape of CDLC packs that the Mac game verifiably loads. No audio conversion
  is needed: RS1 song audio already ships inside the base game's `songs.psarc`.
- Every written package is verified before being reported as ok (platform is
  `mac`, all aggregategraph relpaths resolve inside the archive, hsan entries
  match the manifest jsons).
- `*.psarc` and `out/` are gitignored; no copyrighted material is shipped.
- The optional download step shells out to DepotDownloader (preferred) or
  steamcmd, fetching only depot 221681 of app 221680 into a temp dir with the
  user's own Steam session; a failed/absent download is reported as a likely
  missing RS1 license. Passwords/2FA are entered at the downloader's own
  prompt and never handled or stored by this script.
- Optional: `python3 convert_rs1_pack.py path/to/rs1compatibilitydlc_p.psarc`
  skips the pack question.
