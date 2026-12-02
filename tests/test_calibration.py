import numpy as np
import pytest
from PIL import Image
from backend.calibration import Calibration, solve, render

def pair(id,axis,a,b,d,role='fit'):
    return dict(id=id,axis=axis,a=dict(x=a[0],y=a[1]),b=dict(x=b[0],y=b[1]),distance_mm=d,role=role)

def config(*pairs,**kw): return Calibration(pairs=list(pairs),**kw)

def test_independent_scales_and_check():
    c=config(pair('x','X',(10,10),(210,10),20),pair('x2','X',(10,20),(410,20),40),pair('y','Y',(10,10),(10,110),20),pair('check','X',(20,30),(120,30),10,'check'),pair('check-y','Y',(20,30),(20,80),10,'check'))
    r=solve(c,500,200)
    assert np.allclose(r['matrix_mm_per_px'],[[.1,0],[0,.2]])
    assert (r['output_width_px'],r['output_height_px'])==(1000,800)
    assert r['warnings']==[]
    assert all(x['within_tolerance'] for x in r['residuals'])
    assert render(Image.new('RGB',(500,200)),r).size==(1000,800)

def test_least_squares_and_check_does_not_change_fit():
    r=solve(config(pair('1','X',(0,0),(100,0),10),pair('2','X',(0,10),(200,10),22),pair('3','X',(0,20),(200,20),80,'check')),300,100)
    assert r['matrix_mm_per_px'][0][0]==pytest.approx(.108)
    assert not r['residuals'][2]['within_tolerance']
    assert len(r['warnings'])==3

def test_affine_recovers_rotated_sheared_vectors_and_output():
    r=solve(config(pair('x','X',(10,10),(110,30),20),pair('y','Y',(10,10),(30,90),20),mode='affine'),200,150)
    m=np.array(r['matrix_mm_per_px']); assert np.allclose(m@np.array([100,20]),[20,0]); assert np.allclose(m@np.array([20,80]),[0,20])
    assert render(Image.new('RGB',(200,150)),r).size==(r['output_width_px'],r['output_height_px'])
    assert all(min(p['a']+p['b'])>=0 for p in r['output_pairs'])

def test_reversed_endpoints():
    r=solve(config(pair('x','X',(110,10),(10,10),10)),200,100)
    assert r['matrix_mm_per_px'][0][0]==pytest.approx(.1)
    assert r['warnings']

@pytest.mark.parametrize('c',[config(),config(pair('x','X',(0,0),(0,10),1)),config(pair('x','X',(0,0),(500,0),1)),config(pair('x','X',(0,0),(10,0),10000),pixels_per_mm=100),config(pair('x','X',(0,0),(10,0),1),mode='affine'),config(pair('x','X',(0,0),(10,10),1),pair('y','Y',(0,0),(20,20),2),mode='affine')])
def test_invalid_fit(c):
    with pytest.raises(ValueError): solve(c,200,100)

def test_render_geometry():
    im=Image.new('RGB',(100,50),'white'); im.paste('black',(20,10,40,30))
    r=solve(config(pair('x','X',(0,0),(50,0),5),pair('y','Y',(0,0),(0,25),5),pixels_per_mm=10),100,50)
    out=render(im,r)
    assert out.size==(100,100)
    assert out.getpixel((30,40))==(0,0,0)
    assert out.getpixel((10,40))==(255,255,255)


def test_checks_and_output_pitch_warnings():
    r=solve(config(pair('x','X',(0,0),(100,0),10),pair('y','Y',(0,0),(0,50),5),pair('cx','X',(0,20),(100,20),10,'check'),pixels_per_mm=2),200,100)
    assert any('missing on Y' in w for w in r['warnings'])
    assert any('pixel pitch' in w for w in r['warnings'])

@pytest.mark.parametrize('distance',[1e-320,1e-9,0.00099])
def test_reject_submicron_distance(distance):
    with pytest.raises(ValueError):
        config(pair('x','X',(0,0),(100,0),distance))


