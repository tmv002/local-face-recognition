import shutil
from playwright.sync_api import sync_playwright
from PIL import Image
Image.new('RGB',(1400,1900),'#144678').save('test03.png')
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'),args=['--no-sandbox'])
 for w,h in [(390,844),(1440,900)]:
  t=b.new_page(viewport={'width':w,'height':h},has_touch=w==390)
  t.set_content('<lfr-preview></lfr-preview>')
  t.add_script_tag(path='custom_components/local_face_recognition/preview.js')
  t.locator('input').set_input_files('test03.png')
  src=t.locator('#source')
  src.wait_for(state='visible')
  assert t.locator('#crop').evaluate('c=>[c.width,c.height]')==[479,650]
  r=src.bounding_box()
  print(w,r)
  assert r['width']<=w
  def pos(x,y):return (r['x']+x*r['width'],r['y']+y*r['height'])
  if w==390:
   c=t.context.new_cdp_session(t)
   for kind,x,y in [('touchStart',.2,.2),('touchMove',.7,.7),('touchEnd',.7,.7)]:
    u,v=pos(x,y)
    c.send('Input.dispatchTouchEvent',{'type':kind,'touchPoints':[] if kind=='touchEnd' else [dict(x=u,y=v)]})
  else:
   t.mouse.move(*pos(.2,.2));t.mouse.down();t.mouse.move(*pos(.7,.7));t.mouse.up()
  t.locator("div button").nth(1).wait_for(timeout=3000)
  print(t.locator('output').inner_text())
  t.locator('#clear').click()
  assert src.is_hidden()
 gpage=b.new_page(viewport={'width':1000,'height':800})
 gpage.set_content('<lfr-gallery></lfr-gallery>')
 gpage.add_script_tag(path='custom_components/local_face_recognition/gallery.js')
 gpage.evaluate("""() => {
   window.calls = [];
   const gallery = document.querySelector('lfr-gallery');
   gallery.hass = {
     language: 'en',
     callWS: async (msg) => {
       window.calls.push(msg);
       if (msg.type.endsWith('/list')) return {
         people: [{person_id: 'p1', name: 'Synthetic Known', category_id: 'known',
                   category_name: 'Known', enabled: true,
                   references: [{reference_id: 'r1', created_at: '2026-12-29T00:00:00Z'}]}],
         engine: null, runtime: {available: true, reason: null}
       };
       return {};
     }
   };
 }""")
 gpage.wait_for_function("() => document.querySelector('lfr-gallery').shadowRoot.textContent.includes('Synthetic Known')")
 text=gpage.locator('lfr-gallery').evaluate("el => el.shadowRoot.textContent")
 assert 'Known' in text and 'Add reference photo' in text, text
 assert gpage.evaluate("() => window.calls.some(c => c.type === 'local_face_recognition/gallery/list')")
 gpage.evaluate("""() => {
   const host=document.querySelector('lfr-gallery');
   window.sent=0;
   host._hass.callWS=async msg=>{
     if(msg.type.endsWith('/test_sources')) return [{entry_id:'demo',source:'camera.test',side:'640',threshold:.32,margin:.03}];
     if(!msg.type.endsWith('/test')||msg.name||msg.path) throw Error();
     window.sent++;
     if(sent===2) throw {code:'invalid_image'};
     return {width:32,height:32,ms:5,faces:[
       {box:[1,1,12,12],category:'known',name:'=test',score:.86,person_id:'p'},
       {box:[14,14,30,30],category:'unknown'}]};
   };
 }""")
 gpage.locator('#check').click()
 gpage.wait_for_function("document.querySelector('lfr-gallery').shadowRoot.querySelector('#source').value==='demo'")
 gpage.evaluate("""() => {
   const panel=document.querySelector('lfr-gallery')._test;
   const input=panel.get('folder');
   const dt=new DataTransfer();
   const file=new File(['fixture'],'=example.jpg',{type:'image/jpeg'});
   for(let i=0;i<1000;i++) dt.items.add(file);
   input.files=dt.files;
   input.dispatchEvent(new Event('change'));
 }""")
 assert gpage.evaluate('sent')==0
 gpage.locator('#start').click()
 gpage.wait_for_function("!document.querySelector('lfr-gallery')._test.running")
 assert gpage.evaluate('sent')==1000
 assert gpage.locator('#cards article').count()==6
 assert gpage.locator('#cards b').count()==10
 gpage.locator('#kind').select_option('error')
 assert gpage.locator('#cards article').count()==1
 gpage.locator('#kind').select_option('known')
 with gpage.expect_download() as download:
  gpage.locator('#csv').click()
 csv=download.value.path().read_text(encoding='utf-8-sig')
 assert "'=test" in csv and "'=example.jpg" in csv and len(csv.splitlines())==1999
 gpage.locator('#clear').click()
 assert gpage.locator('#cards article').count()==0
 gpage.evaluate("""() => {
   const host=document.querySelector('lfr-gallery');
   host._hass.callWS=async m=>{
     if(m.type.endsWith('/history_sources')) return [{entry_id:'entry',source:'camera.test'}];
     if(m.uid==='sample') return {jpeg:'AA=='};
     return {errors:0,photo_bytes:1,rows:[{observed_at:'2026-01-01T00:00:00Z',status:'unknown',
       trigger:'motion',elapsed_ms:50,settings:{threshold:.4,margin:.1},faces_count:1,
       faces:[{category:'unknown',first:.39,second:.37,gap:.02}],photo:true,correlation_id:'sample'}]};
   };
 }""")
 gpage.locator('#journal').click()
 gpage.locator('#archive article button').click()
 assert gpage.locator('#archive img').get_attribute('src')=='data:image/jpeg;base64,AA=='
 assert '0.3900' in gpage.locator('#archive').inner_text()
 gpage.locator('#normal').click()
 assert gpage.locator('#archive img').count()==0
 b.close()
