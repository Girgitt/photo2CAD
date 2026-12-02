"""Playwright browser E2E; uses an isolated server and temporary project store."""
import os, socket, subprocess, sys, time, urllib.request
from pathlib import Path
import pytest
from PIL import Image
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture
def demo_photo(tmp_path):
    photo = tmp_path / 'synthetic-front.png'
    subprocess.run([sys.executable, str(ROOT / 'scripts/make_demo.py'), '--output', str(photo)], check=True)
    return photo

@pytest.fixture
def server(tmp_path_factory):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'; env={**os.environ,'PHOTO2CAD_DATA':str(tmp_path_factory.mktemp('browser-data'))}
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url+'/api/health',timeout=.5).close(); break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('Test server did not start')
        yield url
    finally:
        proc.terminate(); proc.wait(timeout=10)

def test_calibrate_download_reload_and_multiview(server,tmp_path,demo_photo):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1500,'height':1000},accept_downloads=True)
        errors=[]; page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(server); assert page.evaluate('React.version')=='18.3.1'
        page.get_by_label('New project').fill('Demo'); page.get_by_role('button',name='Create project').click()
        page.get_by_label('Upload image').set_input_files(demo_photo)
        canvas=page.get_by_test_id('source-canvas'); expect(canvas).to_be_visible()
        def add(axis,a,b,d,role='fit'):
            page.get_by_label('Axis',exact=True).select_option(axis); page.get_by_label('Purpose').select_option(role)
            canvas.scroll_into_view_if_needed()
            box=canvas.bounding_box()
            for x,y in (a,b): page.mouse.click(box['x']+box['width']*x/1200,box['y']+box['height']*y/300)
            for name,(x,y) in zip(('A','B'),(a,b)):
                page.get_by_label(f'{name} X pixel',exact=True).fill(str(x))
                page.get_by_label(f'{name} Y pixel',exact=True).fill(str(y))
            page.get_by_label('Measured distance (mm)').fill(str(d)); page.get_by_role('button',name='Add pair').click()
        add('X',(100,70),(1100,70),200); add('Y',(100,70),(100,230),24); add('X',(100,230),(1100,230),200,'check')
        # Existing references can be modified without losing their identity.
        page.get_by_role('button',name='Edit pair 1',exact=True).click()
        expect(page.get_by_label('B X pixel',exact=True)).to_have_value('1100')
        page.get_by_label('B X pixel',exact=True).fill('1099')
        expect(page.get_by_role('button',name='Generate corrected PNG')).to_be_disabled()
        page.get_by_role('button',name='Apply changes').click()
        expect(page.get_by_role('row').nth(1)).to_contain_text('1099.0, 70.0')
        page.get_by_role('button',name='Edit pair 1',exact=True).click()
        page.get_by_label('B X pixel',exact=True).fill('1100')
        page.get_by_role('button',name='Apply changes').click()
        # Clicking an active view must not discard unsaved calibration.
        dialogs=[]
        def dismiss_dialog(dialog):
            dialogs.append(dialog.message); dialog.dismiss()
        page.on('dialog',dismiss_dialog)
        page.get_by_role('button',name='Front •',exact=True).click()
        assert not dialogs,dialogs
        page.remove_listener('dialog',dismiss_dialog)
        expect(page.get_by_label('Distance for pair 1')).to_have_value('200')
        page.get_by_label('Pixels per mm').fill('5'); page.get_by_role('button',name='Generate corrected PNG').click()
        expect(page.get_by_test_id('fit-result')).to_be_visible(); expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        # A previous CAD width is not copyable while a new reference/crop is in progress.
        page.get_by_role('button',name='Edit pair 1',exact=True).click()
        expect(page.get_by_label('SolidCraft Canvas Width (mm)')).to_have_count(0)
        page.get_by_role('button',name='Cancel edit',exact=True).click()
        expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        page.get_by_role('button',name='Edit crop',exact=True).click()
        expect(page.get_by_label('SolidCraft Canvas Width (mm)')).to_have_count(0)
        page.get_by_role('button',name='Finish crop editing',exact=True).click()
        expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        with page.expect_download() as info: page.get_by_role('button',name='Download PNG').click()
        file=tmp_path/'out.png'; info.value.save_as(file)
        with Image.open(file) as im: assert im.size==(1200,225)
        with page.expect_download() as info: page.get_by_role('button',name='Download calibration JSON').click()
        info.value.save_as(tmp_path/'meta.json'); assert 'matrix_mm_per_px' in (tmp_path/'meta.json').read_text()
        # Test an AVIF photograph with a misleading JPEG extension in the second view.
        avif=tmp_path/'top.jpeg'; Image.new('RGB',(64,40),'gray').save(avif,'AVIF')
        page.get_by_role('button',name='Top',exact=True).click(); page.get_by_label('Upload image').set_input_files(avif); expect(canvas).to_be_visible()
        expect(page.get_by_text('top.jpeg · 64 × 40 px · AVIF',exact=True)).to_be_visible()
        page.get_by_role('button',name='Front •',exact=True).click(); expect(page.get_by_label('Distance for pair 1')).to_have_value('200')
        expect(page.get_by_role('button',name='Generate corrected PNG')).to_be_enabled(); page.reload(); expect(page.get_by_label('Distance for pair 1')).to_have_value('200')
        page.get_by_label('Distance for pair 1').fill('199'); page.get_by_role('button',name='Analyze fit').click(); expect(page.get_by_test_id('fit-result')).to_be_visible(); expect(page.get_by_role('button',name='Download PNG')).to_have_count(0)
        assert not errors,errors
        browser.close()


