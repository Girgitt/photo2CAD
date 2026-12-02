import test from 'node:test';import assert from 'node:assert/strict';import {pointFromClient,makePair,upsertPair,defaults} from '../frontend/model.js';
test('scaled canvas maps back to source coordinates',()=>{assert.deepEqual(pointFromClient(300,120,{left:100,top:20,width:800,height:400},400,200),{x:100,y:50});});
test('bounds are clamped',()=>{assert.deepEqual(pointFromClient(500,-50,{left:0,top:0,width:400,height:200},400,200),{x:399,y:0});});
test('pair validation and roles',()=>{const a={x:1,y:2},b={x:101,y:2};assert.equal(makePair('a','X',a,b,'10','check').distance_mm,10);assert.throws(()=>makePair('a','Y',a,b,10));assert.throws(()=>makePair('a','X',a,b,''));assert.throws(()=>makePair('a','X',a,null,10));});
test('default state isolated',()=>{const a=defaults();a.pairs.push('x');assert.equal(defaults().pairs.length,0);});

test('editing reference preserves identity and ordering',()=>{const p=makePair('x','X',{x:0,y:0},{x:100,y:0},10);const q={...p,id:'y'};const edited={...p,b:{x:99,y:0}};assert.deepEqual(upsertPair([p,q],edited,'x'),[edited,q]);assert.equal(p.b.x,100);assert.throws(()=>upsertPair([q],edited,'x'));});
test('reject blank, nonfinite, and submicron pair values',()=>{const a={x:0,y:0},b={x:100,y:0};for(const d of [0,0.0001,Infinity,NaN,''])assert.throws(()=>makePair('x','X',a,b,d));for(const x of ['',null,NaN,Infinity,-1])assert.throws(()=>makePair('x','X',{x,y:0},b,10));assert.deepEqual(makePair('x','X',{x:'0',y:'0'},b,10).a,a);});

import {orientedFrame,orientedPoint,sourcePoint,selectSourcePoint,dragCrop,normalizeAngle,exportFilename} from '../frontend/model.js';
test('oriented frame and inverse selection for right angle',()=>{
  const f=orientedFrame(1200,300,90);assert.equal(f.width,300);assert.equal(f.height,1200);
  assert.deepEqual(orientedPoint({x:100,y:70},f),{x:230,y:100});
  assert.deepEqual(selectSourcePoint(230,100,{left:0,top:0,width:300,height:1200},1200,300,90),{x:100,y:70});
  assert.equal(makePair('x','X',{x:100,y:70},{x:100,y:230},24,'fit',90).distance_mm,24);
});
test('arbitrary angle round trips and ignores empty corners',()=>{
  const f=orientedFrame(1200,300,-8.25),p={x:123.45,y:67.89},q=orientedPoint(p,f),r=sourcePoint(q,f);
  assert.ok(Math.abs(r.x-p.x)<1e-9&&Math.abs(r.y-p.y)<1e-9);
  assert.deepEqual(selectSourcePoint(q.x,q.y,{left:0,top:0,width:f.width,height:f.height},1200,300,-8.25),p);
  assert.equal(selectSourcePoint(0,0,{left:0,top:0,width:f.width,height:f.height},1200,300,-8.25),null);
  assert.equal(normalizeAngle(270),-90);
});
test('crop drag supports any direction, resize handles and bounded move',()=>{
  const f={width:400,height:200},a={x:100,y:100},b={x:20,y:10};
  const crop=dragCrop(a,b,f);assert.deepEqual(crop,{x:20,y:10,width:80,height:90});
  assert.deepEqual(dragCrop(b,{x:-20,y:0},f,crop,'nw'),{x:0,y:0,width:100,height:100});
  assert.deepEqual(dragCrop(a,{x:399,y:199},f,crop,'move'),{x:319,y:109,width:80,height:90});
  assert.deepEqual(dragCrop(a,{x:400,y:200},f,crop,'se'),{x:20,y:10,width:380,height:190});
  assert.equal(dragCrop(a,a,f),null);
  assert.deepEqual(dragCrop(b,{x:400,y:200},f,crop,'nw'),{x:99,y:99,width:1,height:1});
});
test('default image tools are backward compatible and filename encodes complete raster size',()=>{
  assert.equal(defaults().rotation_deg,0);assert.equal(defaults().crop,null);
  assert.equal(exportFilename('front',{width_mm:123.456789,height_mm:24.5}),'front_W123.456789mm_H24.500000mm.png');
});

