"""Collect available license notices from the Windows build environment."""
from importlib.metadata import distributions
from pathlib import Path
import sys
import tkinter

base=Path(__file__).resolve().parent
out=base/"dist"/"THIRD_PARTY_NOTICES.txt"
sections=["Lente Buff — third-party notices\nPackage/runtime components retain their own licenses.\n"]
for dist in sorted(distributions(),key=lambda d:d.metadata.get("Name","").lower()):
    name=dist.metadata.get("Name","unknown")
    sections.append(f"\n--- {name} {dist.version} ---\n")
    for f in dist.files or []:
        if any(s in str(f).lower() for s in ("license","licence","copying","notice")):
            p=dist.locate_file(f)
            if p.is_file() and p.stat().st_size<4_000_000 and p.suffix.lower() not in (".py",".pyc",".dll",".exe"):
                sections.append(f"\n{f}\n"+p.read_text(encoding="utf-8",errors="replace"))
runtime=Path(sys.base_prefix)
for p in (runtime/"LICENSE.txt",runtime/"LICENSE",*runtime.glob("tcl/**/license.terms"),*runtime.glob("tcl/**/license.txt")):
    if p.is_file():
        sections.append(f"\n--- Runtime: {p.name} ---\n"+p.read_text(encoding="utf-8",errors="replace"))
out.parent.mkdir(exist_ok=True)
out.write_text("\n".join(sections),encoding="utf-8")
