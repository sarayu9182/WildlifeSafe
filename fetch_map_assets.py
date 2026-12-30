"""Vendor pinned browser builds from the npm registry, verifying package integrity."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
import urllib.request

DEST = Path(__file__).resolve().parent / 'static' / 'map-libs'
PACKAGES = {
    ('react', '18.3.1'): {'package/umd/react.production.min.js': 'react.min.js', 'package/LICENSE': 'react-LICENSE'},
    ('react-dom', '18.3.1'): {'package/umd/react-dom.production.min.js': 'react-dom.min.js', 'package/LICENSE': 'react-dom-LICENSE'},
    ('leaflet', '1.9.4'): {'package/dist/leaflet.js': 'leaflet.js', 'package/dist/leaflet.css': 'leaflet.css',
                          'package/LICENSE': 'leaflet-LICENSE'},
}

def main():
    DEST.mkdir(parents=True, exist_ok=True)
    for (name, version), files in PACKAGES.items():
        with urllib.request.urlopen(f'https://registry.npmjs.org/{name}/{version}', timeout=30) as response:
            dist = json.load(response)['dist']
        with urllib.request.urlopen(dist['tarball'], timeout=60) as response:
            data = response.read()
        algorithm, digest = dist['integrity'].split('-', 1)
        if base64.b64encode(hashlib.new(algorithm, data).digest()).decode() != digest:
            raise ValueError('Package integrity check failed')
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
            for member, target in files.items():
                (DEST / target).write_bytes(archive.extractfile(member).read())
        print(name, version, 'installed')

if __name__ == '__main__':
    main()
