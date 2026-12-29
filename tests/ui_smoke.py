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
 b.close()