def test_affine_render_matches_transformed_reference_locations():
    # A skewed source with a black feature surrounding the reference.
    im=Image.new('RGB',(200,150),'white'); im.paste('black',(55,45,66,56))
    r=solve(config(pair('x','X',(10,10),(110,30),20),pair('y','Y',(10,10),(30,90),20),pair('check','X',(60,50),(110,60),10,'check'),mode='affine',pixels_per_mm=10),200,150)
    out=render(im,r)
    x,y=r['output_pairs'][2]['a']
    assert out.getpixel((int(x),int(y)))==(0,0,0)
    # Inverse transform at a corner in the rotated bounding box is white.
    assert out.getpixel((0,0))==(255,255,255)
    assert r['residuals'][2]['vector_error_mm']==pytest.approx(0,abs=1e-10)


def test_crop_does_not_change_fit_and_preserves_outside_references():
    pairs=[pair('x','X',(0,0),(100,0),10),pair('y','Y',(0,0),(0,50),10)]
    full=solve(config(*pairs,pixels_per_mm=10),120,80)
    r=solve(config(*pairs,pixels_per_mm=10,crop=dict(x=20,y=10,width=60,height=30)),120,80)
    assert r['matrix_mm_per_px']==full['matrix_mm_per_px']
    assert r['residuals']==full['residuals']
    assert r['output_pairs'][0]['a']==pytest.approx([-20,-20])
    assert (r['output_width_px'],r['output_height_px'])==(60,60)
    assert (r['width_mm'],r['height_mm'])==(6,6)
    im=Image.new('RGB',(120,80),'red'); im.paste('blue',(20,10,80,40))
    out=render(im,r)
    assert out.size==(60,60) and out.getpixel((30,30))==(0,0,255)
    assert im.size==(120,80)


@pytest.mark.parametrize('angle,transpose',[(90,Image.Transpose.ROTATE_270),(-90,Image.Transpose.ROTATE_90),(180,Image.Transpose.ROTATE_180)])
def test_right_angle_rotation_exact_raster_and_calibration(angle,transpose):
    im=Image.fromarray(np.arange(60*40*3,dtype=np.uint8).reshape((40,60,3)))
    if abs(angle)==90:
        pairs=[pair('x','X',(10,5),(10,35),30),pair('y','Y',(5,10),(55,10),50)]
    else:
        pairs=[pair('x','X',(5,10),(55,10),50),pair('y','Y',(10,5),(10,35),30)]
    r=solve(config(*pairs,rotation_deg=angle,pixels_per_mm=1),*im.size)
    out=render(im,r); expected=im.transpose(transpose)
    assert out.size==expected.size
    assert out.tobytes()==expected.tobytes()
    assert all(p['within_tolerance'] for p in r['residuals'])
    assert r['width_mm']==expected.width
    assert r['height_mm']==expected.height


def test_rotate_then_crop_matches_exact_transposed_region():
    im=Image.fromarray(np.arange(60*40*3,dtype=np.uint8).reshape((40,60,3)))
    pairs=[pair('x','X',(10,5),(10,35),30),pair('y','Y',(5,10),(55,10),50)]
    r=solve(config(*pairs,rotation_deg=90,pixels_per_mm=1,crop=dict(x=5,y=10,width=20,height=30)),*im.size)
    assert render(im,r).tobytes()==im.transpose(Image.Transpose.ROTATE_270).crop((5,10,25,40)).tobytes()
    assert r['output_pairs'][0]['a']==pytest.approx([30,0])


def test_fine_rotation_corrects_axis_fit_before_scaling():
    from math import atan,degrees,hypot
    angle=-degrees(atan(.1))
    pairs=[pair('x','X',(20,20),(120,30),hypot(100,10)*.2),pair('y','Y',(20,20),(12,100),hypot(8,80)*.3)]
    r=solve(config(*pairs,rotation_deg=angle,pixels_per_mm=10),150,120)
    m=np.asarray(r['matrix_mm_per_px'])
    assert m@np.array([100,10])==pytest.approx([hypot(100,10)*.2,0])
    assert m@np.array([-8,80])==pytest.approx([0,hypot(8,80)*.3])
    assert all(p['vector_error_mm']<1e-10 for p in r['residuals'])
    im=Image.new('RGB',(150,120),'white');im.paste('black',(55,45,65,55))
    out=render(im,r)
    px=10*(m@np.array([60,50])+np.asarray(r['offset_mm']))
    assert out.getpixel(tuple(np.floor(px).astype(int)))==(0,0,0)


