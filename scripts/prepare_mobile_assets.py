#!/usr/bin/env python3
"""Build the reduced SuperTuxKart data set for the single-APK mobile build.

Copies 8 tracks, 8 karts and everything they really reference, repairs the
Grand Prix files, shrinks textures and audio, and writes the files.txt list
that the engine needs to unpack the data on the first launch.

Needs: Python 3.9+, Pillow, ffmpeg, pngquant, optipng.

  python3 scripts/prepare_mobile_assets.py --code stk-code \
      --assets stk-assets --out app/src/main/assets --version 1.5.90
"""
import argparse
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

TRACKS = ["stk_enterprise", "abyss", "black_forest", "cocoa_temple",
          "cornfield_crossing", "gran_paradiso_island", "hacienda", "minigolf"]
KARTS = ["tux", "nolok", "gnu", "wilber", "pidgin", "hexley", "konqi",
         "sara_the_racer"]
# Not selectable as race tracks, but the engine starts them unconditionally:
# the podium scenes at the end of every Grand Prix and the tutorial that is
# offered to every new player. Without them these menu actions fail.
SUPPORT_SCENES = ["gpwin", "gplose", "tutorial"]

GP_LENGTH = 4            # tracks per repaired Grand Prix
TRACK_TEXTURE_MAX = 512
PROP_TEXTURE_MAX = 256
SFX_BITRATE = "48k"
MUSIC_BITRATE = "80k"

IMAGE_EXT = (".png", ".jpg", ".jpeg")
TEXT_EXT = (".xml", ".as", ".music", ".frag", ".vert", ".glsl", ".comp",
            ".stkgui", ".challenge", ".txt")
# File names can contain spaces, but some attributes are lists of names that are
# separated by spaces (skyboxes), so both ways to read them are collected
IMAGE_RES = (re.compile(r"[\w\-+.()]+\.(?:png|jpe?g)", re.I),
             re.compile(r"[\w\-+.() ]+\.(?:png|jpe?g)", re.I))
MUSIC_RE = re.compile(r"[\w\-+.() ]+\.music", re.I)

DATA_BLACKLIST = {"supertuxkart.icns", "supertuxkart.desktop",
                  "supertuxkart.git", "optimize_data.sh",
                  "SuperTuxKart-Info.plist", "SuperTuxKart-Info-iOS.plist",
                  "net.supertuxkart.SuperTuxKart.metainfo.xml"}


def die(message):
    sys.exit("prepare_mobile_assets: error: " + message)


def image_names(text):
    return {base_lower(n) for regex in IMAGE_RES for n in regex.findall(text)}


def read_text(path):
    return path.read_text(encoding="utf-8", errors="replace")


# ----------------------------------------------------------------------------
# Copying

def copy_dir(src, dst):
    if not src.is_dir():
        die("missing directory " + str(src))
    shutil.copytree(src, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(".*", "*~",
                                                  "__pycache__"))


def copy_engine_data(code, data):
    copy_dir(code / "data", data)
    for path in data.iterdir():
        if path.name in DATA_BLACKLIST or \
                re.match(r"supertuxkart_\d+\.(png|jpg)$", path.name):
            path.unlink()


def remove_emoji_font(data):
    """The colour emoji font needs 10 MB and is only used for chat and player
    names. An empty attribute disables it, see SkinConfig in skin.cpp."""
    config = data / "stk_config.xml"
    text, count = re.subn(r'color-emoji-ttf="[^"]*"', 'color-emoji-ttf=""',
                          config.read_text(encoding="utf-8"))
    if count != 1:
        die("color-emoji-ttf not found in stk_config.xml")
    config.write_text(text, encoding="utf-8")
    (data / "ttf" / "NotoColorEmoji.ttf").unlink()


def copy_libraries(assets, data):
    """Copies library objects used by the scenes, including nested ones."""
    known = {p.name for p in (assets / "library").iterdir() if p.is_dir()}
    done = set()
    todo = list((data / "tracks").rglob("*"))
    while todo:
        path = todo.pop()
        if path.suffix not in (".xml", ".as"):
            continue
        # Any mention counts, scripts can create library objects as well
        for name in set(re.findall(r"\w+", read_text(path))) & known:
            if name in done:
                continue
            done.add(name)
            copy_dir(assets / "library" / name, data / "library" / name)
            todo.extend((data / "library" / name).rglob("*"))
    return done


