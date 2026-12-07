"""Build the offline Windows 1.1.0 -> 1.4.1 helper from the two official release ZIPs."""
import argparse
import hashlib
from pathlib import Path
import os
import subprocess
import tempfile
from zipfile import ZipFile

# Pinned to the verified public release artifacts, including the accepted old executable.
OLD = '4e6f3d2e17cf6557775b2b8ba700a3b80f76b84e54f9685016ec753a579e1a5a'
NEW = 'e0e31d97b5700be937c5251116a87cf9a1c71d589ef810888dcfaf0e29f2ed02'


def exe_digest(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit(f'Release checksum mismatch: {path}')
    with ZipFile(path) as archive:
        return hashlib.sha256(archive.read('小汉/小汉.exe')).hexdigest().upper()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('old_zip', 'new_zip', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    old = exe_digest(args.old_zip, OLD)
    new = exe_digest(args.new_zip, NEW)
    source = Path(__file__).with_name('OneClickUpgrade.cs')
    icon = source.parents[2] / 'outputs/XiaohanDesktop/assets/xiaohan.ico'
    compiler = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    with tempfile.TemporaryDirectory() as folder:
        info = Path(folder) / 'Build.cs'
        info.write_text(f'internal static class Build {{ public const string Version="1.4.1", '
                        f'SourceExe="{old}", TargetExe="{new}", Archive="{NEW.upper()}"; }}', encoding='utf-8')
        subprocess.run([compiler, '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
                        '/codepage:65001', '/r:System.IO.Compression.dll',
                        '/r:System.IO.Compression.FileSystem.dll', f'/win32icon:{icon}',
                        f'/resource:{args.new_zip.resolve()},release.zip', f'/out:{args.output.resolve()}',
                        str(source), str(info)], check=True)


if __name__ == '__main__':
    main()
