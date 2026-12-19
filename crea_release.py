"""Package an already-built Windows standalone executable; never include profiles."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib

BASE = Path(__file__).resolve().parent
VERSION = "0.9.0-beta"
DOCS = ("README.md","README_EN.md","LEGGIMI.txt","LICENSE","CHANGELOG.md","THIRD_PARTY_NOTICES.txt")

def make_release(base=BASE):
    exe=base/"dist"/"LenteBuff.exe"
    if not exe.is_file() or exe.stat().st_size==0:
        raise FileNotFoundError("Run Crea_Eseguibile.bat first: dist/LenteBuff.exe missing.")
    notices=base/"dist"/"THIRD_PARTY_NOTICES.txt"
    if not notices.is_file():
        raise FileNotFoundError("Third-party notices missing. Build using Crea_Eseguibile.bat.")
    out=base/f"LenteBuff_{VERSION}_Windows.zip"
    with ZipFile(out,"w",ZIP_DEFLATED) as z:
        z.write(exe,"LenteBuff.exe")
        for name in DOCS:
            source=notices if name=="THIRD_PARTY_NOTICES.txt" else base/name
            z.write(source,name)
    checksum=hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".zip.sha256").write_text(f"{checksum}  {out.name}\n",encoding="ascii")
    return out

if __name__=="__main__":
    print(make_release())