def test_affine_crop_polygon_masks_outside_content():
    pairs=[pair('x','X',(10,10),(110,30),20),pair('y','Y',(10,10),(30,90),20)]
    r=solve(config(*pairs,mode='affine',pixels_per_mm=10,crop=dict(x=30,y=30,width=100,height=70)),200,150)
    out=render(Image.new('RGB',(200,150),'black'),r)
    assert out.getpixel((0,0))==(255,255,255)
    assert out.getpixel((out.width//2,out.height//2))==(0,0,0)
    assert r['width_mm']==out.width/10


@pytest.mark.parametrize('crop',[dict(x=0,y=0,width=41,height=50),dict(x=39,y=0,width=2,height=10),dict(x=0,y=59,width=10,height=2)])
def test_invalid_crop_in_rotated_frame(crop):
    from backend.calibration import validate_bounds
    with pytest.raises(ValueError,match='Crop outside'):
        validate_bounds(config(rotation_deg=90,crop=crop),60,40)


def test_fractional_crop_padding_not_exposing_outside_pixels():
    r=solve(config(pair('x','X',(0,0),(10,0),10),pixels_per_mm=1,crop=dict(x=0,y=0,width=10.1,height=10.1)),20,20)
    out=render(Image.new('RGB',(20,20),'black'),r)
    assert out.size==(11,11)
    assert out.getpixel((9,9))==(0,0,0)
    assert out.getpixel((10,10))==(255,255,255)


@pytest.mark.parametrize('mode',['axis','affine'])
@pytest.mark.parametrize('angle,transpose',[(90,Image.Transpose.ROTATE_270),(-90,Image.Transpose.ROTATE_90)])
def test_quarter_turn_after_anisotropic_calibration(mode,angle,transpose):
    im=Image.fromarray(np.arange(60*40*3,dtype=np.uint8).reshape((40,60,3)))
    pairs=[pair('x','X',(5,10),(55,10),50),pair('y','Y',(10,5),(10,35),60),pair('cx','X',(5,20),(55,20),50,'check')]
    r=solve(config(*pairs,mode=mode,pixels_per_mm=1),*im.size)
    rotated=[{**p,'axis':'Y' if p['axis']=='X' else 'X'} for p in pairs]
    rr=solve(config(*rotated,mode=mode,rotation_deg=angle,pixels_per_mm=1),*im.size)
    expected=render(im,r).transpose(transpose)
    out=render(im,rr)
    assert out.size==expected.size
    # The affine fit can introduce negligible floating-point rounding in bicubic resampling.
    assert np.abs(np.asarray(out,dtype=int)-np.asarray(expected,dtype=int)).max()<=1
    assert rr['width_mm']==r['height_mm'] and rr['height_mm']==r['width_mm']
    assert all(p['within_tolerance'] for p in rr['residuals'])


def test_reject_crop_entirely_in_empty_rotated_corner():
    from backend.calibration import validate_bounds
    blank=dict(x=0,y=0,width=5,height=5)
    with pytest.raises(ValueError,match='does not overlap'):
        validate_bounds(config(rotation_deg=45,crop=blank),100,100)
    # A rectangle touching the image only at its left vertex has zero area overlap.
    # A partially overlapping crop is useful and remains valid.
    validate_bounds(config(rotation_deg=45,crop=dict(x=0,y=60,width=20,height=20)),100,100)


def test_affine_reports_when_manual_rotation_can_be_cancelled():
    pairs=[pair('x','X',(10,10),(110,30),20),pair('y','Y',(10,10),(30,90),20)]
    a=solve(config(*pairs,mode='affine'),200,150)
    b=solve(config(*pairs,mode='affine',rotation_deg=12),200,150)
    assert np.allclose(a['matrix_mm_per_px'],b['matrix_mm_per_px'])
    assert any('cancel manual' in warning for warning in b['warnings'])
