(() => {
  const base = window.Capacitor?.isNativePlatform?.() ? 'https://mathvision-igrb.onrender.com' : '';
  const badge = document.getElementById('connection');
  let readyAt = 0, checking;
  function status(label, color = '#0369a1') {
    badge.textContent = label;
    badge.style.color = color;
    badge.dataset.state = color === '#047857' ? 'online' : color === '#b45309' ? 'warning' : 'waiting';
  }
  async function request(url, options, ms) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), ms);
    try {
      const res = await fetch(url, {...options, signal:ctrl.signal});
      const raw = await res.text();
      let data;
      try { data = JSON.parse(raw); } catch {}
      const msg = String(data?.error || '');
      if (res.status === 429) {
        if (data?.daily) throw Error(data.error);
        const seconds = Math.ceil(Number(data?.retry_after) || 60);
        throw Object.assign(Error('AI đang bận. Hãy thử lại sau ' + seconds + ' giây.'), {seconds});
      }
      if (!data || [502,503,504].includes(res.status) && !data.error)
        throw Object.assign(Error('Máy chủ chưa sẵn sàng.'), {warming:true});
      if (data.source === 'mock') throw Error('Máy chủ chưa bật AI. Không có kết quả thật cho ảnh này.');
      if (res.status >= 500 && !res.ok) throw Error(/API_KEY|PERMISSION_DENIED|403/.test(msg)
        ? 'Máy chủ cần kiểm tra khóa và quyền truy cập AI.' : 'Dịch vụ AI chưa phản hồi được. Hãy thử lại.');
      return {ok:res.ok, status:res.status, json:async()=>data};
    } catch (e) {
      if (ctrl.signal.aborted) throw Error('Đã hết thời gian chờ máy chủ. Vui lòng thử lại.');
      if (e instanceof TypeError) throw Error('Không kết nối được máy chủ. Hãy kiểm tra mạng và thử lại.');
      throw e;
    } finally { clearTimeout(timer); }
  }
  const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
  function wake() {
    if (checking) return checking;
    const end=Date.now()+110000;
    status('Đang kết nối…');
    checking = (async()=>{
      for (let attempt=0;Date.now()<end;attempt++) {
        try {
          const res=await request(base+'/api/health',{cache:'no-store'},Math.min(15000,end-Date.now()));
          const data=await res.json();
          if (!res.ok || !data.ok) throw Error('Máy chủ chưa sẵn sàng.');
          readyAt=Date.now();
          status(data.gemini?'Đã kết nối':'AI chưa bật',data.gemini?'#047857':'#b45309');
          return;
        } catch(e) {
          if(!navigator.onLine) break;
          status('Đang khởi động…');
          await wait(Math.min(8000,1500*2**attempt,Math.max(0,end-Date.now())));
        }
      }
      status('Kết nối lại','#b45309');
      throw Error('Máy chủ chưa sẵn sàng. Chạm Kết nối lại để thử tiếp.');
    })().finally(()=>{checking=null;});
    return checking;
  }
  window.mvRequest=async(url,options)=>{
    if (!navigator.onLine) throw Error('Thiết bị đang ngoại tuyến. Hãy bật mạng rồi thử lại.');
    if (Date.now()-readyAt>240000) await wake();
    for(let attempt=0;attempt<2;attempt++){
      const slow=setTimeout(()=>status('Đang chờ AI…'),6000);
      try {
        const response=await request(url,options,url.includes('/geometry/')?285000:185000);
        readyAt=Date.now();
        status('Đã kết nối','#047857');
        return response;
      } catch(e) {
        clearTimeout(slow);
        if(!attempt && e.seconds>0 && e.seconds<=65){
          const until=Date.now()+e.seconds*1000+Math.random()*1500;
          while(Date.now()<until){
            status('Thử lại sau '+Math.ceil((until-Date.now())/1000)+'s','#b45309');
            await wait(1000);
          }
          continue;
        }
        if(!attempt && e.warming){
          readyAt=0;
          await wake();
          continue;
        }
        if(!e.seconds) readyAt=0;
        status(e.seconds?'AI đang bận':'Kiểm tra kết nối','#b45309');
        throw e;
      } finally { clearTimeout(slow); }
    }
  };
  window.mvPost=async(path,data)=>{
    const res=await window.mvRequest(base+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    const result=await res.json();
    if (!res.ok || result.error) throw Error(result.error || 'Hãy kiểm tra nội dung đã nhập.');
    return result;
  };
  const refresh=()=>wake().catch(()=>{});
  badge.onclick=refresh;
  window.addEventListener('online',refresh);
  window.addEventListener('offline',()=>{readyAt=0;status('Ngoại tuyến','#b45309');});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden && Date.now()-readyAt>240000) refresh();});
  refresh();
})();
