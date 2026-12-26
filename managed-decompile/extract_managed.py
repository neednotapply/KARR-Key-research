#!/usr/bin/env python3
"""Extract the managed (.NET / Xamarin) assemblies from a KARR APK.

The KARR apps are Xamarin/.NET Android. Their managed assemblies are NOT plain
DLLs in the APK; they are packed into a single `assemblies/assemblies.blob`
(Xamarin "XABA" assembly store), each one either stored raw (an `MZ...` PE) or
LZ4-compressed behind an `XALZ` header. This script unpacks that store back to
individual `*.dll` files, and can then drive `ilspycmd` to decompile them to C#.

    APK (a zip)
      -> assemblies/assemblies.blob          (XABA v1 store, 24-byte index entries)
      -> per-assembly payload                (raw MZ, or XALZ + one LZ4 block)
      -> <out>/dll/<name>.dll
      -> (optional, --decompile) ilspycmd    -> <out>/cs/<name>.decompiled.cs

Assembly names come from `assemblies/assemblies.manifest`: whitespace-separated
columns whose last field is the name and whose second-to-last is the blob index.

XALZ payload layout: 4s magic 'XALZ' | u32 descriptor index | u32 uncompressed
size | LZ4 block. The XABA header is 'XABA' | u32 version | u32 local-entry count
| u32 global-entry count | u32 store id, followed by `local-entry count` 24-byte
entries of (data_off, data_size, debug_off, debug_size, config_off, config_size),
all little-endian.

Dependencies
------------
  Python 3.8+ and `lz4`           ->  pip install lz4
  --decompile also needs ilspycmd ->  dotnet tool install -g ilspycmd
                                      (verified with ilspycmd 8.2.0, .NET SDK 9)

Usage
-----
  python extract_managed.py <app.apk> [--out DIR] [--decompile] [--only SUBSTR]

  # DLLs only, into ./_out/dll
  python extract_managed.py ../karr_bt_v2.15/KARR+BT_2.15_APKPure.apk

  # DLLs + C# for just the app assembly, into ./_out
  python extract_managed.py ../karr_installer_v1.39/KARR+Installer_1.39_APKPure.apk \
      --decompile --only FRMSWTBLEInstaller

SECURITY / HANDLING
-------------------
The emitted DLLs and C# are reconstructed binaries. They contain credential-like
constants, INCLUDING the app-embedded AES key used for the server CAN/firmware
payloads. They are research output, never a build input, and MUST NOT be
committed. The default output directory (`_out/`) is gitignored; keep it so. See
README.md and the "Handling" policy in the repository README.
"""
import argparse
import os
import struct
import subprocess
import sys
import zipfile

try:
    import lz4.block as lz4block
except ImportError:
    sys.exit("error: the 'lz4' package is required — install it with: pip install lz4")

BLOB_SUFFIX = "assemblies/assemblies.blob"
MANIFEST_SUFFIX = "assemblies/assemblies.manifest"


def _find_in_zip(zf, suffix):
    """Return the one zip entry whose name ends with `suffix` (path-tolerant)."""
    hits = [n for n in zf.namelist() if n.replace("\\", "/").endswith(suffix)]
    if not hits:
        # Fall back to any entry whose basename matches (per-ABI stores etc.).
        base = suffix.rsplit("/", 1)[-1]
        hits = [n for n in zf.namelist() if n.replace("\\", "/").split("/")[-1] == base]
    if not hits:
        return None
    # Prefer the shortest path: the canonical assemblies/<name>, not a nested copy.
    return sorted(hits, key=len)[0]


