(() => {
'use strict';
const $=id=>document.getElementById(id);
const types=['Trắc nghiệm','Đúng / Sai','Trả lời ngắn','Tự luận'];
const fields=['examTitle','examSubject','gradeLevel','duration','examCode','sourceText','topic','level','kind','count'];
$('examSubject').innerHTML=$('studySubject').innerHTML;
$('examSubject').value='math';
const subject=()=> $('examSubject').selectedOptions[0].textContent;
const esc=x=>String(x??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let questions=[],index=0,undo=[],key=false,timer,db,serial=0;
const current=()=>questions[index];
const jumpButtons=[...$('examJump').querySelectorAll('button')];
const anchors=jumpButtons.map(b=>$(b.dataset.go));
const main=document.querySelector('main');
function markSection(){
  if(!$('tab-exam').classList.contains('is-active') || !$('examJump').offsetHeight)return;
  const threshold=main.getBoundingClientRect().top+110;
  let active=0;
  anchors.forEach((a,i)=>{if(a.getBoundingClientRect().top<=threshold)active=i;});
  jumpButtons.forEach((b,i)=>b.setAttribute('aria-current',active===i?'location':'false'));
}
main.addEventListener('scroll',markSection,{passive:true});
window.addEventListener('mathvision:tab',markSection);
jumpButtons.forEach((b,i)=>b.onclick=()=>anchors[i].scrollIntoView({block:'start'}));
markSection();
const fresh=(text='')=>({text,type:0,options:['','','',''],answer:'',note:'',score:1,params:'',values:{},image:''});
function message(s) {
  clearTimeout(timer); $('examMessage').hidden=false; $('examMessage').textContent=s;
  timer=setTimeout(()=>$('examMessage').hidden=true,5500);
}
function run(id,fn) {
  $(id).onclick=async()=>{
    const b=$(id), label=b.textContent;
    b.disabled=true; b.textContent='Đang xử lý…';
    try {await fn();} catch(e){message(e.message||String(e));}
    finally {b.disabled=false;b.textContent=label;}
  };
}
function snapshot(){return {version:1,questions,fields:Object.fromEntries(fields.map(k=>[k,$(k).value]))};}
function remember(){undo.push(JSON.stringify(snapshot()));if(undo.length>8)undo.shift();}
function restore(data){
  if(data?.version!==1||!Array.isArray(data.questions)||!data.fields)throw Error('Tệp không đúng định dạng đề MathVision.');
  const list=data.questions.map(q=>{
    if(!Number.isInteger(q.type)||!types[q.type]||!q.values||typeof q.values!=='object'||typeof q.text!=='string'||!Array.isArray(q.options)||q.options.length!==4||!q.options.every(x=>typeof x==='string')||
      typeof q.params!=='string'||typeof q.answer!=='string'||typeof q.note!=='string'||!Number.isFinite(q.score)||q.score<0||
      (q.image&&!/^data:image\/(jpeg|png);base64,/.test(q.image)))throw Error('Câu hỏi không hợp lệ.');
    return {...fresh(),...q};
  });
  questions=list;index=0;
  for(const k of fields) if(typeof data.fields[k]==='string')$(k).value=data.fields[k];
  draw();
}
function save(){
  serial++;
  if(!db)return;
  const tx=db.transaction('draft','readwrite');
  tx.objectStore('draft').put(snapshot(),'current');
  tx.oncomplete=()=> $('saveState').textContent='Đã lưu bản nháp trên thiết bị';
  tx.onabort=()=> $('saveState').textContent='Không lưu được bản nháp. Hãy lưu đề JSON.';
}
const open=indexedDB.open('mvExam',1);
open.onupgradeneeded=()=>open.result.createObjectStore('draft');
open.onsuccess=()=>{
  db=open.result;
  const get=db.transaction('draft').objectStore('draft').get('current');
  get.onsuccess=()=>{if(!serial&&get.result)restore(get.result);else save();};
};
open.onerror=()=>message('Không thể lưu tự động. Hãy xuất JSON.');
fields.forEach(k=>$(k).oninput=save);
function summary(){
  $('summary').textContent=questions.length+' câu  ·  '+Number(questions.reduce((s,q)=>s+q.score,0).toFixed(2))+' điểm';
}
function draw(){
  summary();
  $('questions').innerHTML=questions.map((q,i)=>'<button class="'+(i===index?'current':'')+'">'+(i+1)+'. '+esc(q.text|| (q.image?'Câu từ ảnh':'Chưa nhập nội dung'))+'</button>').join('')||'<p>Chọn tài liệu, tạo bằng AI hoặc thêm câu thủ công.</p>';
  [...$('questions').children].forEach((b,i)=>b.onclick=()=>{index=i;draw();});
  const q=current(),ed=$('editor');
  ed.hidden=!q;
  if(!q)return;
  ed.innerHTML='<h3>Câu '+(index+1)+'</h3><div class="pair"><label>Dạng câu<select id="qType">'+types.map((t,i)=>'<option value="'+i+'">'+t+'</option>').join('')+'</select></label><label>Điểm<input id="qScore" type="number" min="0" step=".25"></label></div>'+
    (q.image?'<img alt="Ảnh câu hỏi" id="qImage"><button id="removeImage">Bỏ ảnh</button>':'')+
    '<label>Nội dung<textarea id="qText" rows="4"></textarea></label>'+
    (q.type===0?'<button id="suggest">Gợi ý 4 lựa chọn và đáp án</button>'+q.options.map((_,i)=>'<label>'+ 'ABCD'[i]+'<input id="op'+i+'"></label>').join(''):'')+
    '<label>Đáp án'+(q.type<2?'<select id="qAnswer"><option value="">Chưa chọn</option>'+(q.type===0?['A','B','C','D']:['Đúng','Sai']).map(x=>'<option>'+x+'</option>').join('')+'</select>':'<textarea id="qAnswer"></textarea>')+'</label>'+
    '<label>Giải thích / hướng dẫn chấm<textarea id="qNote"></textarea></label>'+
    '<details><summary>Tham số và biến thể</summary><p>Nhập a=2..9, b=1..5. Dùng {{a}} và {{b}} trong đề, {{a+b}} trong đáp án. Hỗ trợ + − * / ^ và ngoặc.</p><label>Khoảng số nguyên<input id="params" placeholder="a=2..9, b=1..5"></label><button id="sample">Chèn mẫu phép cộng</button><p id="values"></p></details>'+
    '<div class="tools"><button id="up">↑</button><button id="down">↓</button><button id="cloneQ">Nhân bản</button><button id="deleteQ">Xóa câu</button></div>';
  if(q.image){$('qImage').src=q.image;$('removeImage').onclick=()=>{remember();q.image='';commit();};}
  const bind=(id,k,obj=q)=>{
    const el=$(id);el.value=obj[k];
    el.oninput=()=>{
      obj[k]=k==='score'?Math.max(0,Number(el.value)||0):el.value;
      if(k==='params')q.values={};
      if(k==='text')$('questions').children[index].textContent=(index+1)+'. '+q.text;
      summary();save();
    };
  };
  bind('qText','text');bind('qScore','score');bind('qNote','note');bind('qAnswer','answer');bind('params','params');
  $('values').textContent=Object.entries(q.values).map(([k,v])=>k+' = '+v).join(', ');
  $('qType').value=q.type;
  $('qType').onchange=()=>{remember();q.type=Number($('qType').value);q.answer='';commit();};
  if(!q.type){
    q.options.forEach((_,i)=>bind('op'+i,i,q.options));
    run('suggest',async()=>{
      if(q.options.some(x=>x)&&!confirm('Thay 4 lựa chọn và đáp án bằng gợi ý mới?'))return;
      await generate(q);
    });
  }
  $('sample').onclick=()=>append([{...fresh('Tính {{a}} + {{b}}.'),params:'a=2..9, b=1..5',options:['{{a+b}}','{{a+b+1}}','{{a+b-1}}','{{a+b+2}}'],answer:'A'}]);
  $('deleteQ').onclick=()=>{remember();questions.splice(index,1);index=Math.max(0,index-1);commit();};
  $('cloneQ').onclick=()=>append([JSON.parse(JSON.stringify(q))]);
  for(const [k,d] of [['up',-1],['down',1]])$(k).onclick=()=>{
    if(!questions[index+d])return;
    remember();questions.splice(index,1);index+=d;questions.splice(index,0,q);commit();
  };
}
function commit(){draw();save();}
function append(list){
  if(!list.length)throw Error('Chưa có câu hỏi.');
  remember();index=questions.length;questions.push(...list);commit();
  $('editor').scrollIntoView({block:'start'});
}
$('addQ').onclick=()=>append([fresh()]);
$('undoExam').onclick=()=>{if(undo.length){restore(JSON.parse(undo.pop()));save();}else message('Chưa có thao tác để hoàn tác.');};
$('blank').onclick=()=>{if(confirm('Xóa bản nháp để tạo đề mới?')){remember();questions=[];index=0;$('sourceText').value='';$('topic').value='';clearPages();commit();}};
function shuffle(a){for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]];}}
$('mix').onclick=()=>{
  remember();shuffle(questions);
  for(const q of questions)if(q.type===0&&q.options.every(x=>x.trim())){
    const ids=[0,1,2,3];shuffle(ids);
    q.options=ids.map(i=>q.options[i]);
    if(q.answer)q.answer='ABCD'[ids.indexOf('ABCD'.indexOf(q.answer))]||'';
  }
  $('examCode').value=String((Number($('examCode').value)||100)+1);
  index=0;commit();message('Đã trộn đề. Hãy rà lại lời giải có nhắc chữ cái A–D.');
};
const scripts={};
function load(name){
  if(name==="math"&&window.math)return Promise.resolve();
  if(!scripts[name])scripts[name]=new Promise((ok,no)=>{
    const s=document.createElement('script');s.src='vendor/'+name+'.js';s.onload=ok;s.onerror=()=>no(Error('Không tải được thư viện '+name));document.head.append(s);
  });
  return scripts[name];
}
function renderQ(q,reroll=false){
  const values={};
  if(q.params.trim())for(const part of q.params.split(/[,;]/)){
    const m=part.trim().match(/^([a-z])\s*=\s*(-?\d+)\.\.(-?\d+)$/);
    if(!m||+m[2]>+m[3]||Math.max(Math.abs(+m[2]),Math.abs(+m[3]))>100000)throw Error('Kiểm tra tham số. Ví dụ a=1..9');
    const [,name,lo,hi]=m;
    values[name]=!reroll&&Number.isInteger(q.values[name])&&q.values[name]>=+lo&&q.values[name]<=+hi?q.values[name]:+lo+Math.floor(Math.random()*(+hi-lo+1));
  }
  q.values=values;
  function substitute(str){
    return str.replace(/\{\{(.*?)\}\}/g,(_,expr)=>{
      const plain=expr.replace(/−/g,'-').replace(/[a-z]/g,k=>Object.hasOwn(values,k)?'('+values[k]+')':'?');
      if(!/^[0-9+\-*/^().\s]{1,120}$/.test(plain))throw Error('Biểu thức tham số không hợp lệ.');
      const n=math.evaluate(plain);
      if(!Number.isFinite(n))throw Error('Tham số không hợp lệ, hãy đổi giá trị.');
      return String(+n.toPrecision(12));
    });
  }
  return {...q,text:substitute(q.text),answer:substitute(q.answer),options:q.options.map(substitute),note:substitute(q.note)};
}
run('reroll',async()=>{await load('math');remember();questions.forEach(q=>renderQ(q,true));commit();message('Đã chọn lại giá trị. Bấm Xem đề để kiểm tra.');});
function parse(s){
  const parts=s.trim().split(/\s+(?=(?:câu(?:\s+hỏi)?|question|bài)\s*\d+\s*[.):\-])|\n\s*(?=\d+[.)]\s+)/iu);
  return parts.map(part=>{
    const chunks=part.replace(/^(?:(?:câu(?:\s+hỏi)?|question|bài)\s*)?\d+\s*[.):\-]\s*/iu,'').split(/\s+(?:đáp án|answer)\s*[:\-]\s*/i);
    const opts=chunks[0].split(/\s+[A-D][.)]\s*/);
    const q=fresh(opts[0].trim());
    if(opts.length===5)q.options=opts.slice(1).map(x=>x.trim());
    else {q.text=chunks[0].trim();q.type=2;}
    q.answer=(chunks[1]||'').trim();
    if(q.type===2&&/^(Đúng|Sai)$/i.test(q.answer)){q.type=1;q.answer=/^đ/i.test(q.answer)?'Đúng':'Sai';}
    if(!q.type)q.answer=q.answer.match(/^[A-D]/i)?.[0]?.toUpperCase()||'';
    return q;
  }).filter(q=>q.text);
}
run('split',()=>append(parse($('sourceText').value)));
run('selection',()=>{
  const t=$('sourceText'),s=t.value.slice(t.selectionStart,t.selectionEnd);
  if(!s.trim())throw Error('Bôi đen nội dung câu trong văn bản nguồn trước.');
  append(parse(s));
});

