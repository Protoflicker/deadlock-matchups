# python build.py install    build with your settings.ini and put it into the game
# python build.py package    build/Matchups.zip for a release
import configparser
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
import zlib

import stats
import vpk

NAME = "Matchups"
AUTHOR = "Protoflicker"
VERSION = "0.9.1"
REPO = "https://github.com/Protoflicker/deadlock-matchups"
PAGE = "https://protoflicker.github.io/deadlock-matchups/live-2.html"  # docs/live-2.html, has to be https

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
BUILD = os.path.join(HERE, "build")
VPK = "matchups_dir.vpk"

LAYOUT = "panorama/layout/citadel_hud_pregame_countdown.vxml_c"
SCRIPT = "panorama/scripts/matchups.vts_c"
SAMPLE = "panorama/scripts/async.vts_c"
# name tag for Grimoire: https://github.com/Slush97/grimoire/blob/main/docs/vpk-modinfo-spec.md
TAG, RECORD = "addoninfo.txt", "modinfo.json"
OWN = {LAYOUT, SCRIPT, TAG, RECORD}

# The one game file the mod replaces, and its crc. After a game update that touches it the new one
# comes from GameTracking.
KNOWN = 0xFF3045EF
COUNTDOWN = """<root>
	<styles>
		<include src="s2r://panorama/styles/citadel_base_styles.vcss" />
		<include src="s2r://panorama/styles/citadel_hud_pregame_countdown.vcss" />
	</styles>
	<CitadelPregameCountdown hittest="false" hittestchildren="false">
		<Panel id="PausedGameContainer" class="Hidden">
			<Panel id="GameCountdown">
				<Label id="PausedCountdownLabel" hittest="false" hittestchildren="false" />
				<Label id="PausedLabel" class="PausedText align_center" text="{s:paused_text}" />
			</Panel>
		</Panel>
	</CitadelPregameCountdown>
</root>
"""
TRACKED = ("https://raw.githubusercontent.com/SteamTracking/GameTracking-Deadlock/master/"
           "game/citadel/pak01_dir/panorama/layout/citadel_hud_pregame_countdown.xml")


class Problem(Exception):
    pass


# ---- the game folder

def steam_folders():
    found = []
    try:
        import winreg
        for place, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(place, key) as k:
                    found.append(winreg.QueryValueEx(k, "SteamPath" if place == winreg.HKEY_CURRENT_USER else "InstallPath")[0])
            except OSError:
                continue
    except ImportError:
        found.append(os.path.expanduser("~/.local/share/Steam"))
    libraries = []
    for folder in found:
        try:
            with open(os.path.join(folder, "steamapps", "libraryfolders.vdf"), encoding="utf-8") as f:
                libraries += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            continue
    return list(dict.fromkeys(found + libraries))


def game_folder(chosen):
    places = [chosen] if chosen else [os.path.join(p, "steamapps", "common", "Deadlock") for p in steam_folders()]
    for place in places:
        for tail in ("", os.path.join("game", "citadel")):
            folder = os.path.join(place, tail)
            if os.path.exists(os.path.join(folder, "pak01_dir.vpk")) and os.path.exists(os.path.join(folder, "gameinfo.gi")):
                return os.path.normpath(folder)
    raise Problem("Deadlock wasn't found. Write its folder into settings.ini, after \"game =\".")


def running():
    if os.name != "nt":
        return False
    listing = subprocess.run(["tasklist", "/FI", "IMAGENAME eq deadlock.exe", "/NH"], capture_output=True, text=True).stdout
    return "deadlock.exe" in listing.lower()


def mod_files(citadel):
    folders = [os.path.join(citadel, f) for f in ("grimoire", "addons")] + sorted(glob.glob(os.path.join(citadel, "addons[1-9]")))
    return [path for folder in folders for path in sorted(glob.glob(os.path.join(folder, "*_dir.vpk")))]


def is_mine(path):
    try:
        files = set(vpk.Vpk(path).files)
    except (OSError, ValueError):
        return False
    return SCRIPT in files and files <= OWN


def installed(citadel):
    off = glob.glob(os.path.join(citadel, "addons", ".disabled", "*_dir.vpk"))  # switched off in Grimoire
    return [p for p in mod_files(citadel) + off if is_mine(p)]


# ---- settings.ini

