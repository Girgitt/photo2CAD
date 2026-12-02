#!/usr/bin/env python3
"""Refresh the README screenshot using a real, isolated Photo2CAD browser session."""
import contextlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from PIL import Image
from scripts.make_demo import make_demo

ROOT = Path(__file__).resolve().parents[1]
START = '<!-- photo2cad-demo:start -->'
END = '<!-- photo2cad-demo:end -->'
SCREENSHOT = 'docs/images/photo2cad-workspace.png'
SECTION = (
    f'![Photo2CAD calibration workspace with synthetic motherboard, reference '
    f'measurements and calibrated SolidCraft export]({SCREENSHOT})\n\n'
    '*Actual application screenshot generated with Playwright using the synthetic '
    'demo image. Blue: X references; green: Y references; amber: independent '
    'checks. The output panel reports the full canvas width for SolidCraft.*\n\n'
    'Regenerate this preview with `./scripts/generate-readme.sh` after installing '
    'the dependencies using `./scripts/setup.sh`. The generator uses a fresh '
    'temporary server and project store; it never loads private photos or projects. '
    'Commit the generated PNG together with README.md.\n'
)


def update_readme(text: str) -> str:
    """Replace only the delimited generated region; preserve all other text."""
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError('README must contain exactly one demo marker pair')
    start = text.index(START) + len(START)
    end = text.index(END)
    if start > end:
        raise ValueError('README demo markers are reversed')
    return text[:start] + '\n\n' + SECTION + '\n' + text[end:]