import {swapsAxes,rotationPending} from '../frontend/model.js';
test('quarter-turn axis swap handles angle wraparound and fine rotations',()=>{
  for(const [a,b] of [[0,90],[90,-180],[-180,90],[170,-100],[0,-90]])assert.equal(swapsAxes(a,b),true);
  for(const [a,b] of [[0,180],[0,0],[90,90.01],[179,-179]])assert.equal(swapsAxes(a,b),false);
  for(const v of ['', ' ', 'NaN', 'Infinity', '0.01'])assert.equal(rotationPending(v,0),true);
  for(const v of ['0','360','-360'])assert.equal(rotationPending(v,0),false);
  assert.equal(rotationPending('180',-180),false);
});
test('fractional crop resize never returns a subpixel invalid width or height',()=>{
  const c={x:0.1,y:0.1,width:1,height:1},f={width:10,height:10};
  const result=dragCrop({x:0.1,y:0.1},{x:0.2,y:0.2},f,c,'nw');
  assert.ok(result.width>=1&&result.height>=1);
});
test('App rotation preserves reference identities and blocks uncommitted-angle export',async()=>{
  // Exercise actual component methods and rendered controls without a browser.
  // This is a synchronous state double, not a React DOM integration test.
  globalThis.React={Component:class{setState(update){Object.assign(this.state,typeof update==='function'?update(this.state):update);}},createElement:(type,props,...children)=>({type,props:props||{},children})};
  globalThis.document={getElementById:()=>null};
  let confirmed=false;globalThis.window={confirm:()=>confirmed};
  try{
    const {App}=await import('../frontend/app.js');const app=new App();
    const p=makePair('x','X',{x:10,y:10},{x:110,y:10},20,'fit');
    const cfg={...defaults(),pairs:[p],crop:{x:1,y:1,width:20,height:20}};
    app.select({id:'p',views:{front:{width:200,height:100,image_id:'i',filename:'f.png',calibration:cfg}}});
    app.editPair(p);app.rotate(90);assert.equal(app.state.config.rotation_deg,0);assert.deepEqual(app.state.config.crop,cfg.crop);
    confirmed=true;app.rotate(90);assert.equal(app.state.config.rotation_deg,90);assert.equal(app.state.config.crop,null);
    assert.deepEqual(app.state.config.pairs,[{...p,axis:'Y'}]);assert.equal(app.state.axis,'Y');assert.deepEqual(app.state.draft,[p.a,p.b]);assert.equal(app.state.editingId,p.id);
    app.clearDraft();app.rotate(0);assert.deepEqual(app.state.config.pairs,[p]);
    app.setState({dirty:false,result:{width_mm:40,height_mm:20,output_width_px:800,output_height_px:400,pixels_per_mm:20,warnings:[],residuals:[]},angleInput:'5'});
    confirmed=false;assert.equal(app.canLeave(),false);await assert.rejects(app.save(),/Apply the rotation/);
    let ran=false;app.run=()=>{ran=true;};app.exportMetadata();assert.equal(ran,false);
    function find(node,pred){if(!node||typeof node!=='object')return null;if(pred(node))return node;for(const c of node.children||[]){const result=find(c,pred);if(result)return result;}return null;}
    let tree=app.render();assert.equal(find(tree,n=>n.props['data-testid']==='fit-result'),null);
    assert.equal(find(tree,n=>n.type==='button'&&n.children[0]==='Generate corrected PNG').props.disabled,true);
    app.rotate(0);assert.equal(app.anglePending(),false);tree=app.render();assert.ok(find(tree,n=>n.props['data-testid']==='fit-result'));assert.equal(find(tree,n=>n.type==='button'&&n.children[0]==='Generate corrected PNG').props.disabled,false);
  }finally{delete globalThis.React;delete globalThis.document;delete globalThis.window;}
});

