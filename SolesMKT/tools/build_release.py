"""Crea la entrega ZIP y las huellas de sus archivos; no usa Odoo ni una base.

Ejecutar desde el repositorio: python tools/build_release.py.
Los archivos generados quedan en RELEASE.json y dist/SolesMKT-VERSION.zip.
"""

import ast
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]


def build_release():
    manifest = ast.literal_eval((ROOT / '__manifest__.py').read_text('utf-8'))
    runtime = [ROOT / '__init__.py', ROOT / '__manifest__.py']
    runtime += sorted((ROOT / 'models').glob('*.py'))
    runtime += [ROOT / name for name in manifest['data']]
    for path in runtime:
        if not path.is_file():
            raise FileNotFoundError(path)

    # Los finales de línea LF/CRLF son equivalentes al desplegar entre Windows/Linux.
    fingerprints = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(
            path.read_bytes().replace(b'\r\n', b'\n')
        ).hexdigest()
        for path in runtime
    }
    release = {'version': manifest['version'], 'files': fingerprints}
    (ROOT / 'RELEASE.json').write_text(
        json.dumps(release, indent=2, ensure_ascii=False) + '\n', encoding='utf-8',
    )

    files = [ROOT / name for name in (
        '__init__.py', '__manifest__.py', 'README.md', 'GUIA_DEL_MODULO.md',
        'CHANGELOG.md', 'ODOO_LOCAL.md', 'RELEASE.json', '.gitignore', '.gitattributes',
    )]
    for directory, suffixes in (
        ('models', {'.py'}), ('security', {'.xml', '.csv'}), ('views', {'.xml'}),
        ('tests', {'.py'}), ('tools', {'.py'}),
    ):
        files += [path for path in sorted((ROOT / directory).glob('*'))
                  if path.is_file() and path.suffix in suffixes]
    output = ROOT / 'dist'
    output.mkdir(exist_ok=True)
    archive = output / f'SolesMKT-{manifest["version"]}.zip'
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as bundle:
        for path in files:
            bundle.write(path, 'SolesMKT/' + path.relative_to(ROOT).as_posix())
    with ZipFile(archive) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError('El ZIP no pasó la comprobación de integridad.')
    print(f'Entrega: {archive} ({len(files)} archivos)')


if __name__ == '__main__':
    build_release()