let pages=[],rect,start,renderId=0;
const cv=$('pageImage');
function clearPages(){renderId++;pages=[];$('pagebox').hidden=true;$('page').replaceChildren();rect=null;cv.width=1;}
$('clearSource').onclick=()=>{clearPages();$('sourceText').value='';save();};
function addText(s){$('sourceText').value=[$('sourceText').value,s].filter(Boolean).join('\n');save();}
async function showPage(i){
  if(!pages[i])return;
  const id=++renderId;
  $('clip').disabled=true;$('ocrRegion').disabled=true;
  $('page').value=i;rect=null;$('region').hidden=true;
  const temp=document.createElement('canvas'),ctx=temp.getContext('2d'),p=pages[i];
  if(p.pdf){
    const page=await p.pdf.getPage(p.n);
    const v=page.getViewport({scale:1});
    const viewport=page.getViewport({scale:Math.min(2.5,2000/Math.max(v.width,v.height))});
    temp.width=viewport.width;temp.height=viewport.height;
    await page.render({canvasContext:ctx,viewport}).promise;
  } else {
    const img=await createImageBitmap(p.file);
    const scale=Math.min(1,2000/Math.max(img.width,img.height));
    temp.width=img.width*scale;temp.height=img.height*scale;
    ctx.fillStyle='white';ctx.fillRect(0,0,temp.width,temp.height);ctx.drawImage(img,0,0,temp.width,temp.height);img.close();
  }
  if(id!==renderId)return;
  $('paper').style.maxWidth=(62*temp.width/temp.height)+'vh';
  cv.width=temp.width;cv.height=temp.height;cv.getContext('2d').drawImage(temp,0,0);
  $('pagebox').hidden=false;$('clip').disabled=false;$('ocrRegion').disabled=false;
}
$('reference').onchange=async e=>{
  const files=[...e.target.files];e.target.value='';
  try{
    for(const f of files){
      if(f.size>35000000)throw Error('Mỗi tệp tối đa 35 MB.');
      if(/\.json$/i.test(f.name)){
        if(!questions.length||confirm('Thay bản nháp bằng đề đã lưu?')){remember();restore(JSON.parse(await f.text()));clearPages();save();}
      }else if(/\.docx$/i.test(f.name)){
        await load('fflate');
        const doc=fflate.unzipSync(new Uint8Array(await f.arrayBuffer()),{filter:item=>item.name==='word/document.xml'&&item.originalSize<12000000})['word/document.xml'];
        if(!doc)throw Error('Không tìm thấy văn bản Word.');
        const xml=new DOMParser().parseFromString(fflate.strFromU8(doc),'application/xml');
        addText([...xml.getElementsByTagNameNS('*','p')].map(p=>[...p.getElementsByTagNameNS('*','t')].map(t=>t.textContent).join('')).join('\n'));
        message('Đã lấy chữ từ Word. Với hình hoặc công thức phức tạp, dùng PDF để cắt.');
      }else if(/\.pdf$/i.test(f.name)){
        await load('pdf');pdfjsLib.GlobalWorkerOptions.workerSrc='vendor/pdf.worker.js';
        const pdf=await pdfjsLib.getDocument({data:await f.arrayBuffer(),isEvalSupported:false}).promise;
        const lines=[];
        for(let n=1;n<=pdf.numPages;n++){
          pages.push({pdf,n});
          if(n<=60){
            const page=await pdf.getPage(n),content=await page.getTextContent();
            lines.push(content.items.map(t=>t.str+(t.hasEOL?'\n':' ')).join(''));
          }
        }
        addText(lines.join('\n').trim());
        if(pdf.numPages>60)message('Tự lấy chữ 60 trang đầu. Có thể cắt trên mọi trang.');
      }else if(f.type.startsWith('image/'))pages.push({file:f});
      else if(/\.txt$/i.test(f.name))addText(await f.text());
      else throw Error('Định dạng chưa hỗ trợ.');
    }
    $('page').replaceChildren(...pages.map((_,i)=>new Option('Trang '+(i+1),i)));
    if(pages.length)await showPage(0);
  }catch(err){message(err.message);}
};
$('page').onchange=()=>showPage(+$('page').value).catch(e=>message(e.message));
run('prevPage',()=>showPage(+$('page').value-1));
run('nextPage',()=>showPage(+$('page').value+1));
function position(e){
  const b=cv.getBoundingClientRect(),clamp=x=>Math.min(1,Math.max(0,x));
  return [clamp((e.clientX-b.left)/b.width),clamp((e.clientY-b.top)/b.height)];
}
cv.onpointerdown=e=>{cv.setPointerCapture(e.pointerId);start=position(e);};
cv.onpointermove=e=>{
  if(!start)return;
  const [x,y]=position(e);
  rect=[Math.min(start[0],x),Math.min(start[1],y),Math.abs(start[0]-x),Math.abs(start[1]-y)];
  $('region').hidden=false;
  ['left','top','width','height'].forEach((k,i)=>$('region').style[k]=rect[i]*100+'%');
};
cv.onpointercancel=cv.onpointerup=()=>{start=null;};
$('resetClip').onclick=()=>{rect=null;$('region').hidden=true;};
function crop(){
  const [x,y,w,h]=rect||[0,0,1,1],c=document.createElement('canvas');
  c.width=w*cv.width;c.height=h*cv.height;
  if(c.width<10||c.height<10)throw Error('Hãy khoanh vùng lớn hơn.');
  c.getContext('2d').drawImage(cv,-x*cv.width,-y*cv.height);
  return c.toDataURL('image/jpeg',.91);
}
run('clip',()=>append([{...fresh(),image:crop(),type:2}]));
run('ocrRegion',async()=>{const d=await mvPost('/api/ocr',{image:crop()});if(!d.text)throw Error('Chưa đọc được chữ.');addText(d.text);message('Đã thêm chữ vào văn bản nguồn.');});
async function generate(q){
  const n=q?1:Number($('count').value),src=$('sourceText').value.trim();
  if(!Number.isInteger(n)||n<1||n>15)throw Error('Chọn từ 1 đến 15 câu.');
  if(!q&&!src&&!$('topic').value.trim())throw Error('Nhập chủ đề hoặc văn bản nguồn. Với ảnh, hãy bấm Đọc chữ bằng AI.');
  if(q&&!q.text.trim()&&!q.image)throw Error('Nhập nội dung câu trước.');
  const task=q?'Giữ nguyên câu hỏi, đề xuất 4 phương án có đúng một đáp án đúng. Câu hỏi: '+q.text:
    'Soạn đề mới. Chủ đề: '+$('topic').value+'\nTài liệu tham khảo:\n'+src;
  const problem='Soạn '+n+' câu hỏi '+(q?'Trắc nghiệm':$('kind').value)+' môn '+subject()+' lớp '+$('gradeLevel').value+' mức '+$('level').value+'. '+task+
    '\nĐịnh dạng bắt buộc: mỗi câu là một bước trong steps, title là nguyên văn câu hỏi, explanation là các dòng theo mẫu sau, không thêm markdown:\nA. lựa chọn thứ nhất\nB. lựa chọn thứ hai\nC. lựa chọn thứ ba\nD. lựa chọn thứ tư\nĐáp án: B\nGiải thích: lý do ngắn gọn\nVới câu khác trắc nghiệm bỏ A-D, ghi Đáp án: Đúng hoặc Sai hoặc câu trả lời. Đáp án trắc nghiệm chỉ ghi chữ cái đúng. Không đặt đáp án vào title.';
  if(problem.length>24000)throw Error('Văn bản quá dài. Hãy chọn phần tài liệu ngắn hơn.');
  const original=q&&JSON.stringify(q);
  const d=await mvPost('/api/study/solve',{subject:'other',problem,images:q?.image?[q.image]:[]});
  const list=(d.steps||[]).map(st=>{
    const lines=String(st.explanation).replace(/\*\*/g,'').replace(/\\n(?=[A-D][.)]|Giải thích|Đáp án|[^a-zA-Z])/g,'\n');
    const opts=[...lines.matchAll(/(?:^|\s)[A-D][.)]\s*(.*?)(?=\s+[A-D][.)]\s*|\s+Đáp án\s*:|$)/gis)].map(m=>m[1].trim());
    const ans=lines.match(/Đáp án\s*:\s*(.*?)(?=\s*Giải thích\s*:|$)/is)?.[1].trim()||'';
    const item=fresh(String(st.title||'').replace(/^Câu\s*\d+\s*[:.)]\s*/i,''));
    item.note=lines.split(/Giải thích\s*:/i)[1]?.trim()||'';
    if(opts.length===4&&new Set(opts).size===4&&/^[A-D]\b/i.test(ans)){item.options=opts;item.answer=ans[0].toUpperCase();}
    else if(!q&&$('kind').value!==types[0]&&ans){item.type=/^(Đúng|Sai)$/i.test(ans)?1:$('kind').value===types[3]?3:2;item.answer=item.type===1?(/^đ/i.test(ans)?'Đúng':'Sai'):ans;}
    else throw Error('AI chưa trả đủ lựa chọn hoặc đáp án. Hãy thử lại với ít câu hơn.');
    return item;
  });
  if(list.length!==n||list.some(x=>!x.text))throw Error('AI trả thiếu câu. Hãy thử lại với ít câu hơn.');
  if(q){
    if(!questions.includes(q)||JSON.stringify(q)!==original)throw Error('Câu đã thay đổi trong khi chờ. Hãy thử lại.');
    remember();Object.assign(q,{options:list[0].options,answer:list[0].answer,note:list[0].note});commit();
  }else append(list);
  message('Đã thêm gợi ý AI. Hãy kiểm tra lại đáp án.');
}
run('generate',()=>generate(null));
run('backup',async()=>{
  const text=JSON.stringify(snapshot());
  if(window.Capacitor?.isNativePlatform())return ExamNative.save({text});
  const a=document.createElement('a');a.download='MathVision.json';a.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
});
function output(){
  const out=$('output');
  out.replaceChildren();
  function put(text,tag='div',parent=out){
    const el=document.createElement(tag);window.renderExamMath(el,text);parent.append(el);return el;
  }
  put($('examTitle').value,'h2');
  put([subject(),$('gradeLevel').value,$('duration').value+' phút','Mã đề '+$('examCode').value].filter(Boolean).join('   ·   '));
  put('Họ tên ....................................................................   Lớp ...........');
  const items=questions.map(q=>renderQ(q));
  items.forEach((q,i)=>{
    if(!q.text.trim()&&!q.image)throw Error('Câu '+(i+1)+' thiếu nội dung.');
    const box=put('','section');
    put('Câu '+(i+1)+' ('+q.score+' điểm)   '+q.text,'strong',box);
    if(q.image){const img=document.createElement('img');img.src=q.image;box.append(img);}
    if(!q.type){
      if(q.options.some(x=>!x.trim())||new Set(q.options.map(x=>x.trim())).size!==4)throw Error('Kiểm tra 4 lựa chọn khác nhau ở câu '+(i+1)+'.');
      q.options.forEach((x,j)=>put('ABCD'[j]+'. '+x,'div',box));
    }else put(q.type===1?'□ Đúng       □ Sai':'........................................................................................','div',box);
  });
  if(key){
    put('Đáp án và hướng dẫn chấm','h2').className='key';
    items.forEach((q,i)=>put((i+1)+'. '+(q.answer||'Chưa có đáp án')+'   '+q.note,'section'));
  }
  save();
}
run('preview',async()=>{
  if(!questions.length)throw Error('Thêm câu hỏi trước khi xem đề.');
  if(questions.some(q=>q.params||JSON.stringify([q.text,q.answer,q.note,q.options]).includes('{{')))await load('math');
  key=false;output();$('toggleKey').textContent='Hiện đáp án';
  document.querySelector('.exam-grid').hidden=true;document.querySelector('.exam-head').hidden=true;
  $('examView').hidden=false;document.querySelector('main').scrollTop=0;
});
$('backEdit').onclick=()=>{$('examView').hidden=true;document.querySelector('.exam-grid').hidden=false;document.querySelector('.exam-head').hidden=false;};
$('toggleKey').onclick=()=>{key=!key;output();$('toggleKey').textContent=key?'Ẩn đáp án':'Hiện đáp án';};
run('copyExam',async()=>{const clone=$('output').cloneNode(true);
  clone.querySelectorAll('.katex').forEach(el=>el.replaceWith(el.querySelector('annotation')?.textContent||el.textContent));
  clone.querySelectorAll('div,section,h2,strong').forEach(el=>el.append('\n'));
  await navigator.clipboard.writeText(clone.textContent);message('Đã sao chép văn bản. Hãy dùng PDF để giữ ảnh.');});
run('printExam',async()=>{await document.fonts.ready;if(window.Capacitor?.isNativePlatform())await ExamNative.print();else window.print();});
draw();
})();