def copy_music(assets, data):
    """Copies the music of the tracks and of the menus."""
    available = {p.name: p for p in (assets / "music").iterdir()}
    wanted = {"win_theme.music"}
    sources = [data / "stk_config.xml"]
    sources += [p for p in (data / "tracks").rglob("*")
                if p.suffix in (".xml", ".as")]
    for path in sources:
        for name in MUSIC_RE.findall(read_text(path)):
            wanted.add(name.strip())
    out = data / "music"
    out.mkdir()
    for name in sorted(wanted):
        if name not in available:
            continue        # stored in the directory of the track itself
        shutil.copy2(available[name], out / name)
        for ogg in re.findall(r'"([^"]+\.ogg)"', read_text(available[name])):
            if ogg not in available:
                die("%s refers to missing %s" % (name, ogg))
            shutil.copy2(available[ogg], out / ogg)
    if "licenses.txt" in available:
        shutil.copy2(available["licenses.txt"], out / "licenses.txt")


# ----------------------------------------------------------------------------
# Shared textures

def spm_textures(path):
    """Reads the texture names from the header of a .spm model."""
    blob = path.read_bytes()
    if blob[:2] != b"SP":
        return set()
    names = set()
    count, = struct.unpack_from("<H", blob, 28)
    pos = 30
    for _ in range(count * 2):
        size = blob[pos]
        pos += 1
        if size:
            names.add(blob[pos:pos + size].decode("utf-8", "replace"))
        pos += size
    return names


def base_lower(name):
    return re.split(r"[/\\]", name.strip())[-1].lower()


def copy_textures(code, assets, data):
    """Copies the shared textures that are referenced by anything in the
    package and drops the materials of all the others."""
    needed = set()
    for path in data.rglob("*"):
        if path.suffix == ".spm":
            needed |= {base_lower(n) for n in spm_textures(path)}
        elif path.suffix in TEXT_EXT:
            needed |= image_names(read_text(path))
    for path in (code / "src").rglob("*.?pp"):
        needed |= image_names(read_text(path))

    src = assets / "textures"
    # The names of the item icons are put together at runtime
    needed |= {p.name.lower() for p in src.glob("icon-*")}
    dst = data / "textures"
    files = [p for p in src.rglob("*") if p.is_file()]
    material_files = [p for p in files if p.name == "materials.xml"]
    trees = {p: ET.parse(p) for p in material_files}

    # Normal, gloss and mask maps are only named by the material
    changed = True
    while changed:
        changed = False
        for tree in trees.values():
            for node in tree.getroot():
                if base_lower(node.get("name", "")) not in needed:
                    continue
                for element in node.iter():
                    for value in element.attrib.values():
                        name = base_lower(value)
                        if name.endswith(IMAGE_EXT) and name not in needed:
                            needed.add(name)
                            changed = True

    kept = skipped = 0
    for path in files:
        if path in trees:
            continue
        if path.suffix.lower() in IMAGE_EXT and path.name.lower() not in needed:
            skipped += 1
            continue
        kept += 1
        target = dst / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    present = {p.name.lower() for p in data.rglob("*")
               if p.suffix.lower() in IMAGE_EXT}
    for path, tree in trees.items():
        root = tree.getroot()
        for node in list(root):
            if base_lower(node.get("name", "")) not in present:
                root.remove(node)
        target = dst / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        tree.write(target, encoding="utf-8", xml_declaration=True)
    return kept, skipped


