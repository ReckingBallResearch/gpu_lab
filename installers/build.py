"""Makes GPU Lab's installer for the computer it runs on: a setup program on Windows, a disk image on a Mac.

    python installers/build.py        # leaves it in dist/

What it installs is whole: GPU Lab, its libraries and a Python of its own, so nothing else is needed first. It takes uv, and
the system's own tools: on Windows, Visual Studio's C++ compiler and Inno Setup 6; on a Mac, Xcode's command line tools.
"""

from __future__ import annotations

import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from gpulab import __version__, window

PYTHON = "3.13.14"  # python-build-standalone's, through uv: made to be moved from folder to folder
DMGBUILD = "dmgbuild==1.6.7"
AS_OF = "2026-12-20"  # and nothing it brings along is newer than this
SHORT = PYTHON.rpartition(".")[0]
WINDOWS = os.name == "nt"
OLDEST_MAC = "11.0"
# Python's own parts that GPU Lab never uses
SPARE = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages/pip", "site-packages/bin")


def run(*command: object, **more) -> str:
    print("+", *command, flush=True)
    return subprocess.run([str(c) for c in command], check=True, text=True, stdout=subprocess.PIPE, **more).stdout


def whole_python(work: Path, to: Path) -> Path:
    """A Python that needs nothing outside its folder, with GPU Lab and its libraries in it. Returns its standard library."""
    run("uv", "python", "install", PYTHON, "--no-bin", "--install-dir", work / "pythons")
    found = [p for p in (work / "pythons").glob(f"cpython-{PYTHON}-*") if p.is_dir() and not p.is_symlink()]
    shutil.copytree(found[0], to, symlinks=True)
    python, library = (to / "python.exe", to / "Lib") if WINDOWS else (to / f"bin/python{SHORT}", to / f"lib/python{SHORT}")
    run("uv", "build", "--quiet", "--wheel", "--out-dir", work / "wheel", ROOT)
    into = ("uv", "pip", "install", "--quiet", "--python", python, "--target", library / "site-packages")
    # Ready-made files only, so nothing of theirs runs here; proxy_tools (pywebview's) comes no other way than as source.
    chip = () if WINDOWS else ("--python-platform", f"{'aarch64' if platform.machine() == 'arm64' else 'x86_64'}-apple-darwin")
    run(*into, *chip, "--only-binary", ":all:", "--no-binary", "proxy-tools", "--require-hashes", "-r", HERE / "requirements.txt",
        env={**os.environ, "MACOSX_DEPLOYMENT_TARGET": OLDEST_MAC})
    run(*into, "--no-deps", next((work / "wheel").glob("*.whl")))
    return library


def trim(tree: Path, library: Path) -> None:
    for part in SPARE:
        shutil.rmtree(library / part, ignore_errors=True)
    loose = ("tcl", "include", "libs", "Scripts", "DLLs/_tkinter.pyd", "DLLs/tcl*.dll", "DLLs/tk*.dll") if WINDOWS else (
        "include", "share", "lib/pkgconfig", "lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/libtcl*", "lib/libtk*",
        f"lib/python{SHORT}/lib-dynload/_tkinter*")
    for pattern in loose:
        for path in tree.glob(pattern):
            shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()


def compiled(python: Path, library: Path) -> None:
    """Every module made ready now: a file written later would break a Mac app's seal, or outlive the uninstaller."""
    for old in list(library.rglob("__pycache__")):
        shutil.rmtree(old)
    # -f too: what this Python needs to start, it has just written its own way, by date, and a copied file's date can change
    run(python, "-I", "-B", "-m", "compileall", "-q", "-f", "-j", "0", "--invalidation-mode", "unchecked-hash", library)
    dated = [p for p in library.rglob("*.pyc") if int.from_bytes(p.read_bytes()[4:8], "little") != 1]
    if dated:
        raise SystemExit(f"{len(dated)} modules would be written again when they're used, such as {dated[0]}")


# ---------- Windows ----------
RESOURCE = """1 ICON "{icon}"
1 VERSIONINFO
FILEVERSION {numbers}
PRODUCTVERSION {numbers}
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
      VALUE "CompanyName", "Recking Ball Research"
      VALUE "FileDescription", "GPU Lab"
      VALUE "FileVersion", "{version}"
      VALUE "ProductName", "GPU Lab"
      VALUE "ProductVersion", "{version}"
      VALUE "OriginalFilename", "GPU Lab.exe"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
"""


