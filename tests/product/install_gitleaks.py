"""Download pinned x64 release artifact from official source, verify SHA256, extract only binary."""
import hashlib
import io
import os
from pathlib import Path
import sys
import tarfile
import urllib.request
import zipfile

version="8.30.1"
windows=os.name=="nt"
asset=f"gitleaks_{version}_"+("windows_x64.zip" if windows else "linux_x64.tar.gz")
expected=("d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e" if windows else
          "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb")
with urllib.request.urlopen(f"https://github.com/gitleaks/gitleaks/releases/download/v{version}/{asset}",timeout=60) as response:
    data=response.read()
assert hashlib.sha256(data).hexdigest()==expected,"Gitleaks archive digest mismatch"
target=Path(sys.argv[1]);target.mkdir(parents=True,exist_ok=True)
name="gitleaks.exe" if windows else "gitleaks"
if windows:
    with zipfile.ZipFile(io.BytesIO(data)) as archive: binary=archive.read(name)
else:
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as archive: binary=archive.extractfile(name).read()
path=target/name;path.write_bytes(binary);path.chmod(0o755)
print(path.resolve())
