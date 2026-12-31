"""Comprueba en solo lectura que los archivos de disco coincidan con la entrega.

No importa Odoo, no consulta la base y no ejecuta el reporte.
No sustituye la actualización del módulo ni comprueba el código de un worker ya
iniciado. Ejecutar después de completar el despliegue y reinicio del servicio.
"""

import ast
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def verify_deployment():
    if not (ROOT / 'RELEASE.json').is_file():
        print('ERROR: falta RELEASE.json. Copiar la entrega completa o generarla con build_release.py.')
        return 1
    release = json.loads((ROOT / 'RELEASE.json').read_text('utf-8'))
    manifest = ast.literal_eval((ROOT / '__manifest__.py').read_text('utf-8'))
    problems = []
    if release['version'] != manifest['version']:
        problems.append('La versión del manifiesto no coincide con la entrega.')
    for filename, expected in release['files'].items():
        path = (ROOT / filename).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            problems.append(f'Archivo ausente o fuera del módulo: {filename}')
            continue
        actual = hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        if actual != expected:
            problems.append(f'Contenido distinto: {filename}')
    print('Carpeta comprobada:', ROOT)
    print('Versión de entrega:', release['version'])
    if problems:
        for problem in problems:
            print('ERROR:', problem)
        return 1
    print(f'OK: los {len(release["files"])} archivos funcionales coinciden con la entrega.')
    return 0


if __name__ == '__main__':
    raise SystemExit(verify_deployment())