def make_noise_texture(path, size=256, cells=16):
    """Writes a seamless gradient noise texture.

    The engine loads stk_noise_simplex.png for the speed streaks and quits if
    it is missing. The published stk-assets archive is older than that code and
    doesn't have the file, so an equivalent one is generated."""
    rng = random.Random(1)
    angles = [[rng.uniform(0, 2 * math.pi) for _ in range(cells)]
              for _ in range(cells)]
    step = cells / size
    values = []
    for py in range(size):
        y0 = int(py * step)
        fy = py * step - y0
        sy = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
        for px in range(size):
            x0 = int(px * step)
            fx = px * step - x0
            sx = fx * fx * fx * (fx * (fx * 6 - 15) + 10)

            def corner(dx, dy):
                angle = angles[(y0 + dy) % cells][(x0 + dx) % cells]
                return math.cos(angle) * (fx - dx) + math.sin(angle) * (fy - dy)
            top = corner(0, 0) * (1 - sx) + corner(1, 0) * sx
            bottom = corner(0, 1) * (1 - sx) + corner(1, 1) * sx
            values.append(top * (1 - sy) + bottom * sy)
    low, high = min(values), max(values)
    image = Image.new("L", (size, size))
    image.putdata([round((v - low) / (high - low) * 255) for v in values])
    image.convert("RGB").save(path)


# ----------------------------------------------------------------------------
# Grand Prix, challenges, replays

def fix_grand_prix(data):
    """Removes missing tracks from every Grand Prix and fills the gaps with the
    least used packaged tracks. The engine silently drops a Grand Prix with a
    missing track, which would leave none at all."""
    gp_dir = data / "grandprix"
    used = dict.fromkeys(TRACKS, 0)
    grand_prix = []
    for path in sorted(gp_dir.glob("*.grandprix")):
        root = ET.parse(path).getroot()
        rows, seen = [], set()
        for node in root.findall("track"):
            ident = node.get("id")
            if ident in used and ident not in seen:
                seen.add(ident)
                rows.append((ident, node.get("laps", "3"),
                             node.get("reverse", "false")))
                used[ident] += 1
        grand_prix.append((path, root.get("name"), rows))

    for path, name, rows in grand_prix:
        while len(rows) < GP_LENGTH:
            have = {row[0] for row in rows}
            ident = min((t for t in TRACKS if t not in have),
                        key=lambda t: (used[t], TRACKS.index(t)))
            used[ident] += 1
            rows.append((ident, "3", "false"))
        root = ET.Element("supertuxkart_grand_prix", name=name)
        for ident, laps, reverse in rows:
            ET.SubElement(root, "track", id=ident, laps=laps, reverse=reverse)
        ET.indent(root, "    ")
        ET.ElementTree(root).write(path, encoding="utf-8",
                                   xml_declaration=True)
        print("  %-32s %s" % (path.name, ", ".join(r[0] for r in rows)))


def drop_unusable_entries(data):
    """Removes challenges and ghost replays of missing tracks or karts."""
    tracks = set(TRACKS + SUPPORT_SCENES)
    removed = 0
    for path in (data / "challenges").glob("*.challenge"):
        node = ET.parse(path).getroot().find("track")
        if node is not None and node.get("id") not in tracks:
            path.unlink()
            removed += 1
    for path in (data / "replay").glob("*.replay"):
        head = path.open(encoding="utf-8", errors="replace").read(4096)
        track = re.search(r"^track: (\S+)", head, re.M)
        karts = re.findall(r"^kart: (\S+)", head, re.M)
        if not track or track.group(1) not in tracks or \
                any(k not in KARTS for k in karts):
            path.unlink()
            removed += 1
    return removed


# ----------------------------------------------------------------------------
# Images

# solid.frag and normalmap.frag only read alpha to change the hue of colorizable
# materials, so it can be removed from all other textures of these shaders.
OPAQUE_SHADERS = {"solid", "normalmap", "normal_map"}
# These use alpha as transparency, the colour below it is never visible.
TRANSPARENT_SHADERS = {"alphatest", "alphablend", "additive", "grass",
                       "unlit", "ghost"}


