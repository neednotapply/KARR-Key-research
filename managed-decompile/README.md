# Managed-code extraction (.NET / Xamarin)

The KARR apps are Xamarin/.NET Android. Their **managed** command logic — the
`EnumQTCommand` opcode set, the BLE send/receive flows, the Webhouse server
protocol — lives in .NET assemblies, **not** in the native libraries the
`ida-project` databases cover. Those assemblies are packed into a single
`assemblies/assemblies.blob` store inside each APK, so they are not directly
readable with a normal zip/IL viewer.

[`extract_managed.py`](extract_managed.py) unpacks that store back to individual
DLLs and (optionally) decompiles them to C#. It is the managed-code counterpart
to the native IDA databases: every command-flow finding in
[`../OPERATION_COVERAGE.md`](../OPERATION_COVERAGE.md) that cites the decompiled
C# was produced with this pipeline, and it regenerates byte-for-byte from the
APKs already stored in this repository.

## Pipeline

```
APK (a zip)
  -> assemblies/assemblies.blob        XABA v1 store, 24-byte index entries
  -> per-assembly payload              raw MZ, or 'XALZ' + u32 idx + u32 rawlen + one LZ4 block
  -> <out>/dll/<name>.dll
  -> (--decompile) ilspycmd            -> <out>/cs/<name>.decompiled.cs
```

Assembly names come from `assemblies/assemblies.manifest` (whitespace columns;
last field = name, second-to-last = blob index).

## Requirements

| Tool | Install | Verified with |
|---|---|---|
| Python 3.8+ with `lz4` | `pip install lz4` | 3.12 |
| `ilspycmd` (only for `--decompile`) | `dotnet tool install -g ilspycmd` | 8.2.0, .NET SDK 9 |

## Usage

Run from this directory. Output defaults to `_out/` (gitignored).

```sh
# Every managed assembly -> _out/dll
python extract_managed.py ../karr_bt_v2.15/KARR+BT_2.15_APKPure.apk

# Just one assembly, DLL + C# -> _out/dll and _out/cs
python extract_managed.py ../karr_installer_v1.39/KARR+Installer_1.39_APKPure.apk \
    --decompile --only FRMSWTBLEInstaller
```

The assemblies that hold the app logic:

| APK | App assembly | Server library |
|---|---|---|
| `karr_bt_v2.15` (customer) | `QTAP` | — |
| `karr_bt_dealer_v3.131` (dealer) | `FRMBLEDealerApp` | `WebhouseStandard` |
| `karr_installer_v1.39` (installer) | `FRMSWTBLEInstaller` | `WebhouseStandard` |

`WebhouseStandard` is the server-protocol library (per-vehicle CAN profiles and
firmware; see [`../SERVER_API.md`](../SERVER_API.md)); the customer app ships
without it.

## Handling — do not commit the output

The DLLs and C# this produces are **reconstructed binaries**. Per the repository
[`Handling`](../README.md) policy they "may contain credential-like constants",
and they do: the app-embedded AES key that wraps the server CAN/firmware payloads
is a literal in the decompiled source. They are research output, never a build
input.

- The default `_out/` directory, plus `*.dll`, `*.decompiled.cs`, `cs_*/` and
  `dlls_*/`, are gitignored at the repository root. Keep them so.
- **Never commit a generated DLL, a decompiled `.cs`, or the extracted key** to
  this or any repository. Quote findings into `OPERATION_COVERAGE.md` with the
  symbol and file they came from instead — never the key material itself.
- Regenerate on demand from the committed APKs; there is no need to store the
  output.
