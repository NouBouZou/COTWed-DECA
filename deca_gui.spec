# -*- mode: python -*-
# PyInstaller build of the COTWed DECA GUI for Windows: one folder, then a zip for the GitHub release.
#
# From the root of a clean checkout, venv active (Python 3.12, requirements and deca installed):
#     pip install pyinstaller
#     pyinstaller deca_gui.spec --clean --noconfirm
# Result: dist\COTWed-DECA\COTWed-DECA.exe and dist\COTWed-DECA-v<version>-win64.zip.
#
# The executable reads its data next to it, in COTWed-DECA\_internal (resources\deca, the name dictionaries and the
# cotw tools used by the viewers and the Ammo Workshop). Projects go to COTWed-DECA\work, mods to COTWed-DECA\mods.
# The game's Oodle library is never bundled: DECA loads it from the game folder.
import os
import re
import shutil

ROOT = SPECPATH
NAME = 'COTWed-DECA'

with open(os.path.join(ROOT, 'python', 'deca_gui', 'deca_gui', '__init__.py'), encoding='utf-8') as f:
    VERSION = re.search(r"__version__ = '([^']+)'", f.read()).group(1)

# cotw tools: the GUI adds <bundle>/cotw to sys.path and imports them (deca_gui/cotw_tools.py). They are copied as
# .py files and also listed as hidden imports, so that the libraries they use are collected.
COTW = os.path.join(ROOT, 'cotw')
cotw_modules = sorted(f[:-3] for f in os.listdir(COTW) if f.endswith('.py'))

datas = [
    (os.path.join(ROOT, 'resources', 'deca'), os.path.join('resources', 'deca')),
    (os.path.join(COTW, 'dictionnaires'), os.path.join('cotw', 'dictionnaires')),
] + [(os.path.join(COTW, m + '.py'), 'cotw') for m in cotw_modules]

a = Analysis(
    [os.path.join(ROOT, 'python', 'deca_gui', 'deca_gui', 'entry_point.py')],
    pathex=[os.path.join(ROOT, 'python', 'deca'), os.path.join(ROOT, 'python', 'deca_gui'), COTW],
    binaries=[],
    datas=datas,
    hiddenimports=cotw_modules,
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter'],
    noarchive=False)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True)   # the console shows DECA's log, as in kk49's releases

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=NAME)

# Release zip: the folder plus the README, the license and the changelog next to the executable.
out_dir = os.path.join(DISTPATH, NAME)
for doc in ('README.md', 'LICENSE', 'CHANGELOG.md'):
    shutil.copy2(os.path.join(ROOT, doc), out_dir)
archive = shutil.make_archive(os.path.join(DISTPATH, '{}-v{}-win64'.format(NAME, VERSION)), 'zip', DISTPATH, NAME)
print('Release archive: {}'.format(archive))
