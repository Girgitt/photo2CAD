import io
from PIL import Image
from fastapi.testclient import TestClient
from backend.main import create_app
from tests.test_calibration import pair

def image():
    b=io.BytesIO(); Image.new('RGB',(400,100),'gray').save(b,'PNG'); return b.getvalue()

def test_full_api(tmp_path):
    client=TestClient(create_app(tmp_path)); assert client.get('/api/health').json()=={'status':'ok'}
    p=client.post('/api/projects',json={'name':'Test board'}).json(); root=f"/api/projects/{p['id']}"; base=root+'/views/front'
    assert client.get(base+'/image').status_code==404
    assert client.put(base+'/image',files={'file':('bad.png',b'bad','image/png')}).status_code==422
    p=client.put(base+'/image',files={'file':('front.png',image(),'image/png')}).json(); id=p['views']['front']['image_id']; q='?image_id='+id
    assert client.get(base+'/image').headers['content-type']=='image/png'
    c={'pairs':[pair('x','X',(20,20),(220,20),20),pair('y','Y',(20,20),(20,70),10)],'pixels_per_mm':10}
    assert client.put(base+'/calibration'+q,json=c).status_code==200
    r=client.post(base+'/calibration/solve'+q,json=c).json(); assert r['output_width_px']==400 and r['output_height_px']==200
    png=client.post(base+'/export'+q,json=c); assert png.status_code==200
    im=Image.open(io.BytesIO(png.content)); assert im.size==(400,200); assert abs(im.info['dpi'][0]-254)<.01
    meta=client.post(base+'/export/metadata'+q,json=c).json(); assert meta['result']==r
    assert client.put(root+'/views/top/image',files={'file':('top.png',image(),'image/png')}).status_code==200
    reopened=TestClient(create_app(tmp_path)).get(root).json(); assert len(reopened['views']['front']['calibration']['pairs'])==2; assert 'top' in reopened['views']
    p=client.put(base+'/image',files={'file':('new.png',image(),'image/png')}).json(); assert p['views']['front']['calibration']['pairs']==[]
    assert client.post(base+'/export'+q,json=c).status_code==409
    assert client.get('/api/projects/not-a-project').status_code==404

def test_invalid_inputs(tmp_path):
    c=TestClient(create_app(tmp_path)); assert c.post('/api/projects',json={'name':'  '}).status_code==422
    p=c.post('/api/projects',json={'name':'x'}).json(); base=f"/api/projects/{p['id']}/views/front"
    p=c.put(base+'/image',files={'file':('image.png',image(),'image/png')}).json(); q='?image_id='+p['views']['front']['image_id']
    for payload in [{'pairs':[pair('x','X',(0,0),(999,0),1)]},{'pairs':[pair('x','X',(0,0),(100,0),0)]},{'pixels_per_mm':0},{'pairs':[pair('x','X',(0,0),(100,0),1),pair('x','X',(0,0),(100,0),1)]}]:
        assert c.put(base+'/calibration'+q,json=payload).status_code==422


def new_view(tmp_path):
    c=TestClient(create_app(tmp_path)); p=c.post('/api/projects',json={'name':'test'}).json()
    base=f"/api/projects/{p['id']}/views/front"
    p=c.put(base+'/image',files={'file':('image.png',image(),'image/png')}).json()
    return c,base,p['views']['front']['image_id'],p['id']


def test_nonfinite_json_returns_validation_error(tmp_path):
    c,base,id,_=new_view(tmp_path)
    for value in ('NaN','Infinity','-Infinity','1e999'):
        for endpoint in ('/calibration/solve','/export','/export/metadata'):
            r=c.post(base+endpoint+'?image_id='+id,content='{"pixels_per_mm":'+value+'}',headers={'Content-Type':'application/json'})
            assert r.status_code==422
            assert r.json()['detail'][0]['loc'][-1]=='pixels_per_mm'


def test_stale_image_id_for_all_operations(tmp_path):
    c,base,old,_=new_view(tmp_path); q='?image_id='+old
    old_image=c.get(base+'/image'+q).content
    p=c.put(base+'/image',files={'file':('replacement.png',image(),'image/png')}).json()
    new=p['views']['front']['image_id']; assert new!=old
    assert c.get(base+'/image'+q).status_code==409
    assert c.get(base+'/image?image_id='+new).status_code==200
    assert c.put(base+'/calibration'+q,json={}).status_code==409
    for endpoint in ('/calibration/solve','/export','/export/metadata'):
        assert c.post(base+endpoint+q,json={}).status_code==409
    assert (tmp_path/p['id']/(old+'.png')).read_bytes()==old_image
    assert (tmp_path/p['id']/(old+'.original')).read_bytes()==image()