@contextlib.contextmanager
def demo_server(root: Path, temporary: Path):
    """Pass an already bound loopback socket to uvicorn; never reuse a live app."""
    data = temporary / 'project-data'
    data.mkdir()
    env = {**os.environ, 'PHOTO2CAD_DATA': str(data)}
    log_path = temporary / 'server.log'
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, log_path.open('w+') as log:
        listener.bind(('127.0.0.1', 0))
        listener.listen(128)
        url = f'http://127.0.0.1:{listener.getsockname()[1]}'
        proc = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'backend.main:app', '--fd', str(listener.fileno())],
            cwd=root, env=env, pass_fds=(listener.fileno(),), stdout=log, stderr=log,
        )
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    with opener.open(url + '/api/health', timeout=0.5) as response:
                        if json.load(response) == {'status': 'ok'}:
                            break
                except (OSError, ValueError):
                    time.sleep(0.1)
            else:
                log.seek(0)
                raise RuntimeError('Demo server failed to start:\n' + log.read())
            with opener.open(url + '/api/projects', timeout=2) as response:
                if json.load(response) != []:
                    raise RuntimeError('Refusing to capture a non-empty project store')
            yield url
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def capture_workspace(url: str, photo: Path) -> bytes:
    """Drive the actual React controls; return a screenshot only after assertions."""
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get('CHROMIUM_PATH') or None, headless=True,
        )
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000},
                                    device_scale_factor=1, locale='en-US')
            page.set_default_timeout(10000)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            # The screenshot must not depend on external content or services.
            page.route('**/*', lambda route: route.continue_()
                       if route.request.url.startswith(url + '/') else route.abort())
            page.goto(url, wait_until='load')
            assert page.evaluate('React.version') == '18.3.1', 'Run npm install for React 18.3.1'
            expect(page.get_by_text('Start a calibration project')).to_be_visible()
            expect(page.get_by_label('Project', exact=True).locator('option')).to_have_count(1)
            page.get_by_label('New project').fill('Synthetic motherboard demo')
            page.get_by_role('button', name='Create project', exact=True).click()
            upload = page.get_by_label('Upload image')
            expect(upload).to_be_enabled()
            upload.set_input_files(photo)
            canvas = page.get_by_test_id('source-canvas')
            expect(canvas).to_be_visible()
            expect(canvas).to_have_attribute('viewBox', '0 0 1200 300')
            expect(page.get_by_label('Axis', exact=True)).to_be_enabled()

            def add(axis, a, b, distance, role='fit'):
                page.get_by_label('Axis', exact=True).select_option(axis)
                page.get_by_label('Purpose').select_option(role)
                canvas.scroll_into_view_if_needed()
                box = canvas.bounding_box()
                for x, y in (a, b):
                    page.mouse.click(box['x'] + box['width'] * x / 1200,
                                     box['y'] + box['height'] * y / 300)
                # Eliminate display-coordinate rounding from the example.
                for name, (x, y) in zip(('A', 'B'), (a, b)):
                    page.get_by_label(f'{name} X pixel', exact=True).fill(str(x))
                    page.get_by_label(f'{name} Y pixel', exact=True).fill(str(y))
                page.get_by_label('Measured distance (mm)').fill(str(distance))
                page.get_by_role('button', name='Add pair', exact=True).click()

            add('X', (100, 70), (1100, 70), 200)
            add('Y', (100, 70), (100, 230), 24)
            add('X', (100, 230), (1100, 230), 200, 'check')
            add('Y', (1100, 70), (1100, 230), 24, 'check')
            expect(page.get_by_role('row')).to_have_count(5)
            page.get_by_label('Pixels per mm').fill('5')
            page.get_by_role('button', name='Generate corrected PNG').click()
            result = page.get_by_test_id('fit-result')
            expect(result).to_be_visible()
            expect(page.get_by_label('SolidCraft Canvas Width (mm)')).to_have_value('240.000000')
            expect(result.get_by_text('1200 × 225 px', exact=True)).to_be_visible()
            preview = page.get_by_alt_text('Corrected photograph')
            expect(preview).to_be_visible()
            expect(page.get_by_role('button', name='Download PNG')).to_be_enabled()
            # Wait for the actual decoded raster and SVG source image request.
            preview.evaluate('(img) => img.decode()')
            source_url = canvas.locator('image').get_attribute('href')
            page.evaluate('''async (src) => {const image = new Image(); image.src = src;
                await image.decode();}''', source_url)
            page.evaluate('''async () => {await document.fonts.ready;
                if (document.activeElement) document.activeElement.blur();
                window.scrollTo(0,0);}''')
            page.mouse.move(0, 0)
            expect(page.get_by_role('alert')).to_have_count(0)
            assert not errors, errors
            return page.screenshot(full_page=True, animations='disabled', caret='hide')
        finally:
            browser.close()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Use the same filesystem as the destination for an atomic replacement.
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.chmod(name, 0o644)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def publish(root: Path, png: bytes) -> None:
    """Do not publish an invalid image or modify unrelated README sections."""
    readme = root / 'README.md'
    updated = update_readme(readme.read_bytes().decode('utf-8'))
    with Image.open(io.BytesIO(png)) as image:
        if image.format != 'PNG' or image.width < 1000 or image.height < 500:
            raise ValueError('Expected a full workspace PNG screenshot')
        image.verify()
    atomic_write(root / SCREENSHOT, png)
    atomic_write(readme, updated.encode('utf-8'))


def generate(root: Path = ROOT) -> None:
    # Fail before launching anything if markers or frontend dependencies are missing.
    update_readme((root / 'README.md').read_bytes().decode('utf-8'))
    for vendor in ('react.js', 'react-dom.js'):
        if not (root / 'frontend/vendor' / vendor).is_file():
            raise RuntimeError('Frontend dependencies missing; run ./scripts/setup.sh or npm install')
    with tempfile.TemporaryDirectory(prefix='photo2cad-readme-') as name:
        temporary = Path(name)
        photo = temporary / 'synthetic-front.png'
        # Never read examples/ or data/, even if a private photo has the demo filename.
        make_demo(photo)
        with demo_server(root, temporary) as url:
            png = capture_workspace(url, photo)
    publish(root, png)
    print(f'Updated README.md and {SCREENSHOT}')


if __name__ == '__main__':
    try:
        generate()
    except Exception as exc:
        print(f'README generation failed: {exc}', file=sys.stderr)
        sys.exit(1)