def parse_manifest(text):
    """Yield (name, blob_index) from an assemblies.manifest body."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.lower().startswith("hash"):
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        out.append((parts[-1], int(parts[-2])))  # columns: ... blob_idx name
    return out


def parse_blob(data):
    """Parse an XABA v1 store; return its list of 24-byte index entries."""
    if data[:4] != b"XABA":
        raise ValueError("not an XABA assembly store (magic=%r)" % data[:4])
    version, local_count, global_count, store_id = struct.unpack_from("<IIII", data, 4)
    entries = []
    off = 20  # 4 (magic) + 4*4 header fields
    for _ in range(local_count):
        entries.append(struct.unpack_from("<IIIIII", data, off))
        off += 24
    return version, entries


def unpack_assembly(data, entry):
    """Return the raw DLL bytes for one blob entry (handles raw MZ and XALZ/LZ4)."""
    data_off, data_size = entry[0], entry[1]
    payload = data[data_off:data_off + data_size]
    if payload[:2] == b"MZ":
        return payload
    if payload[:4] == b"XALZ":
        _descriptor_index, uncompressed_size = struct.unpack_from("<II", payload, 4)
        return lz4block.decompress(payload[12:], uncompressed_size=uncompressed_size)
    raise ValueError("unknown payload magic %r" % payload[:8])


def extract(apk_path, out_dir, only=None):
    dll_dir = os.path.join(out_dir, "dll")
    os.makedirs(dll_dir, exist_ok=True)
    with zipfile.ZipFile(apk_path) as zf:
        blob_name = _find_in_zip(zf, BLOB_SUFFIX)
        manifest_name = _find_in_zip(zf, MANIFEST_SUFFIX)
        if not blob_name or not manifest_name:
            sys.exit("error: %s has no %s / %s (not a Xamarin XABA APK?)"
                     % (os.path.basename(apk_path), BLOB_SUFFIX, MANIFEST_SUFFIX))
        blob = zf.read(blob_name)
        names = parse_manifest(zf.read(manifest_name).decode("utf-8", "replace"))

    version, entries = parse_blob(blob)
    print("XABA v%d, %d index entries, %d named assemblies"
          % (version, len(entries), len(names)))

    written, skipped = [], []
    for name, idx in names:
        if only and only.lower() not in name.lower():
            continue
        if not (0 <= idx < len(entries)):
            skipped.append((name, "blob index %d out of range" % idx))
            continue
        try:
            dll = unpack_assembly(blob, entries[idx])
        except Exception as exc:  # noqa: BLE001 — report and continue
            skipped.append((name, str(exc)))
            continue
        safe = name.replace("/", "_").replace("\\", "_")
        if not safe.lower().endswith(".dll"):
            safe += ".dll"
        with open(os.path.join(dll_dir, safe), "wb") as fh:
            fh.write(dll)
        written.append(safe)

    print("wrote %d DLLs to %s" % (len(written), dll_dir))
    for name, why in skipped:
        print("  skip %s: %s" % (name, why))
    return dll_dir, written


def decompile(dll_dir, out_dir, only=None):
    cs_dir = os.path.join(out_dir, "cs")
    os.makedirs(cs_dir, exist_ok=True)
    dlls = [f for f in sorted(os.listdir(dll_dir)) if f.lower().endswith(".dll")]
    if only:
        dlls = [f for f in dlls if only.lower() in f.lower()]
    for dll in dlls:
        stem = dll[:-4]
        target = os.path.join(cs_dir, stem + ".decompiled.cs")
        print("ilspycmd %s -> %s" % (dll, target))
        try:
            # Default (no --project) decompiles the whole assembly to stdout as one
            # C# file. Capture bytes so ilspycmd's UTF-8 is preserved verbatim.
            proc = subprocess.run(
                ["ilspycmd", os.path.join(dll_dir, dll)],
                capture_output=True,
            )
        except FileNotFoundError:
            sys.exit("error: ilspycmd not found on PATH - install it with: "
                     "dotnet tool install -g ilspycmd")
        if proc.returncode != 0:
            print("  FAILED (rc=%d): %s"
                  % (proc.returncode, proc.stderr.decode("utf-8", "replace").strip()[:200]))
            continue
        with open(target, "wb") as fh:
            fh.write(proc.stdout)
    print("decompiled %d assemblies to %s" % (len(dlls), cs_dir))


def main():
    ap = argparse.ArgumentParser(description="Unpack and optionally decompile a KARR APK's managed assemblies.")
    ap.add_argument("apk", help="path to the source APK")
    ap.add_argument("--out", default="_out", help="output directory (default: _out, gitignored)")
    ap.add_argument("--decompile", action="store_true", help="also run ilspycmd to produce C#")
    ap.add_argument("--only", metavar="SUBSTR", help="limit to assemblies whose name contains SUBSTR")
    args = ap.parse_args()

    if not os.path.isfile(args.apk):
        sys.exit("error: no such APK: %s" % args.apk)
    dll_dir, _ = extract(args.apk, args.out, args.only)
    if args.decompile:
        decompile(dll_dir, args.out, args.only)
    print("done. NOTE: output under %s carries the app-embedded AES key - do not commit it."
          % os.path.abspath(args.out))


if __name__ == "__main__":
    main()