def test_exif_orientation_and_transparent_png(tmp_path):
    c,base,_,pid=new_view(tmp_path)
    b=io.BytesIO(); im=Image.new('RGB',(50,20),'red'); exif=im.getexif();exif[274]=6
    im.save(b,'JPEG',exif=exif)
    raw=b.getvalue(); p=c.put(base+'/image',files={'file':('rotated.jpg',raw)}).json()
    entry=p['views']['front']; assert (entry['width'],entry['height'])==(20,50)
    assert (tmp_path/pid/(entry['image_id']+'.original')).read_bytes()==raw
    normalized=Image.open(io.BytesIO(c.get(base+'/image').content)); assert normalized.getexif().get(274) is None
    b=io.BytesIO();Image.new('RGBA',(10,10),(0,0,0,0)).save(b,'PNG')
    assert c.put(base+'/image',files={'file':('transparent.png',b.getvalue())}).status_code==200
    normalized=Image.open(io.BytesIO(c.get(base+'/image').content));assert normalized.getpixel((0,0))==(255,255,255)


def test_animated_and_oversized_images_rejected_without_reset(tmp_path,monkeypatch):
    import backend.main as main
    c,base,id,pid=new_view(tmp_path)
    b=io.BytesIO();Image.new('RGB',(10,10),'red').save(b,'PNG',save_all=True,append_images=[Image.new('RGB',(10,10),'blue')],duration=100)
    assert c.put(base+'/image',files={'file':('animated.png',b.getvalue())}).status_code==422
    monkeypatch.setattr(main,'MAX_UPLOAD',10)
    assert c.put(base+'/image',files={'file':('big.png',image())}).status_code==413
    assert c.get('/api/projects/'+pid).json()['views']['front']['image_id']==id


def test_jpeg_and_avif_content_not_extension(tmp_path):
    c,base,_,pid=new_view(tmp_path)
    for fmt in ('JPEG','AVIF'):
        b=io.BytesIO(); Image.new('RGB',(64,40),'red').save(b,fmt)
        raw=b.getvalue()
        r=c.put(base+'/image',files={'file':('IMG_1466.jpeg',raw,'image/jpeg')})
        assert r.status_code==200,r.text
        e=r.json()['views']['front']; assert e['source_format']==fmt and e['source_frames']==1
        assert (e['width'],e['height'])==(64,40)
        assert (tmp_path/pid/(e['image_id']+'.original')).read_bytes()==raw
        im=Image.open(io.BytesIO(c.get(base+'/image').content)); assert im.format=='PNG' and im.size==(64,40)


def test_mpo_imports_main_jpeg_not_auxiliary(tmp_path):
    c,base,_,pid=new_view(tmp_path)
    b=io.BytesIO(); Image.new('RGB',(64,40),'red').save(b,'MPO',save_all=True,append_images=[Image.new('RGB',(16,10),'blue')]); raw=b.getvalue()
    r=c.put(base+'/image',files={'file':('HDR.jpeg',raw,'image/jpeg')}); assert r.status_code==200,r.text
    e=r.json()['views']['front']; assert e['source_format']=='MPO' and e['source_frames']==2
    assert (e['width'],e['height'])==(64,40)
    im=Image.open(io.BytesIO(c.get(base+'/image').content)); assert im.getpixel((0,0))[0]>240
    assert (tmp_path/pid/(e['image_id']+'.original')).read_bytes()==raw


def test_unsupported_format_reports_detected_format(tmp_path):
    c,base,old,pid=new_view(tmp_path)
    b=io.BytesIO(); Image.new('RGB',(10,10)).save(b,'GIF')
    r=c.put(base+'/image',files={'file':('fake.jpeg',b.getvalue())}); assert r.status_code==422
    assert 'Detected format GIF' in r.json()['detail']
    assert c.get('/api/projects/'+pid).json()['views']['front']['image_id']==old


def test_avif_animation_rejected(tmp_path):
    c,base,old,pid=new_view(tmp_path)
    b=io.BytesIO(); Image.new('RGB',(16,16),'red').save(b,'AVIF',save_all=True,append_images=[Image.new('RGB',(16,16),'blue')],duration=100)
    r=c.put(base+'/image',files={'file':('animated.jpeg',b.getvalue())}); assert r.status_code==422
    assert 'AVIF' in r.json()['detail'] and '2 frames' in r.json()['detail']
    assert c.get('/api/projects/'+pid).json()['views']['front']['image_id']==old