def test_rotation_crop_solidcraft_export(server,tmp_path,demo_photo):
    import json
    # Source is deliberately sideways. The photograph should be corrected
    # without changing its stored dimensions or original reference coordinates.
    photo=tmp_path/'sideways.png'
    with Image.open(demo_photo) as im:
        im.transpose(Image.Transpose.ROTATE_90).save(photo)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1500,'height':1000},accept_downloads=True)
        errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(server); assert page.evaluate('React.version')=='18.3.1'
        page.get_by_label('New project').fill('Crop and rotate');page.get_by_role('button',name='Create project').click()
        page.get_by_label('Upload image').set_input_files(photo)
        canvas=page.get_by_test_id('source-canvas');expect(canvas).to_be_visible()
        page.get_by_role('button',name='Rotate +90°',exact=True).click()
        expect(canvas).to_have_attribute('viewBox','0 0 1200 300')
        expect(page.get_by_label('Rotation (deg)')).to_have_value('90')
        def screen(x,y):
            b=canvas.bounding_box();return (b['x']+b['width']*x/1200,b['y']+b['height']*y/300)
        def add(axis,a,b,d):
            page.get_by_label('Axis',exact=True).select_option(axis)
            canvas.scroll_into_view_if_needed()
            for x,y in (a,b):page.mouse.click(*screen(x,y))
            for name,(x,y) in zip(('A','B'),(a,b)):
                # Rotated canvas click must map to original source coordinates.
                assert abs(float(page.get_by_label(f'{name} X pixel',exact=True).input_value())-y)<2
                assert abs(float(page.get_by_label(f'{name} Y pixel',exact=True).input_value())-(1200-x))<2
                page.get_by_label(f'{name} X pixel',exact=True).fill(str(y))
                page.get_by_label(f'{name} Y pixel',exact=True).fill(str(1200-x))
            page.get_by_label('Measured distance (mm)').fill(str(d));page.get_by_role('button',name='Add pair').click()
        add('X',(100,70),(1100,70),200);add('Y',(100,70),(100,230),24)
        page.get_by_role('button',name='Edit crop',exact=True).click();canvas.scroll_into_view_if_needed()
        page.mouse.move(*screen(200,100));page.mouse.down();page.mouse.move(*screen(1000,200),steps=8);page.mouse.up()
        expect(page.get_by_test_id('crop-status')).to_contain_text('Crop:')
        expect(canvas.locator('[data-crop-handle="nw"]')).to_be_visible()
        # Resize east edge; original reference endpoints remain outside the ROI.
        handle=canvas.locator('[data-crop-handle="e"]');b=handle.bounding_box()
        page.mouse.move(b['x']+b['width']/2,b['y']+b['height']/2);page.mouse.down();page.mouse.move(*screen(1050,150),steps=5);page.mouse.up()
        page.get_by_role('button',name='Finish crop editing').click()
        page.get_by_label('Pixels per mm').fill('5');page.get_by_role('button',name='Generate corrected PNG').click()
        expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        width=float(page.get_by_label('SolidCraft Canvas Width (mm)').input_value());assert abs(width-170)<1
        with page.expect_download() as info:page.get_by_role('button',name='Download PNG').click()
        assert info.value.suggested_filename.startswith('front_W')
        file=tmp_path/'crop.png';info.value.save_as(file)
        with Image.open(file) as im:assert abs(im.width/5-width)<1e-6 and abs(im.height/5-15)<1
        with page.expect_download() as info:page.get_by_role('button',name='Download calibration JSON').click()
        meta=tmp_path/'crop.json';info.value.save_as(meta);m=json.loads(meta.read_text())
        assert m['calibration']['rotation_deg']==90 and m['calibration']['crop'] is not None
        assert m['calibration']['pairs'][0]['a']=={'x':70,'y':1100}
        assert m['result']['width_mm']==width
        # A typed but unapplied angle cannot expose an obsolete preview or width.
        page.get_by_label('Rotation (deg)').fill('89.5')
        expect(page.get_by_role('button',name='Generate corrected PNG')).to_be_disabled()
        expect(page.get_by_role('button',name='Download PNG')).to_have_count(0)
        expect(page.get_by_label('SolidCraft Canvas Width (mm)')).to_have_count(0)
        page.get_by_label('Rotation (deg)').fill('90')
        expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        page.reload();expect(page.get_by_label('Rotation (deg)')).to_have_value('90');expect(page.get_by_test_id('crop-status')).to_contain_text('Crop:')
        # Changing rotation prompts before resetting the crop; preserves points.
        page.once('dialog',lambda dialog:dialog.dismiss())
        page.get_by_role('button',name='Reset rotation').click();expect(page.get_by_label('Rotation (deg)')).to_have_value('90')
        page.once('dialog',lambda dialog:dialog.accept())
        page.get_by_role('button',name='Reset rotation').click();expect(page.get_by_label('Rotation (deg)')).to_have_value('0')
        expect(page.get_by_test_id('crop-status')).to_have_text('Full photograph')
        expect(page.get_by_label('Distance for pair 1')).to_have_value('200')
        expect(page.get_by_role('row').nth(1).locator('td').nth(1)).to_have_text('Y')
        expect(page.get_by_role('row').nth(2).locator('td').nth(1)).to_have_text('X')
        page.get_by_role('button',name='Generate corrected PNG').click()
        expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        expect(page.get_by_label('SolidCraft Canvas Width (mm)')).to_have_value('45.000000')
        page.get_by_label('Rotation (deg)').fill('90');page.get_by_role('button',name='Apply rotation').click()
        page.get_by_role('button',name='Generate corrected PNG').click();expect(page.get_by_alt_text('Corrected photograph')).to_be_visible()
        expect(page.get_by_label('SolidCraft Canvas Width (mm)')).to_have_value('240.000000')
        assert not errors,errors
        browser.close()


