"""Build pdn_import.zip, installable via Krita's Tools > Scripts > Import Python Plugin from File."""

import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
PACKAGE = "pdn_import"
OUTPUT = ROOT / (PACKAGE + ".zip")
FIXED_DATE = (2020, 1, 1, 0, 0, 0)  # reproducible archives


def add(zf, arcname, source=None):
    info = zipfile.ZipInfo(arcname, FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    is_dir = source is None
    info.external_attr = (0o40755 if is_dir else 0o100644) << 16
    zf.writestr(info, b"" if is_dir else source.read_bytes())


def main():
    with zipfile.ZipFile(OUTPUT, "w") as zf:
        add(zf, PACKAGE + ".desktop", ROOT / (PACKAGE + ".desktop"))
        # Krita's importer needs an explicit folder entry.
        add(zf, PACKAGE + "/")
        for path in sorted((ROOT / PACKAGE).glob("*.py")):
            add(zf, PACKAGE + "/" + path.name, path)
        add(zf, PACKAGE + "/LICENSE", ROOT / "LICENSE")
    print("Wrote", OUTPUT)
    for name in zipfile.ZipFile(OUTPUT).namelist():
        print("  ", name)


if __name__ == "__main__":
    main()