class TextureInfo:
    """What the materials and models tell about the textures."""

    def __init__(self, data):
        self.normal_maps = set()     # vectors instead of colours
        self.unused_alpha = set()    # alpha is never read
        self.transparent = set()     # alpha is transparency
        self.on_tracks = set()       # part of a track or kart, not of a prop
        in_material, in_text, in_models, other = set(), set(), set(), set()

        for path in data.rglob("*"):
            if path.suffix == ".spm":
                in_models |= {base_lower(n) for n in spm_textures(path)}
            elif path.suffix in TEXT_EXT and path.name != "materials.xml":
                in_text |= image_names(read_text(path))
        for path in data.rglob("materials.xml"):
            for node in ET.parse(path).getroot().iter("material"):
                name = base_lower(node.get("name", ""))
                in_material.add(name)
                for key, value in node.attrib.items():
                    if key in ("normal-map", "tex-layer-3"):
                        self.normal_maps.add(base_lower(value))
                    elif key != "name" and value.lower().endswith(IMAGE_EXT):
                        other.add(base_lower(value))
                shader = node.get("shader") or \
                    {"blend": "alphablend", "test": "alphatest",
                     "coverage": "alphatest", "additive": "additive"}.get(
                         node.get("compositing"))
                if shader is None:
                    # Old attributes, see Material::Material
                    old = any(node.get(k, "N")[:1].upper() in "YT"
                              for k in ("additive", "transparency", "alpha"))
                    shader = "alphablend" if old else "solid"
                if node.get("colorizable", "N")[:1].upper() in "YT" or \
                        node.get("mask"):
                    other.add(name)
                elif shader in OPAQUE_SHADERS:
                    self.unused_alpha.add(name)
                elif shader in TRANSPARENT_SHADERS:
                    self.transparent.add(name)
                else:
                    other.add(name)
        # Models use the solid shader for textures without a material
        self.unused_alpha |= in_models - in_material - in_text
        # Textures with several purposes are left alone
        self.unused_alpha -= self.transparent | other
        self.transparent -= other
        for top in ("tracks", "karts"):
            for path in (data / top).rglob("*"):
                if path.suffix == ".spm":
                    names = spm_textures(path)
                elif path.suffix == ".xml":
                    names = image_names(read_text(path))
                else:
                    continue
                self.on_tracks |= {base_lower(n) for n in names}


def image_limit(rel, info):
    """Returns the maximum size of an image, None if it must not be scaled."""
    top = rel.parts[0]
    if rel.name.lower() in info.normal_maps:
        return PROP_TEXTURE_MAX
    if top == "textures" and rel.name.lower() not in info.on_tracks:
        return PROP_TEXTURE_MAX
    if top == "skins":
        return None          # stkskin.xml has borders in absolute pixels
    if top == "gui":
        # The logo fills half of the screen while the game is starting
        return TRACK_TEXTURE_MAX if rel.name.startswith("logo") \
            else PROP_TEXTURE_MAX
    if top in ("library", "models"):
        return PROP_TEXTURE_MAX
    return TRACK_TEXTURE_MAX


def shrink_image(job):
    path, limit, drop_alpha, alpha_is_transparency, is_normal_map = job
    before = path.stat().st_size
    with Image.open(path) as image:
        image.load()
        kind = image.format
        if kind not in ("PNG", "JPEG"):
            return before, before
        if kind == "PNG" and image.mode not in ("L", "RGB", "RGBA"):
            transparent = "transparency" in image.info or \
                image.mode in ("LA", "PA", "La", "RGBa")
            image = image.convert("RGBA" if transparent else "RGB")
        elif kind == "JPEG" and image.mode not in ("L", "RGB"):
            image = image.convert("RGB")

    if drop_alpha and image.mode == "RGBA":
        image = image.convert("RGB")

    scaled = limit is not None and max(image.size) > limit
    if scaled:
        factor = limit / max(image.size)
        size = tuple(max(1, round(v * factor)) for v in image.size)
        if image.mode == "RGBA":
            # Pillow premultiplies RGBA when it scales, which turns the colour
            # below transparent pixels black. Many textures use alpha as a
            # mask instead of transparency, so scale it on its own.
            *rgb, alpha = image.split()
            colour = Image.merge("RGB", rgb).resize(size, Image.LANCZOS)
            image = Image.merge("RGBA", (*colour.split(),
                                         alpha.resize(size, Image.LANCZOS)))
        else:
            image = image.resize(size, Image.LANCZOS)

    opaque = image.mode != "RGBA" or image.getextrema()[3][0] == 255
    if image.mode == "RGBA" and opaque:
        image = image.convert("RGB")

    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / ("image" + (".png" if kind == "PNG" else ".jpg"))
        if kind == "JPEG":
            image.save(new, "JPEG", quality=82, optimize=True,
                       progressive=False)
        else:
            image.save(new, "PNG", optimize=True)
            # pngquant changes the colour below transparent pixels and a
            # palette causes visible banding in normal maps
            if (opaque or alpha_is_transparency) and not is_normal_map:
                out = Path(tmp) / "quant.png"
                subprocess.run(["pngquant", "--quality=60-85", "--speed=3",
                                "--strip", "--skip-if-larger", "--output",
                                str(out), str(new)],
                               stderr=subprocess.DEVNULL)
                if out.exists() and out.stat().st_size > 0:
                    new = out
            # -fix: pngquant can write more alpha values than palette entries
            subprocess.run(["optipng", "-quiet", "-fix", "-o2", "-strip",
                            "all", str(new)], check=True,
                           stderr=subprocess.DEVNULL)
        if scaled or new.stat().st_size < before:
            shutil.copyfile(new, path)
    return before, path.stat().st_size