def for_windows(work: Path, out: Path) -> Path:
    tree = work / "app"
    library = whole_python(work, tree)
    icon = ROOT / "gpulab/data/icon.ico"
    numbers = ",".join((__version__.split(".") + ["0"] * 4)[:4])
    (work / "app.rc").write_text(RESOURCE.format(icon=icon.as_posix(), numbers=numbers, version=__version__), "utf-8")
    programs = Path(os.environ["ProgramFiles(x86)"])
    studio = run(programs / "Microsoft Visual Studio/Installer/vswhere.exe", "-latest", "-products", "*", "-requires",
                 "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath").strip()
    (work / "launcher.bat").write_text(
        f'@call "{studio}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul || exit /b 1\n'
        "rc /nologo /fo app.res app.rc || exit /b 1\n"
        f'cl /nologo /O2 /MT /W3 /I "{tree}\\include" "{HERE}\\launcher.c" app.res /Fe:"{tree}\\GPU Lab.exe" '
        f'/link /SUBSYSTEM:WINDOWS /ENTRY:wmainCRTStartup /LIBPATH:"{tree}\\libs" user32.lib\n', "utf-8")
    run("cmd", "/c", "launcher.bat", cwd=work)
    trim(tree, library)
    compiled(tree / "python.exe", library)
    iscc = shutil.which("iscc") or programs / "Inno Setup 6/ISCC.exe"
    run(iscc, "/Qp", f"/DVersion={__version__}", f"/DTree={tree}", f"/DIcon={icon}", f"/DPicture={icon.with_suffix('.png')}", f"/O{out}", HERE / "windows.iss")
    return out / "GPU-Lab-Windows.exe"


# ---------- Mac ----------
def for_mac(work: Path, out: Path) -> Path:
    contents = work / f"{window.NAME}.app/Contents"
    for part in ("MacOS", "Resources"):
        (contents / part).mkdir(parents=True)
    tree = contents / "Resources/python"
    library = whole_python(work, tree)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": window.NAME, "CFBundleDisplayName": window.NAME, "CFBundleIdentifier": window.MAC_ID,
        "CFBundleVersion": __version__, "CFBundleShortVersionString": __version__, "CFBundlePackageType": "APPL",
        "CFBundleExecutable": window.NAME, "CFBundleIconFile": "icon", "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": OLDEST_MAC, "LSApplicationCategoryType": "public.app-category.developer-tools"}))
    (contents / "Resources/icon.icns").write_bytes(window._icns(window.icon()))
    dylib, program = tree / f"lib/libpython{SHORT}.dylib", contents / "MacOS" / window.NAME
    run("install_name_tool", "-id", f"@executable_path/../Resources/python/lib/{dylib.name}", dylib)
    run("clang", "-O2", "-Wall", f"-mmacosx-version-min={OLDEST_MAC}", f"-I{tree}/include/python{SHORT}", HERE / "launcher.c", dylib,
        "-o", program)
    trim(tree, library)
    compiled(tree / f"bin/python{SHORT}", library)
    # Sealed, inside first, but by nobody Apple knows: that takes a paid Developer ID, so a Mac asks before the first opening.
    binaries = [p for p in tree.rglob("*") if p.is_file() and not p.is_symlink() and (p.suffix in (".so", ".dylib") or p.parent.name == "bin")]
    binaries = [p for p in binaries if p.read_bytes()[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")]
    run("codesign", "--force", "--sign", "-", *binaries)
    run("codesign", "--force", "--sign", "-", contents.parent)
    run("codesign", "--verify", "--deep", "--strict", contents.parent)
    image = out / f"GPU-Lab-Mac-{'Apple-silicon' if platform.machine() == 'arm64' else 'Intel'}.dmg"
    image.unlink(missing_ok=True)
    run("uvx", "--exclude-newer", AS_OF, "--from", DMGBUILD, "dmgbuild", "-s", HERE / "mac_dmg.py", "-D", f"app={contents.parent}",
        "-D", f"here={HERE}", window.NAME, image)
    return image


if __name__ == "__main__":
    if sys.platform not in ("darwin", "win32"):
        sys.exit("Installers are made on the system they're for: Windows or a Mac")
    made = ROOT / "dist"
    made.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        file = (for_windows if WINDOWS else for_mac)(Path(folder).resolve(), made)
    print(f"{file}  {file.stat().st_size / 1e6:.0f} MB")
