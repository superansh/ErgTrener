# PyInstaller spec-fil for Windows-bygg av ErgTrener.
#
# Må kjøres PÅ Windows (PyInstaller kryss-kompilerer ikke). Enklest er å
# dobbeltklikke bygg_windows.bat, som lager et eget Python-miljø, installerer
# pakkene og kjører denne filen. For hånd:
#   python -m pip install -r requirements.txt pyinstaller
#   python -m PyInstaller --noconfirm trainer_app_windows.spec
#
# Resultatet havner i dist\ErgTrener\ErgTrener.exe. Hele mappen dist\ErgTrener
# hører sammen (onedir) - flytt mappen, ikke bare exe-filen.
#
# Data (library.db, innstillinger, app.log, fit_filer\, opptak\, backup\)
# lagres i samme mappe som ErgTrener.exe, se config/app_paths.py.

block_cipher = None

from PyInstaller.utils.hooks import collect_all

# bleak bruker Windows' egen Bluetooth-stack via winrt-pakkene, som lastes
# dynamisk og lett blir oversett av PyInstaller. collect_all tar med alt.
_datas, _binaries, _hidden = [], [], [
    'bleak.backends.winrt',
    'bleak.backends.winrt.scanner',
    'bleak.backends.winrt.client',
    'qasync',
    'pycycling.tacx_trainer_control',
]
for _pkg in (
    'bleak', 'winrt', 'aiohttp', 'qrcode', 'garminconnect', 'garth',
    'pyqtgraph', 'pycycling', 'fit_tool',
):
    try:
        _d, _b, _h = collect_all(_pkg)
        _datas += _d; _binaries += _b; _hidden += _h
    except Exception as _e:
        print(f'collect_all({_pkg}) hoppet over: {_e}')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=_binaries,
    datas=_datas,
    hiddenimports=_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Mac-pakker og ubrukte deler av pyqtgraph
    excludes=['objc', 'Foundation', 'AppKit', 'CoreBluetooth', 'pyqtgraph.opengl',
              'pyqtgraph.examples'],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ErgTrener',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,      # UPX gir ofte falske virusvarsler på Windows
    console=False,  # sett til True midlertidig ved feilsøking av oppstartsfeil
    disable_windowed_traceback=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='ErgTrener',
)