# ----------------------------------------------------------------------------
# Audio

def shrink_audio(job):
    path, is_music = job
    before = path.stat().st_size
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / "sound.ogg"
        base = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path),
                "-map", "0:a:0", "-map_metadata", "0",
                "-ac", "2" if is_music else "1", "-c:a", "libvorbis"]
        rate = ["-b:a", MUSIC_BITRATE if is_music else SFX_BITRATE]
        # libvorbis rejects some bitrates for low sample rates
        if subprocess.run(base + rate + [str(new)],
                          stderr=subprocess.DEVNULL).returncode != 0:
            subprocess.run(base + ["-q:a", "1", str(new)], check=True)
        if new.stat().st_size < before:
            shutil.copyfile(new, path)
    return before, path.stat().st_size


# ----------------------------------------------------------------------------

def write_file_list(out):
    entries = []
    for path in (out / "data").rglob("*"):
        rel = path.relative_to(out).as_posix()
        entries.append(rel + "/" if path.is_dir() else rel)
    entries.append("data/")
    # A directory has to be listed before the files inside of it
    (out / "files.txt").write_text("\n".join(sorted(entries)) + "\n",
                                   encoding="utf-8")


def verify(data, version):
    """Checks the result the way the engine is going to use it."""
    for name in TRACKS + SUPPORT_SCENES:
        if not (data / "tracks" / name / "track.xml").is_file():
            die("track %s is incomplete" % name)
    for name in KARTS:
        if not (data / "karts" / name / "kart.xml").is_file():
            die("kart %s is incomplete" % name)
    grand_prix = list((data / "grandprix").glob("*.grandprix"))
    if not grand_prix:
        die("no Grand Prix left")
    for path in grand_prix:
        for node in ET.parse(path).getroot().findall("track"):
            if node.get("id") not in TRACKS:
                die("%s uses missing track %s" % (path.name, node.get("id")))
    images = {p.name.lower() for p in data.rglob("*")
              if p.suffix.lower() in IMAGE_EXT}
    missing = set()
    for path in data.rglob("*.spm"):
        missing |= {n for n in spm_textures(path)
                    if base_lower(n) not in images}
    if missing:
        print("  textures that upstream does not ship either:",
              ", ".join(sorted(missing)))
    if not (data / ("supertuxkart." + version)).is_file():
        die("version file is missing")


