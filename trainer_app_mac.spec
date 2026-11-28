# PyInstaller spec-fil for macOS-bygg av ErgTrener.
#
# Må kjøres PÅ en Mac (PyInstaller kryss-kompilerer ikke):
#   pip install pyinstaller
#   pyinstaller trainer_app_mac.spec
#
# Resultatet havner i dist/ErgTrener.app - dobbeltklikk for å starte.
#
# Brukt i stedet for auto-py-to-exe/enkel JSON-konfig fordi Info.plist-
# nøkkelen for Bluetooth-tillatelse (NSBluetoothAlwaysUsageDescription)
# krever en tilpasset .spec-fil - uten den nekter macOS appen
# Bluetooth-tilgang uten forklarende feilmelding til brukeren.

block_cipher = None

from PyInstaller.utils.hooks import collect_all

# Samler alle filer/undermoduler for pakker som PyInstaller ellers kan
# overse (webserver og QR-kode for mobilstyring, Garmin, grafer).
_datas, _binaries, _hidden = [], [], [
    'bleak.backends.corebluetooth',
    'qasync',
    'pycycling.tacx_trainer_control',
]
for _pkg in ('aiohttp', 'qrcode', 'garminconnect', 'garth', 'pyqtgraph', 'pycycling'):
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
    excludes=[],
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
    upx=True,
    console=False,  # sett til True midlertidig ved feilsøking av oppstartsfeil
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,  # bygger for samme arkitektur som Mac-en du bygger på
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ErgTrener',
)

app = BUNDLE(
    coll,
    name='ErgTrener.app',
    icon=None,
    bundle_identifier='no.dinapp.ergtrener',
    info_plist={
        'NSBluetoothAlwaysUsageDescription': (
            'ErgTrener trenger Bluetooth for å koble til din smarte '
            'trainer og eventuelt pulsbelte.'
        ),
        'NSBluetoothPeripheralUsageDescription': (
            'ErgTrener trenger Bluetooth for å koble til din smarte '
            'trainer og eventuelt pulsbelte.'
        ),
        'NSLocalNetworkUsageDescription': (
            'ErgTrener åpner en liten webside på hjemmenettverket slik at du '
            'kan styre økten fra mobilen.'
        ),
        'CFBundleShortVersionString': '1.1.0',
        'NSHighResolutionCapable': True,
    },
)