def test_heif_without_codec_reports_installation(tmp_path,monkeypatch):
    import backend.main as main
    from PIL import UnidentifiedImageError
    c,base,_,_=new_view(tmp_path)
    monkeypatch.setattr(main,'HEIF_AVAILABLE',False)
    def no_codec(*args,**kwargs): raise UnidentifiedImageError('no decoder')
    monkeypatch.setattr(main.Image,'open',no_codec)
    r=c.put(base+'/image',files={'file':('photo.jpeg',b'\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic')})
    assert r.status_code==422 and 'install pillow-heif' in r.json()['detail']


def test_heif_real_codec(tmp_path):
    import pytest
    pytest.importorskip('pillow_heif',reason='HEIF codec not installed')
    c,base,_,pid=new_view(tmp_path)
    b=io.BytesIO(); Image.new('RGB',(64,40),'red').save(b,'HEIF'); raw=b.getvalue()
    r=c.put(base+'/image',files={'file':('photo.jpeg',raw,'image/jpeg')}); assert r.status_code==200,r.text
    e=r.json()['views']['front']; assert e['source_format']=='HEIF' and e['source_frames']==1
    assert (e['width'],e['height'])==(64,40)
    assert (tmp_path/pid/(e['image_id']+'.original')).read_bytes()==raw


def test_crop_rotation_api_legacy_projects_and_export_filename(tmp_path):
    import json
    c,base,id,pid=new_view(tmp_path); q='?image_id='+id
    original=c.get(base+'/image'+q).content
    pairs=[pair('x','X',(20,10),(20,90),80),pair('y','Y',(20,10),(320,10),300)]
    cfg={'pairs':pairs,'rotation_deg':90,'crop':{'x':10,'y':20,'width':50,'height':100},'pixels_per_mm':2}
    # Old project without new fields still loads and accepts updated calibration.
    project_path=tmp_path/pid/'project.json'; project=json.loads(project_path.read_text())
    for key in ('rotation_deg','crop'): project['views']['front']['calibration'].pop(key)
    project_path.write_text(json.dumps(project))
    assert c.get('/api/projects/'+pid).status_code==200
    r=c.put(base+'/calibration'+q,json=cfg); assert r.status_code==200,r.text
    assert r.json()['views']['front']['calibration']['pairs']==pairs
    meta=c.post(base+'/export/metadata'+q,json=cfg).json(); result=meta['result']
    assert result['width_mm']==50 and result['height_mm']==100
    png=c.post(base+'/export'+q,json=cfg); assert png.status_code==200
    assert png.headers['content-disposition']=='attachment; filename="front_W50.000000mm_H100.000000mm.png"'
    assert Image.open(io.BytesIO(png.content)).size==(100,200)
    assert c.get(base+'/image'+q).content==original
    assert TestClient(create_app(tmp_path)).get('/api/projects/'+pid).json()['views']['front']['calibration']['crop']==cfg['crop']
    for bad in [{**cfg,'rotation_deg':181},{**cfg,'crop':{'x':90,'y':0,'width':11,'height':100}},{**cfg,'crop':{'x':0,'y':0,'width':0,'height':100}}]:
        assert c.put(base+'/calibration'+q,json=bad).status_code==422
        assert c.post(base+'/export'+q,json=bad).status_code==422
    assert c.get('/api/projects/'+pid).json()['views']['front']['calibration']['crop']==cfg['crop']
    # Resetting ROI does not reset or mutate points.
    r=c.put(base+'/calibration'+q,json={**cfg,'crop':None}); assert r.status_code==200
    assert r.json()['views']['front']['calibration']['pairs']==pairs


def test_rotated_padding_crop_rejected_by_all_calibration_endpoints(tmp_path):
    c,base,id,pid=new_view(tmp_path); q='?image_id='+id
    cfg={'rotation_deg':45,'crop':{'x':0,'y':0,'width':2,'height':2},'pairs':[pair('x','X',(10,10),(110,10),20)]}
    for method,suffix in [(c.put,'/calibration'),(c.post,'/calibration/solve'),(c.post,'/export'),(c.post,'/export/metadata')]:
        r=method(base+suffix+q,json=cfg)
        assert r.status_code==422,r.text
        assert 'does not overlap' in r.json()['detail']
    assert c.get('/api/projects/'+pid).json()['views']['front']['calibration']['crop'] is None
