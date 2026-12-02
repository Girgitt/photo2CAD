import io, json, os, re, threading, uuid, warnings
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
except ImportError:
    HEIF_AVAILABLE = False
else:
    register_heif_opener(thumbnails=False, depth_images=False)
    HEIF_AVAILABLE = True
from pydantic import BaseModel, Field
from .calibration import Calibration, solve, render, validate_bounds, export_filename

ROOT=Path(__file__).resolve().parents[1]
View=Literal['front','top','left','right','rear','bottom']
MAX_UPLOAD=25*1024*1024
MAX_SOURCE_PIXELS=40_000_000
Image.MAX_IMAGE_PIXELS=MAX_SOURCE_PIXELS
class NewProject(BaseModel):
    name: str=Field(min_length=1,max_length=100)

def create_app(data_dir=None):
    app=FastAPI(title='Photo2CAD',version='0.1.4')
    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # FastAPI's default JSON encoder cannot serialize NaN/Infinity in
        # Pydantic error inputs. Keep the actionable field and message only.
        return JSONResponse(status_code=422, content={'detail': [
            {'loc': list(e['loc']), 'msg': e['msg'], 'type': e['type']}
            for e in exc.errors()
        ]})
    data=Path(data_dir or os.environ.get('PHOTO2CAD_DATA', ROOT/'data')).resolve()
    data.mkdir(parents=True,exist_ok=True)
    lock=threading.RLock()
    def folder(pid):
        if not re.fullmatch(r'[0-9a-f]{32}',pid) or not (data/pid/'project.json').is_file():
            raise HTTPException(404,'Project not found')
        return data/pid
    def load(pid):
        return json.loads((folder(pid)/'project.json').read_text())
    def save(path,obj):
        tmp=path/'project.tmp'; tmp.write_text(json.dumps(obj,indent=2)); tmp.replace(path/'project.json')
    def get_view(pid,view):
        project=load(pid); entry=project['views'].get(view)
        if not entry: raise HTTPException(404,'Upload a photograph for this view first')
        return folder(pid),project,entry
    def compute(entry,config):
        try: return solve(config,entry['width'],entry['height'])
        except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    @app.get('/api/health')
    def health(): return {'status':'ok'}
    @app.get('/api/projects')
    def list_projects():
        with lock:
            return [json.loads(p.read_text()) for p in sorted(data.glob('*/project.json'))]
    @app.post('/api/projects',status_code=201)
    def create(body:NewProject):
        name=body.name.strip()
        if not name: raise HTTPException(422,'Project name cannot be blank')
        with lock:
            pid=uuid.uuid4().hex; path=data/pid; path.mkdir(); project={'id':pid,'name':name,'views':{}}
            save(path,project); return project
    @app.get('/api/projects/{pid}')
    def read(pid:str):
        with lock: return load(pid)
    @app.put('/api/projects/{pid}/views/{view}/image')
    def upload(pid:str,view:View,file:UploadFile=File(...)):
        folder(pid)
        raw=file.file.read(MAX_UPLOAD+1)
        if len(raw)>MAX_UPLOAD: raise HTTPException(413,'Maximum upload size is 25 MiB')
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(raw)) as im:
                    source_format = im.format
                    if source_format not in ('JPEG','PNG','WEBP','AVIF','HEIF','MPO'):
                        raise ValueError(f'Detected format {source_format}; use JPEG, PNG, WebP, AVIF or HEIC/HEIF (including MPO JPEG)')
                    if im.width*im.height>MAX_SOURCE_PIXELS: raise ValueError('Source exceeds 40 MP')
                    source_frames = getattr(im, 'n_frames', 1)
                    # MPO frame zero is the main JPEG; HEIF plugin opens its designated primary image.
                    # Do not silently select a frame from an animation.
                    if source_frames != 1 and source_format not in ('MPO', 'HEIF'):
                        raise ValueError(f'Detected {source_format} with {source_frames} frames; use a single-frame photograph')
                    if source_format == 'MPO':
                        im.seek(0)
                    oriented=ImageOps.exif_transpose(im)
                    if 'A' in oriented.getbands() or 'transparency' in oriented.info:
                        rgba=oriented.convert('RGBA')
                        normalized=Image.new('RGB',rgba.size,'white')
                        normalized.paste(rgba,mask=rgba.getchannel('A'))
                    else:
                        normalized=oriented.convert('RGB')
                    normalized.info.clear()  # No inherited EXIF or other metadata.
        except UnidentifiedImageError as exc:
            # ISO BMFF brands can identify HEIF even when its decoder is absent.
            brand = raw[8:12] if raw[4:8] == b'ftyp' else b''
            if brand in (b'heic', b'heix', b'hevc', b'hevx', b'mif1', b'msf1', b'heim', b'heis') and not HEIF_AVAILABLE:
                detail = 'HEIF/HEIC container detected; install pillow-heif in the application Python environment and restart the server'
            else:
                detail = 'Cannot decode image; verify the file contents and installed image codecs (JPEG, PNG, WebP, AVIF, HEIC/HEIF)'
                if brand:
                    detail += f'; ISO BMFF brand: {brand.decode("ascii", errors="replace")!r}'
            raise HTTPException(422, 'Invalid or unsupported image: '+detail) from exc
        except (ValueError,OSError,Image.DecompressionBombError,Image.DecompressionBombWarning,RuntimeError) as exc:
            raise HTTPException(422,'Invalid or unsupported image: '+str(exc)) from exc
        with lock:
            path=folder(pid); project=load(pid); image_id=uuid.uuid4().hex
            normalized.save(path/f'{image_id}.png'); (path/f'{image_id}.original').write_bytes(raw)
            entry={'image_id':image_id,'filename':Path(file.filename or 'photo').name,'width':normalized.width,'height':normalized.height,'source_format':source_format,'source_frames':source_frames,'calibration':Calibration().model_dump()}
            project['views'][view]=entry; save(path,project); return project
    @app.get('/api/projects/{pid}/views/{view}/image')
    def source(pid:str,view:View,image_id:str|None=None):
        with lock:
            path,_,entry=get_view(pid,view)
            if image_id is not None and entry['image_id']!=image_id:
                raise HTTPException(409,'Image changed; reload project')
            return FileResponse(path/f"{entry['image_id']}.png",headers={'Cache-Control':'no-store'})
    @app.put('/api/projects/{pid}/views/{view}/calibration')
    def store(pid:str,view:View,config:Calibration,image_id:str):
        with lock:
            path,project,entry=get_view(pid,view)
            if entry['image_id']!=image_id: raise HTTPException(409,'Image changed; reload project')
            try: validate_bounds(config,entry['width'],entry['height'])
            except ValueError as exc: raise HTTPException(422,str(exc)) from exc
            entry['calibration']=config.model_dump(); save(path,project); return project
    @app.post('/api/projects/{pid}/views/{view}/calibration/solve')
    def fit(pid:str,view:View,config:Calibration,image_id:str):
        with lock:
            _,_,entry=get_view(pid,view)
            if entry['image_id']!=image_id: raise HTTPException(409,'Image changed; reload project')
            return compute(entry,config)
    @app.post('/api/projects/{pid}/views/{view}/export')
    def export(pid:str,view:View,config:Calibration,image_id:str):
        with lock:
            path,_,entry=get_view(pid,view)
            if entry['image_id']!=image_id: raise HTTPException(409,'Image changed; reload project')
            result=compute(entry,config)
            with Image.open(path/f"{entry['image_id']}.png") as im:
                corrected=render(im,result)
            buffer=io.BytesIO(); dpi=config.pixels_per_mm*25.4
            corrected.save(buffer,format='PNG',dpi=(dpi,dpi))
            return Response(buffer.getvalue(),media_type='image/png',headers={'Content-Disposition':f'attachment; filename="{export_filename(view,result)}"','Cache-Control':'no-store'})
    @app.post('/api/projects/{pid}/views/{view}/export/metadata')
    def metadata(pid:str,view:View,config:Calibration,image_id:str):
        with lock:
            _,_,entry=get_view(pid,view)
            if entry['image_id']!=image_id: raise HTTPException(409,'Image changed; reload project')
            return {'project_id':pid,'view':view,'source':{k:v for k,v in entry.items() if k!='calibration'},'calibration':config.model_dump(),'result':compute(entry,config)}
    app.mount('/',StaticFiles(directory=ROOT/'frontend',html=True),name='frontend')
    return app

app=create_app()
