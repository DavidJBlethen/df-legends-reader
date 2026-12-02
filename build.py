#!/usr/bin/env python3
"""
Build the distributable files into dist/:

  dist/df_legends.py         the command-line extractor, with the viewer bundled in (one file to share)
  dist/legends_reader.html   the in-browser Reader; downloads its Python engine from jsDelivr on first use
  dist/site/                 the Reader as a self-contained website, engine included (needs `npm install` first)

Usage:  python build.py
"""
import base64, os, shutil, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC, DIST = os.path.join(ROOT, 'src'), os.path.join(ROOT, 'dist')
PYODIDE = os.path.join(ROOT, 'node_modules', 'pyodide')
ENGINE_FILES = ['pyodide.js', 'pyodide.asm.js', 'pyodide.asm.wasm', 'pyodide-lock.json']
# true of the standalone Reader (engine fetched from the CDN), not of the site (engine bundled)
ENGINE_DOWNLOAD_NOTE = ' The first run also downloads the reading engine (about 10 MB).'


def main():
    template = open(os.path.join(SRC, 'chronicle_template.html'), encoding='utf-8').read()
    source = open(os.path.join(SRC, 'df_legends.py'), encoding='utf-8').read()
    if "'''" in template:
        sys.exit("chronicle_template.html must not contain ''' (it is embedded in a Python raw string)")
    os.makedirs(DIST, exist_ok=True)

    # 1. the extractor, with the viewer template inside it
    bundled = source.replace("TEMPLATE = None  # filled in from chronicle_template.html when bundled",
                             "TEMPLATE = r'''" + template + "'''")
    open(os.path.join(DIST, 'df_legends.py'), 'w', encoding='utf-8').write(bundled)

    # 2. the Reader: the viewer with the extractor's source inside it, run in the browser by Pyodide
    reader = (template.replace('__PYSRC__', base64.b64encode(source.encode('utf-8')).decode('ascii'))
                      .replace('<title>__TITLE__ Chronicle</title>', '<title>Legends Reader</title>')
                      .replace('__TITLE__', 'Legends Reader'))
    open(os.path.join(DIST, 'legends_reader.html'), 'w', encoding='utf-8').write(reader)
    print('built dist/df_legends.py and dist/legends_reader.html')

    # 3. the self-hosted site, with the engine alongside so it never depends on a CDN
    if not os.path.isdir(PYODIDE):
        print('skipped dist/site/ (run `npm install` first to fetch the Pyodide engine)')
        return
    site = os.path.join(DIST, 'site')
    shutil.rmtree(site, ignore_errors=True)
    os.makedirs(os.path.join(site, 'pyodide'))
    if ENGINE_DOWNLOAD_NOTE not in reader:
        sys.exit('build.py: the engine-download note in chronicle_template.html changed; update ENGINE_DOWNLOAD_NOTE')
    open(os.path.join(site, 'index.html'), 'w', encoding='utf-8').write(reader.replace(ENGINE_DOWNLOAD_NOTE, ''))
    for f in ENGINE_FILES:
        shutil.copy(os.path.join(PYODIDE, f), os.path.join(site, 'pyodide', f))
    # some hosts (claude.ai artifacts among them) will not serve .zip files, so the
    # standard library ships as a script; the page hands it to the engine directly
    lib = open(os.path.join(PYODIDE, 'python_stdlib.zip'), 'rb').read()
    open(os.path.join(site, 'pyodide', 'python_stdlib.js'), 'w').write(
        'self.__PY_STDLIB="' + base64.b64encode(lib).decode('ascii') + '";\n')
    open(os.path.join(site, '.nojekyll'), 'w').close()
    print('built dist/site/ (upload this whole folder to any static host)')


if __name__ == '__main__':
    main()
