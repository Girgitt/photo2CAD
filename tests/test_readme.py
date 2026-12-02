"""README generation regression tests, independent of browser availability."""
import io
import json
from urllib.request import build_opener, ProxyHandler

import pytest
from PIL import Image
from scripts import generate_readme as docs


@pytest.fixture
def repository(tmp_path):
    (tmp_path / 'README.md').write_text(
        f'# Project\n\n{docs.START}\nold\n{docs.END}\n\n## Keep this\n', encoding='utf-8')
    return tmp_path


def fake_png():
    stream = io.BytesIO()
    Image.new('RGB', (1440, 1000), 'white').save(stream, 'PNG')
    return stream.getvalue()


def test_readme_update_preserves_content_and_is_idempotent(repository):
    original = (repository / 'README.md').read_text()
    updated = docs.update_readme(original)
    assert updated.startswith('# Project\n\n' + docs.START)
    assert updated.endswith(docs.END + '\n\n## Keep this\n')
    assert f']({docs.SCREENSHOT})' in updated
    assert docs.update_readme(updated) == updated


@pytest.mark.parametrize('text', ['', docs.START, docs.END + docs.START,
                                  docs.START + docs.START + docs.END])
def test_bad_markers_are_rejected(text):
    with pytest.raises(ValueError):
        docs.update_readme(text)


def test_publish_valid_screenshot_and_preserve_unrelated_files(repository):
    private = repository / 'data' / 'private.png'
    private.parent.mkdir()
    private.write_bytes(b'private')
    docs.publish(repository, fake_png())
    assert (repository / docs.SCREENSHOT).read_bytes() == fake_png()
    assert private.read_bytes() == b'private'
    assert f']({docs.SCREENSHOT})' in (repository / 'README.md').read_text()


def test_failed_publish_preserves_previous_outputs(repository):
    docs.publish(repository, fake_png())
    readme = (repository / 'README.md').read_bytes()
    with pytest.raises((ValueError, OSError)):
        docs.publish(repository, b'not a png')
    assert (repository / 'README.md').read_bytes() == readme
    assert (repository / docs.SCREENSHOT).read_bytes() == fake_png()


def test_generation_uses_fresh_synthetic_image_and_temp_data(repository, monkeypatch):
    vendor = repository / 'frontend/vendor'
    vendor.mkdir(parents=True)
    for name in ('react.js', 'react-dom.js'):
        (vendor / name).touch()
    examples = repository / 'examples'
    examples.mkdir()
    private = examples / 'synthetic-front.png'
    private.write_bytes(b'private')
    seen = []
    from contextlib import contextmanager

    @contextmanager
    def isolated_server(root, temporary):
        assert root == repository
        assert temporary != repository
        seen.append(temporary)
        yield 'http://127.0.0.1:12345'

    def capture(url, photo):
        assert photo.parent == seen[0]
        with Image.open(photo) as image:
            assert image.size == (1200, 300)
        return fake_png()

    monkeypatch.setattr(docs, 'demo_server', isolated_server)
    monkeypatch.setattr(docs, 'capture_workspace', capture)
    docs.generate(repository)
    assert not seen[0].exists()
    assert private.read_bytes() == b'private'
    assert (repository / docs.SCREENSHOT).exists()


def test_server_uses_isolated_empty_data(tmp_path, monkeypatch):
    existing = tmp_path / 'existing'
    existing.mkdir()
    monkeypatch.setenv('PHOTO2CAD_DATA', str(existing))
    with docs.demo_server(docs.ROOT, tmp_path) as url:
        opener = build_opener(ProxyHandler({}))
        with opener.open(url + '/api/projects') as response:
            assert json.load(response) == []
        assert (tmp_path / 'project-data').is_dir()
    assert list(existing.iterdir()) == []


def test_failed_capture_does_not_replace_published_preview(repository, monkeypatch):
    from contextlib import contextmanager
    docs.publish(repository, fake_png())
    before = (repository / 'README.md').read_bytes()
    vendor = repository / 'frontend/vendor'
    vendor.mkdir(parents=True)
    for name in ('react.js', 'react-dom.js'):
        (vendor / name).touch()

    @contextmanager
    def isolated_server(root, temporary):
        yield 'http://127.0.0.1:12345'

    def fail(url, photo):
        raise RuntimeError('Browser unavailable')

    monkeypatch.setattr(docs, 'demo_server', isolated_server)
    monkeypatch.setattr(docs, 'capture_workspace', fail)
    with pytest.raises(RuntimeError, match='Browser unavailable'):
        docs.generate(repository)
    assert (repository / 'README.md').read_bytes() == before
    assert (repository / docs.SCREENSHOT).read_bytes() == fake_png()