def test_axis_lock_and_two_point_straightening(server,tmp_path,demo_photo):
    import math
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1500,'height':1000})
        errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(server);assert page.evaluate('React.version')=='18.3.1'
        page.get_by_label('New project').fill('Straightening and axis lock')
        page.get_by_role('button',name='Create project').click()
        page.get_by_label('Upload image').set_input_files(demo_photo)
        canvas=page.get_by_test_id('source-canvas');expect(canvas).to_be_visible()
        def screen(x,y):
            canvas.scroll_into_view_if_needed()
            _,_,w,h=map(float,canvas.get_attribute('viewBox').split())
            b=canvas.bounding_box();return (b['x']+b['width']*x/w,b['y']+b['height']*y/h)
        def click(x,y):page.mouse.click(*screen(x,y))
        def coord(label):return float(page.get_by_label(label,exact=True).input_value())
        click(200,100);click(200,100)
        expect(page.get_by_role('alert')).to_contain_text('at least one pixel')
        expect(page.get_by_label('B X pixel',exact=True)).to_have_count(0)
        page.mouse.move(*screen(900,170))
        expect(canvas.get_by_test_id('guide-line')).to_be_visible()
        click(900,170)
        assert abs(coord('A Y pixel')-coord('B Y pixel'))<1e-6
        page.get_by_label('B Y pixel').fill('180')
        page.get_by_label('Measured distance (mm)').fill('140')
        page.get_by_role('button',name='Add pair',exact=True).click()
        expect(page.get_by_role('alert')).to_contain_text('must follow the selected axis')
        page.get_by_role('button',name='Align B to axis',exact=True).click()
        assert abs(coord('A Y pixel')-coord('B Y pixel'))<1e-6
        page.get_by_role('button',name='Add pair',exact=True).click()
        page.get_by_label('Axis',exact=True).select_option('Y')
        click(200,70);click(350,230)
        assert abs(coord('A X pixel')-coord('B X pixel'))<1e-6
        page.get_by_role('button',name='Clear points',exact=True).click()
        # Affine must still allow truly oblique calibration vectors.
        page.get_by_label('Correction model').select_option('affine')
        page.get_by_label('Axis',exact=True).select_option('X')
        click(200,100);click(900,170)
        assert abs(coord('A Y pixel')-coord('B Y pixel'))>50
        page.get_by_role('button',name='Clear points',exact=True).click()
        page.get_by_label('Correction model').select_option('axis')
        # Straightening has its own point selection, not the locked X/Y draft.
        page.get_by_label('Rotation (deg)').fill('5')
        expect(page.get_by_role('button',name='Straighten by two points',exact=True)).to_be_disabled()
        page.get_by_label('Rotation (deg)').fill('0')
        page.get_by_role('button',name='Straighten by two points',exact=True).click()
        expect(page.get_by_label('Rotation (deg)')).to_be_disabled()
        expect(page.get_by_label('Axis',exact=True)).to_be_disabled()
        expect(page.get_by_role('button',name='Edit pair 1',exact=True)).to_be_disabled()
        click(200,100);click(200,100)
        expect(page.get_by_role('alert')).to_contain_text('second straightening point')
        expect(page.get_by_test_id('straighten-status')).to_contain_text('Select point 2')
        page.mouse.move(*screen(1000,150))
        expect(canvas.get_by_test_id('guide-line')).to_be_visible()
        click(1000,150);expect(canvas.get_by_test_id('straighten-line')).to_be_visible()
        expect(page.get_by_role('button',name='Save pairs',exact=True)).to_be_disabled()
        expect(page.get_by_role('button',name='Straighten to vertical right',exact=True)).to_be_enabled()
        page.get_by_role('button',name='Straighten to horizontal left',exact=True).click()
        angle=float(page.get_by_label('Rotation (deg)').input_value())
        assert abs(angle+math.degrees(math.atan2(50,800)))<0.25
        expect(page.get_by_role('button',name='Straighten by two points',exact=True)).to_be_visible()
        expect(canvas.get_by_test_id('straighten-line')).to_have_count(0)
        # After fine rotation the locked axis is the viewer axis, not source Y.
        click(200,110);click(900,175)
        dx=coord('B X pixel')-coord('A X pixel');dy=coord('B Y pixel')-coord('A Y pixel')
        assert abs(dy)>10
        assert abs(math.sin(math.radians(angle))*dx+math.cos(math.radians(angle))*dy)<1e-5
        page.get_by_role('button',name='Clear points',exact=True).click()
        page.get_by_role('button',name='Save pairs',exact=True).click()
        expect(page.get_by_text('Changes saved',exact=True)).to_be_visible()
        page.reload();expect(canvas).to_be_visible();assert abs(float(page.get_by_label('Rotation (deg)').input_value())-angle)<1e-9
        expect(page.get_by_label('Distance for pair 1')).to_have_value('140')
        assert not errors,errors
        browser.close()


def test_readme_workspace_capture(server, demo_photo):
    """The documentation screenshot uses the same real UI as the application."""
    import io
    from scripts.generate_readme import capture_workspace
    png = capture_workspace(server, demo_photo)
    with Image.open(io.BytesIO(png)) as image:
        assert image.format == 'PNG'
        assert image.width == 1440
        assert image.height >= 1000
        image.verify()