import {axisDeviation,snapAxisPoint,straightenDelta} from '../frontend/model.js';
test('axis lock projects the second point in the rotated viewer, not source axes',()=>{
  const a={x:100,y:70},b={x:180,y:140};
  assert.deepEqual(snapAxisPoint(a,b,'X',300,200),{x:180,y:70});
  assert.deepEqual(snapAxisPoint(a,b,'Y',300,200),{x:100,y:140});
  assert.deepEqual(snapAxisPoint(a,b,'X',300,200,90),{x:100,y:140});
  assert.deepEqual(snapAxisPoint(a,b,'Y',300,200,90),{x:180,y:70});
  for(const angle of [-179,-90,-8.25,0,13.3,90,179])for(const axis of ['X','Y']){
    const q=snapAxisPoint(a,b,axis,300,200,angle);
    assert.ok(q);assert.ok(axisDeviation(a,q,axis,angle)<1e-5);
    const f=orientedFrame(300,200,angle),before=orientedPoint(b,f),after=orientedPoint(q,f);
    assert.ok(Math.abs(before[axis.toLowerCase()]-after[axis.toLowerCase()])<1e-5);
  }
});
test('axis projection outside the source is rejected rather than clipped off-axis',()=>{
  assert.equal(snapAxisPoint({x:0,y:0},{x:20,y:0},'X',100,100,45),null);
  assert.equal(snapAxisPoint({x:'',y:0},{x:20,y:0},'X',100,100),null);
  assert.equal(axisDeviation({x:'',y:0},{x:20,y:0},'X'),Infinity);
});
test('two-point straightening computes left/right horizontal and vertical angles',()=>{
  const a={x:20,y:20},b={x:120,y:120};
  assert.equal(straightenDelta(a,b,0,'X','left'),-45);
  assert.equal(straightenDelta(a,b,0,'X','right'),135);
  assert.equal(straightenDelta(a,b,0,'Y','left'),-135);
  assert.equal(straightenDelta(a,b,0,'Y','right'),45);
  for(const angle of [-179,-91,-15.125,0,45,91,179])for(const axis of ['X','Y'])for(const direction of ['left','right']){
    const d=straightenDelta(a,b,angle,axis,direction);
    assert.ok(direction==='left'?d<=0&&d> -180:d>=0&&d<180);
    assert.ok(Math.abs(d-straightenDelta(b,a,angle,axis,direction))<1e-9);
    assert.ok(axisDeviation(a,b,axis,normalizeAngle(angle+d))<1e-8);
  }
  assert.equal(straightenDelta(a,{x:120,y:20},0,'X','left'),0);
  assert.equal(straightenDelta(a,{x:20,y:120},0,'Y','right'),0);
  assert.throws(()=>straightenDelta(a,a,0,'X','left'));
  assert.throws(()=>straightenDelta(a,{x:20.1,y:20.1},0,'X','left'));
  assert.throws(()=>straightenDelta(a,b,0,'Z','left'));
});
test('App axis lock, explicit numeric snap, affine freedom and separate straightening draft',async()=>{
  globalThis.React={Component:class{setState(update){Object.assign(this.state,typeof update==='function'?update(this.state):update);}},createElement:(type,props,...children)=>({type,props:props||{},children})};
  globalThis.document={getElementById:()=>null};globalThis.window={confirm:()=>true};
  try{
    const {App}=await import('../frontend/app.js');const app=new App();
    app.select({id:'p',views:{front:{width:200,height:100,image_id:'i',filename:'f.png'}}});
    const event=(x,y)=>({clientX:x,clientY:y,currentTarget:{getBoundingClientRect:()=>({left:0,top:0,width:app.frame().width,height:app.frame().height})}});
    app.clickImage(event(20,20));app.moveGuide(event(100,50));assert.deepEqual(app.state.guide,{x:100,y:20});app.clickImage(event(100,50));
    assert.deepEqual(app.state.draft,[{x:20,y:20},{x:100,y:20}]);assert.equal(app.state.guide,null);
    app.setState({draft:[{x:20,y:20},{x:100,y:50}],distance:'16',editingId:'x'});
    // Force a stable existing ID, so the test does not require browser crypto.
    app.changeConfig({pairs:[makePair('x','X',{x:20,y:20},{x:100,y:20},16)]});
    app.add();assert.match(app.state.error,/must follow/);assert.equal(app.state.config.pairs.length,1);
    app.snapDraft();app.add();assert.deepEqual(app.state.config.pairs[0].b,{x:100,y:20});assert.equal(app.state.draft.length,0);
    app.changeAxis('Y');app.clickImage(event(50,10));app.clickImage(event(80,70));assert.deepEqual(app.state.draft,[{x:50,y:10},{x:50,y:70}]);
    app.clearDraft();app.changeConfig({mode:'affine'});app.clickImage(event(20,20));app.clickImage(event(100,50));
    assert.deepEqual(app.state.draft,[{x:20,y:20},{x:100,y:50}]);const draft=structuredClone(app.state.draft);
    app.toggleStraighten();app.clickImage(event(20,20));app.moveGuide(event(60,40));assert.deepEqual(app.state.guide,{x:60,y:40});app.clickImage(event(60,40));
    assert.deepEqual(app.state.draft,draft);assert.equal(app.state.straightenPoints.length,2);
    await assert.rejects(app.save(),/active image tool/);
    app.straighten('X','left');assert.equal(app.state.straightenMode,false);assert.equal(app.state.straightenPoints.length,0);
    assert.ok(Math.abs(app.state.config.rotation_deg+Math.atan2(20,40)*180/Math.PI)<1e-9);
    assert.deepEqual(app.state.draft,draft);assert.deepEqual(app.state.config.pairs[0].a,{x:20,y:20});
    app.toggleStraighten();app.clickImage(event(60,40));app.toggleStraighten();assert.equal(app.state.straightenPoints.length,0);assert.deepEqual(app.state.draft,draft);
  }finally{delete globalThis.React;delete globalThis.document;delete globalThis.window;}
});

