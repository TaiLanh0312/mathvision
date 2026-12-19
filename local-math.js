// Polynomial coefficients in ascending powers of (x - point).
// Restrict to integer arithmetic so cancellations and signs are exact.
(() => {
  const trim=a=>{while(a.length>1&&a.at(-1)===0n)a.pop();return a;};
  function add(a,b,sign=1n){
    return trim(Array.from({length:Math.max(a.length,b.length)},(_,i)=>(a[i]||0n)+sign*(b[i]||0n)));
  }
  function mul(a,b){
    if(a.length+b.length>30)throw Error();
    const c=Array(a.length+b.length-1).fill(0n);
    a.forEach((x,i)=>b.forEach((y,j)=>{c[i+j]+=x*y;}));
    if(c.some(x=>x.toString().length>120))throw Error();
    return trim(c);
  }
  function polynomial(node,p){
    if(node.isParenthesisNode)return polynomial(node.content,p);
    if(node.isSymbolNode&&node.name==='x')return [p,1n];
    if(node.isConstantNode&&Number.isSafeInteger(node.value))return [BigInt(node.value)];
    if(!node.isOperatorNode)throw Error();
    const a=polynomial(node.args[0],p);
    if(node.args.length===1&&node.op==='-')return mul(a,[-1n]);
    const b=polynomial(node.args[1],p);
    if(node.op==='*')return mul(a,b);
    if(node.op==='+')return add(a,b);
    if(node.op==='-')return add(a,b,-1n);
    if(node.op==='^'&&b.length===1&&b[0]>0n&&b[0]<=12n){
      let res=[1n];for(let i=0;i<b[0];i++)res=mul(res,a);return res;
    }
    throw Error();
  }
  function fraction(s,p){
    if(!/^[x0-9+*/^() -]{1,110}$/.test(s))throw Error();
    let n=math.parse(s);
    while(n.isParenthesisNode)n=n.content;
    if(n.op!=='/')return [polynomial(n,p),[1n]];
    const den=polynomial(n.args[1],p);
    if(den.length===1&&!den[0])throw Error();
    return [polynomial(n.args[0],p),den];
  }
  function ratio(a,b){
    if(b<0n)return ratio(-a,-b);
    let x=a<0n?-a:a,y=b;
    while(y)[x,y]=[y,x%y];
    return b===x?String(a/x):'\\frac{'+a/x+'}{'+b/x+'}';
  }
  const tex=s=>'\\('+s+'\\)';
  window.localMath=problem=>{
    const answer=(title,reason,value)=>({subject:'Toán',source:'local',title,recognized_problem:problem,
      steps:[{title:'Phân tích',explanation:reason}],answer:value});
    try{
      const s=problem.toLowerCase().replace(/−/g,'-').replace(/²/g,'^2').replace(/³/g,'^3').trim();
      const lim=s.match(/^(?:tính\s+)?(?:giới hạn|lim)\s+(.+?)\s+(?:khi\s+)?x\s*(?:->|→|tiến đến|tiến tới)\s*(-?\d{1,8})([+-]?)$/);
      if(lim){
        const [,body,point,side]=lim;
        const [a,b]=fraction(body,BigInt(point));
        const m=a.findIndex(x=>x!==0n),n=b.findIndex(x=>x!==0n);
        if(m<0)return answer('Giới hạn','Tử số đồng nhất bằng 0.',tex('0'));
        const detail='Khai triển theo '+tex('t=x-('+point+')')+'. Bậc thấp nhất khác 0 của tử và mẫu lần lượt là '+m+' và '+n+'. ';
        if(m>=n)return answer('Giới hạn',detail+'Rút gọn các lũy thừa chung rồi cho t tiến đến 0.',tex(m>n?'0':ratio(a[m],b[n])));
        const inf=negative=>tex((negative?'-':'+')+'\\infty');
        const negative=a[m]*b[n]<0n, right=inf(negative),left=inf((n-m)%2?!negative:negative);
        return answer('Giới hạn',detail+'Bên trái được '+left+', bên phải được '+right+'.',
          side==='-'?left:side==='+'||right===left?right:'Giới hạn hai phía không tồn tại.');
      }
      const eq=s.replace(/^(?:giải\s+)?(?:phương trình\s*)?:?\s*/,'').split('=');
      if(eq.length!==2||!s.includes('x'))return null;
      const [a,b]=fraction(eq[0],0n),[c,d]=fraction(eq[1],0n);
      if(b.length>2||d.length>2)return null;
      const diff=add(mul(a,d),mul(c,b),-1n);
      if(diff.length>3)return null;
      const excluded=[...new Set([b,d].filter(t=>t.length===2).map(t=>ratio(-t[0],t[1])))];
      const domain='\\mathbb{R}'+(excluded.length?'\\setminus\\{'+excluded.join(',')+'\\}':'');
      const intro='Điều kiện '+tex('x\\in '+domain)+'. ';
      if(diff.length===3){
        const [c,b,a]=diff,delta=b*b-4n*a*c;
        const detail=intro+'Sau khi quy đồng, phương trình bậc hai có '+tex('\\Delta='+delta)+'. ';
        if(delta<0n)return answer('Giải phương trình',detail,'Vô nghiệm trên ℝ.');
        if(delta>BigInt(Number.MAX_SAFE_INTEGER))return null;
        const sqrt=BigInt(Math.floor(Math.sqrt(Number(delta))));
        if(sqrt*sqrt!==delta)return null;
        const roots=[...new Set([ratio(-b+sqrt,2n*a),ratio(-b-sqrt,2n*a)])].filter(r=>!excluded.includes(r));
        return answer('Giải phương trình',detail+'Dùng '+tex('x=\\frac{-b\\pm\\sqrt{\\Delta}}{2a}')+' rồi đối chiếu điều kiện.',
          roots.length?roots.map(r=>tex('x='+r)).join(', '):'Vô nghiệm vì các nghiệm tìm được làm mẫu bằng 0.');
      }
      if(diff.length===1)return answer('Giải phương trình',intro+'Quy đồng và chuyển vế được '+tex(diff[0]+'=0')+'.',
        diff[0]?'Vô nghiệm trên ℝ.':tex('x\\in '+domain));
      const root=ratio(-diff[0],diff[1]);
      return answer('Giải phương trình',intro+'Quy đồng và thu gọn được '+tex(diff[1]+'x='+(-diff[0]))+'.',
        excluded.includes(root)?'Vô nghiệm vì nghiệm tìm được làm mẫu bằng 0.':tex('x='+root));
    }catch{return null;}
  };
})();
