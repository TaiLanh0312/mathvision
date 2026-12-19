(() => {
  const base = window.Capacitor?.isNativePlatform?.() ? 'https://mathvision-igrb.onrender.com' : '';
  const badge = document.getElementById('connection');
  let readyAt = 0, checking;
  function status(label, color = '#0369a1') {
    badge.textContent = label;
    badge.style.color = color;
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
      if (res.status === 429 || /RESOURCE_EXHAUSTED|quota|429/.test(msg))
        throw Error('AI đã chạm giới hạn sử dụng. Hãy thử lại sau ' + (Number(data?.retry_after) || 60) + ' giây.');
      if ([502,503,504].includes(res.status) && !data)
        throw Error('Máy chủ tạm bận. Hãy thử lại sau ít phút.');
      if (!data) throw Error('Máy chủ trả về dữ liệu không đọc được. Hãy thử lại.');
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
  function wake() {
    if (checking) return checking;
    status('Đang kết nối…');
    checking = (async()=>{
      for (let i=0;i<2;i++) {
        try {
          const res = await request(base+'/api/health',{cache:'no-store'},45000);
          const data = await res.json();
          if (!res.ok || !data.ok) throw Error('Máy chủ chưa sẵn sàng.');
          readyAt=Date.now();
          status(data.gemini?'Đã kết nối':'AI chưa bật', data.gemini?'#047857':'#b45309');
          return;
        } catch(e) {
          if (i) { status('Thử kết nối lại','#b45309'); throw e; }
          status('Đang thử lại…');
        }
      }
    })().finally(()=>{checking=null;});
    return checking;
  }
  window.mvRequest=async(url,options)=>{
    if (!navigator.onLine) throw Error('Thiết bị đang ngoại tuyến. Hãy bật mạng rồi thử lại.');
    if (Date.now()-readyAt>240000) await wake();
    try {
      const response=await request(url,options,url.includes('/geometry/')?290000:190000);
      readyAt=Date.now();
      status('Đã kết nối','#047857');
      return response;
    } catch(e) {readyAt=0; status('Kiểm tra kết nối','#b45309'); throw e;}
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