import {axisSpan} from '../frontend/model.js';
test('axis helpers reject invalid geometry and use the same projected span as pair validation',()=>{
  const a={x:10,y:20}, b={x:110,y:80};
  for(const angle of [-179,-90,-2.3,0,45,90,179]) for(const axis of ['X','Y']){
    const f=orientedFrame(300,300,angle),q=orientedPoint(a,f),r=orientedPoint(b,f);
    assert.ok(Math.abs(axisSpan(a,b,axis,angle)-Math.abs(r[axis.toLowerCase()]-q[axis.toLowerCase()]))<1e-10);
  }
  assert.equal(axisDeviation(a,b,'Z'),Infinity);
  assert.equal(axisDeviation(a,b,'X',NaN),Infinity);
  assert.ok(Number.isNaN(axisSpan(a,{x:' ',y:80},'X')));
  assert.equal(snapAxisPoint(a,b,'X',300,300,Infinity),null);
  assert.equal(snapAxisPoint(a,b,'Z',300,300),null);
  assert.equal(snapAxisPoint({x:-1,y:20},b,'X',300,300),null);
  assert.equal(snapAxisPoint(a,b,'X',50,300),null);
  assert.throws(()=>straightenDelta(a,b,NaN,'X','left'));
  assert.throws(()=>makePair('x','X',a,b,20,'fit',NaN));
});

test('App rejects degenerate second clicks and preserves the first endpoint',async()=>{
  globalThis.React={Component:class{setState(update){Object.assign(this.state,typeof update==='function'?update(this.state):update);}},createElement:(type,props,...children)=>({type,props:props||{},children})};
  globalThis.document={getElementById:()=>null};globalThis.window={confirm:()=>true};
  try{
    const {App}=await import('../frontend/app.js');const app=new App();
    app.select({id:'p',views:{front:{width:200,height:100,image_id:'i',filename:'f.png'}}});
    const click=(x,y)=>app.clickImage({clientX:x,clientY:y,currentTarget:{getBoundingClientRect:()=>({left:0,top:0,width:app.frame().width,height:app.frame().height})}});
    click(20,20);click(20,80);assert.deepEqual(app.state.draft,[{x:20,y:20}]);assert.match(app.state.error,/at least one pixel/);
    click(100,50);assert.deepEqual(app.state.draft,[{x:20,y:20},{x:100,y:20}]);assert.equal(app.state.error,'');
    app.setState({draft:[{x:20,y:20},{x:20,y:80}]});app.snapDraft();assert.match(app.state.error,/at least one pixel/);assert.equal(app.state.draft[1].y,80);
    const draft=structuredClone(app.state.draft);app.toggleStraighten();click(20,20);click(20.1,20.1);
    assert.deepEqual(app.state.straightenPoints,[{x:20,y:20}]);assert.match(app.state.error,/second straightening point/);
    click(100,40);assert.equal(app.state.straightenPoints.length,2);assert.equal(app.state.error,'');
    app.toggleStraighten();assert.deepEqual(app.state.draft,draft);
  }finally{delete globalThis.React;delete globalThis.document;delete globalThis.window;}
});