def settings():
    reader = configparser.ConfigParser(inline_comment_prefixes=("#",))
    reader.read(os.path.join(HERE, "settings.ini"), encoding="utf-8-sig")
    return dict(reader["matchups"]) if reader.has_section("matchups") else {}


def own_heroes(text, heroes):
    if not text.strip():
        return None
    plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    known = {plain(h["name"]): h["id"] for h in heroes}
    wanted = [w for w in text.split(",") if w.strip()]
    wrong = [w.strip() for w in wanted if plain(w) not in known]
    if wrong:
        raise Problem("Unknown hero in settings.ini: %s" % ", ".join(wrong))
    return [known[plain(w)] for w in wanted]


def chosen_rank(text):
    word = text.strip().lower()
    if word in ("", "auto"):
        return 0
    names = [r.lower() for r in stats.RANKS]
    if word not in names:
        raise Problem("Unknown rank in settings.ini: %s. Use auto or one of %s." % (text.strip(), ", ".join(stats.RANKS)))
    return names.index(word) + 1


# ---- the mod file

def countdown_text(stock):
    if zlib.crc32(stock) == KNOWN:
        return COUNTDOWN
    print("The countdown layout of the game changed, loading the new one")
    request = urllib.request.Request(TRACKED, headers={"User-Agent": "DeadlockMatchups"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        text = answer.read().decode("utf-8")
    text = re.sub(r"^\s*<!--.*?-->\s*", "", text, flags=re.S)
    if "<CitadelPregameCountdown" not in text or "<scripts>" in text:
        raise Problem("The countdown layout of the game changed too much, the mod needs an update.")
    return text


def with_script(xml):
    line = '\t<scripts>\n\t\t<include src="s2r://%s" />\n\t</scripts>\n' % SCRIPT.replace("_c", "")
    return xml.replace("\t</styles>\n", "\t</styles>\n" + line, 1)


def shown_names(citadel, mods=True):
    # hero names in every language, and the ones from installed mods that rename heroes
    found = {}

    def add(data):
        for encoding in ("utf-8-sig", "utf-16"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeError:
                text = ""
        for hero, name in re.findall(r'^\s*"(hero_[a-z0-9_]+):n"\s+"([^"]+)"', text, flags=re.M):
            if not hero.endswith("_search"):
                found.setdefault(hero, set()).add(re.sub(r"#\|\w+\|#", "", name))

    for path in glob.glob(os.path.join(citadel, "resource", "localization", "citadel_gc_hero_names", "*.txt")):
        with open(path, "rb") as f:
            add(f.read())
    for path in mod_files(citadel) if mods else ():
        try:
            mod = vpk.Vpk(path)
            for name in mod.files:
                if "citadel_gc_hero_names" in name:
                    add(mod.read(name))
        except (OSError, ValueError, IndexError):
            continue
    return found


def tagged(files):
    plain = vpk.packed(files)
    same = {"sha256": hashlib.sha256(plain).hexdigest(), "size": len(plain), "crc32": "%08x" % zlib.crc32(plain)}
    now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    lines = (("addonversion", VERSION), ("addontitle", NAME), ("addonauthor", AUTHOR), ("sourceUrl", REPO), ("buildDate", now),
             ("originalSha256", same["sha256"]), ("originalSize", same["size"]), ("originalCrc32", same["crc32"]), ("modinfoVersion", 1))
    record = {
        "format": "vpk-modinfo", "schemaVersion": 1, "kind": "mod",
        "writtenBy": {"tool": "deadlock-matchups", "version": VERSION}, "writtenAt": now, "firstImprintedAt": now,
        "game": {"name": "Deadlock", "steamAppId": 1422450, "gameBananaGameId": 20948},
        "identity": same, "title": NAME, "author": AUTHOR,
        "description": "Hero suggestions for the waiting area of a ranked match, for your rank and the line-up in front of you.",
        "source": {"url": REPO},
    }
    return dict(files, **{
        TAG: ('"AddonInfo"\n{\n%s}\n' % "".join('    %s "%s"\n' % line for line in lines)).encode(),
        RECORD: (json.dumps(record, indent=2) + "\n").encode(),
    })


def make(chosen, everyone=False):
    citadel = game_folder(chosen.get("game", ""))
    data = stats.build(CACHE)
    account = stats.account_number(chosen.get("steam_id", ""))
    names = shown_names(citadel, mods=not everyone)
    shown = {
        "packed": stats.pack(data),
        "names": {hero: sorted(found) for hero, found in sorted(names.items())},
        "files": {},  # portraits with an unusual file name
        "change": stats.CHANGE, "changeOthers": stats.CHANGE_OTHERS, "experience": stats.EXPERIENCE,
        "games": stats.games_per_hero(CACHE, account) if account else None,
        "mine": own_heroes(chosen.get("heroes", ""), data["heroes"]),
        "note": chosen.get("note", "yes").strip().lower() != "no",
        "rank": chosen_rank(chosen.get("rank", "")),
        "page": PAGE,
    }

    game = vpk.Vpk(os.path.join(citadel, "pak01_dir.vpk"))
    for name in (LAYOUT, SAMPLE):
        if name not in game:
            raise Problem("%s is gone from the game, the mod needs an update." % name)
    missing = []
    for h in data["heroes"]:
        files = ["%s_%s" % (h["picture"], end) for end in ("sm_psd", "sm_png", "mm_psd")]
        found = next((f for f in files if "panorama/images/heroes/%s.vtex_c" % f in game), None)
        if not found:
            missing.append(h["name"])
        elif found != files[0]:
            shown["files"][h["class"]] = found
    if missing:
        print("No portrait in the game for " + ", ".join(missing))

    with open(os.path.join(HERE, "matchups.js"), encoding="utf-8") as f:
        code = "{\nconst DATA = " + json.dumps(shown, separators=(",", ":")) + ";\n" + f.read() + "}\n"
    stock = game.read(LAYOUT)
    os.makedirs(BUILD, exist_ok=True)
    vpk.write(os.path.join(BUILD, VPK), tagged({
        LAYOUT: vpk.layout(with_script(countdown_text(stock)), stock),
        SCRIPT: vpk.script(code, game.read(SAMPLE)),
    }))
    with open(os.path.join(BUILD, "numbers.json"), "w", encoding="utf-8") as f:
        json.dump(shown, f)
    print("Built from %s ranked matches, %d heroes" % (format(data["matches"], ","), len(data["heroes"])))
    return citadel


def package(chosen):
    make({"game": chosen.get("game", "")}, everyone=True)
    target = os.path.join(BUILD, "Matchups.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(BUILD, VPK), "pak61_dir.vpk")
    print(target)
    return target


def install(chosen):
    if running():
        raise Problem("Close Deadlock first.")
    citadel = make(chosen)
    with open(os.path.join(citadel, "gameinfo.gi"), encoding="utf-8", errors="replace") as f:
        paths = f.read()
    if not re.search(r"^\s*Game\s+\"?citadel[/\\]addons", paths, flags=re.M | re.I):
        raise Problem("Deadlock isn't set up for mods. Let Grimoire do that, or put this line first under SearchPaths "
                      "in %s: Game citadel/addons" % os.path.join(citadel, "gameinfo.gi"))
    addons = os.path.join(citadel, "addons")
    os.makedirs(addons, exist_ok=True)
    for path in mod_files(citadel):
        try:
            if not is_mine(path) and LAYOUT in vpk.Vpk(path):
                print("%s changes the same file, only one of the two will work" % os.path.basename(path))
        except (OSError, ValueError):
            continue
    old = installed(citadel)
    if old:
        target = old[0]
    else:
        start = int(re.sub(r"\D", "", chosen.get("number", "")) or 61)
        free = [n for n in list(range(start, 100)) + list(range(1, start))
                if not os.path.exists(os.path.join(addons, "pak%02d_dir.vpk" % n))]
        if not free:
            raise Problem("All 99 pak numbers are taken.")
        target = os.path.join(addons, "pak%02d_dir.vpk" % free[0])
    shutil.copyfile(os.path.join(BUILD, VPK), target)
    print("Installed as %s" % target)
    if os.path.basename(os.path.dirname(target)) == ".disabled":
        print("It is switched off in Grimoire.")


if __name__ == "__main__":
    actions = {"install": install, "package": package}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        sys.exit("python build.py install|package")
    try:
        actions[sys.argv[1]](settings())
    except (Problem, OSError) as e:
        sys.exit(str(e))