def total(results):
    before = sum(r[0] for r in results) / 1e6
    after = sum(r[1] for r in results) / 1e6
    return "%.1f MB -> %.1f MB" % (before, after)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--code", type=Path, required=True,
                        help="stk-code checkout")
    parser.add_argument("--assets", type=Path, required=True,
                        help="stk-assets directory")
    parser.add_argument("--out", type=Path, required=True,
                        help="Android assets directory, will be replaced")
    parser.add_argument("--version", required=True,
                        help="same value as versionName in app/build.gradle.kts")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    args = parser.parse_args()

    for tool in ("ffmpeg", "pngquant", "optipng"):
        if not shutil.which(tool):
            die(tool + " is not installed")
    # The engine parses the version, a text like "mobile-1" is not accepted
    if not re.fullmatch(r"\d+\.\d+(\.\d{1,2})?", args.version):
        die("the version has to look like 1.5.90, not " + args.version)
    for name in TRACKS + SUPPORT_SCENES:
        if not (args.assets / "tracks" / name).is_dir():
            die("track %s not found in %s" % (name, args.assets))
    for name in KARTS:
        if not (args.assets / "karts" / name).is_dir():
            die("kart %s not found in %s" % (name, args.assets))
    # Only replace a directory that was made by this script
    if args.out.exists():
        if any(args.out.iterdir()) and not \
                (args.out / "has_assets.txt").is_file():
            die("%s exists and was not created by this script" % args.out)
        shutil.rmtree(args.out)

    data = args.out / "data"
    data.mkdir(parents=True)
    # Written first, so that an interrupted run can simply be repeated
    (args.out / "has_assets.txt").write_text("has_assets\n", encoding="utf-8")

    print("Copying engine data, karts and tracks")
    copy_engine_data(args.code, data)
    remove_emoji_font(data)
    for name in KARTS:
        copy_dir(args.assets / "karts" / name, data / "karts" / name)
    for name in TRACKS + SUPPORT_SCENES:
        copy_dir(args.assets / "tracks" / name, data / "tracks" / name)
    for name in ("models", "sfx"):
        copy_dir(args.assets / name, data / name)
    if (args.assets / "licenses.txt").is_file():
        shutil.copy2(args.assets / "licenses.txt", data / "licenses.txt")
    print("  %d library objects" % len(copy_libraries(args.assets, data)))
    copy_music(args.assets, data)

    print("Repairing Grand Prix files")
    fix_grand_prix(data)
    print("  %d unusable challenges and replays removed" %
          drop_unusable_entries(data))

    print("Copying shared textures")
    print("  %d kept, %d unused skipped" %
          copy_textures(args.code, args.assets, data))

    noise = data / "textures" / "stk_noise_simplex.png"
    if not noise.is_file():
        print("  generating missing " + noise.name)
        make_noise_texture(noise)

    # The assets are CC BY-SA, which requires to indicate changes
    (data / "MOBILE_CHANGES.txt").write_text(
        "This is a reduced version of the SuperTuxKart data.\n"
        "Source: https://supertuxkart.net - see CREDITS and the licenses.txt "
        "files.\nChanges: some tracks, karts and unused textures were removed, "
        "textures\nwere scaled down and recompressed, sounds and music were "
        "re-encoded,\nand the Grand Prix track lists were changed.\n",
        encoding="utf-8")
    (data / ("supertuxkart." + args.version)).write_text("", encoding="utf-8")

    info = TextureInfo(data)
    images, sounds = [], []
    for path in sorted(data.rglob("*")):
        rel = path.relative_to(data)
        if path.suffix.lower() in IMAGE_EXT:
            name = path.name.lower()
            images.append((path, image_limit(rel, info),
                           name in info.unused_alpha and
                           rel.parts[0] not in ("gui", "skins"),
                           rel.parts[0] in ("gui", "skins") or
                           name in info.transparent,
                           name in info.normal_maps))
        elif path.suffix.lower() == ".ogg":
            sounds.append((path, rel.parts[0] == "music"))

    with ProcessPoolExecutor(args.jobs) as pool:
        print("Shrinking %d images" % len(images))
        print("  " + total(list(pool.map(shrink_image, images, chunksize=8))))
        print("Encoding %d sounds" % len(sounds))
        print("  " + total(list(pool.map(shrink_audio, sounds))))

    write_file_list(args.out)
    print("Verifying")
    verify(data, args.version)
    size = sum(p.stat().st_size for p in args.out.rglob("*") if p.is_file())
    print("Done: %s, %.1f MB before APK compression" % (args.out, size / 1e6))


if __name__ == "__main__":
    main()