test('App protects pending angle and calibrated width while other tools or drafts are active',async()=>{
  globalThis.React={Component:class{setState(update){Object.assign(this.state,typeof update==='function'?update(this.state):update);}},createElement:(type,props,...children)=>({type,props:props||{},children})};
  let downloads=0;globalThis.document={getElementById:()=>null,createElement:()=>({click(){downloads++;}})};
  let confirmed=false;globalThis.window={confirm:()=>confirmed};
  function find(node,pred){if(!node||typeof node!=='object')return null;if(pred(node))return node;for(const c of node.children||[]){const result=find(c,pred);if(result)return result;}return null;}
  try{
    const {App}=await import('../frontend/app.js');const app=new App();
    const p=makePair('x','X',{x:10,y:10},{x:110,y:10},20,'fit');
    app.select({id:'p',views:{front:{width:200,height:100,image_id:'i',filename:'f.png',calibration:{...defaults(),pairs:[p],crop:{x:1,y:1,width:20,height:20}}}}});
    const result={width_mm:40,height_mm:20,output_width_px:800,output_height_px:400,pixels_per_mm:20,warnings:[],residuals:[]};
    app.setState({result,preview:'blob:example',angleInput:'5'});
    app.toggleStraighten();assert.equal(app.state.straightenMode,false);assert.equal(app.state.angleInput,'5');assert.match(app.state.error,/pending rotation/);
    assert.equal(find(app.render(),n=>n.type==='button'&&n.children[0]==='Straighten by two points').props.disabled,true);
    app.setState({angleInput:'0'});assert.equal(app.outputAvailable(),true);app.downloadPNG();assert.equal(downloads,1);
    app.editPair(p);assert.equal(app.outputAvailable(),false);assert.equal(find(app.render(),n=>n.props['aria-label']==='SolidCraft Canvas Width (mm)'),null);app.downloadPNG();assert.equal(downloads,1);
    app.clearDraft();assert.equal(app.outputAvailable(),true);assert.equal(app.state.result,result);
    app.toggleStraighten();assert.equal(app.outputAvailable(),false);assert.equal(app.rotate(90),false);
    const tree=app.render();assert.equal(find(tree,n=>n.props['aria-label']==='Rotation (deg)').props.disabled,true);assert.equal(find(tree,n=>n.props['aria-label']==='Axis').props.disabled,true);assert.equal(find(tree,n=>n.props['aria-label']==='Edit pair 1').props.disabled,true);
    app.editPair(p);assert.equal(app.state.draft.length,0);
    app.setState({straightenPoints:[{x:20,y:20},{x:100,y:40}]});app.straighten('X','left');assert.equal(app.state.straightenMode,true);assert.equal(app.state.straightenPoints.length,2);assert.equal(app.state.config.rotation_deg,0);assert.equal(app.state.result,result);
    app.toggleStraighten();assert.equal(app.outputAvailable(),true);app.setState({cropMode:true});assert.equal(app.outputAvailable(),false);app.downloadPNG();assert.equal(downloads,1);app.setState({cropMode:false});
    app.setState({imageError:true});assert.equal(app.outputAvailable(),false);app.downloadPNG();assert.equal(downloads,1);app.setState({imageError:false});
    confirmed=true;app.toggleStraighten();app.setState({straightenPoints:[{x:20,y:20},{x:100,y:40}]});app.straighten('X','left');assert.equal(app.state.straightenMode,false);assert.equal(app.state.config.crop,null);assert.equal(app.state.result,null);assert.ok(Math.abs(app.state.config.rotation_deg+Math.atan2(20,80)*180/Math.PI)<1e-9);assert.deepEqual(app.state.config.pairs,[p]);
  }finally{delete globalThis.React;delete globalThis.document;delete globalThis.window;}
});
