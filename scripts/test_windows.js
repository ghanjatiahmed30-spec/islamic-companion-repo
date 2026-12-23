// Dry-run: replicates WF4 window/lead-time distribution and WF9 window guard.
function toMin(hm){const [h,m]=String(hm).split(':').map(Number);return h*60+m;}
function hashStr(s){let h=0;for(const c of String(s))h=(h*31+c.charCodeAt(0))|0;return Math.abs(h);}
const WINDOWS={morning:['05:30','07:30'],midday:['11:30','13:30'],evening:['17:00','19:30'],night:['20:30','22:30']};

function distribute(N, cat, target, pending, batch=25, date='2026-12-24'){
  const [ws,we]=WINDOWS[cat].map(toMin);
  const winStart=ws, winEnd=we;
  const est=Math.ceil(pending/batch)*1.5;
  const t=Math.min(toMin(target), winEnd);
  const latest=Math.max(winStart, t-est);
  const out=[];
  for(let i=0;i<N;i++){
    const uid='user-'+i;
    const ratio=N>1?i/(N-1):0;
    let sched=winStart+ratio*(latest-winStart);
    const jitter=hashStr(uid+'|'+cat+'|'+date)%15;
    sched=Math.min(latest, sched+jitter);
    sched=Math.max(winStart, sched);
    out.push(sched);
  }
  return {out, est, winStart, winEnd, latest};
}

let fail=0;
function check(name,cond,info=''){ if(!cond)fail++; console.log(`${cond?'PASS':'FAIL'} ${name} ${info}`); }

// 1) 200 users, morning, default target 06:30, no backlog
let r=distribute(200,'morning','06:30',0);
check('200 users: all inside 05:30-07:30', r.out.every(m=>m>=toMin('05:30')&&m<=toMin('07:30')));
check('200 users: last <= 07:30', Math.max(...r.out)<=toMin('07:30'), 'max='+Math.max(...r.out));
check('200 users: last <= preferred 06:30', Math.max(...r.out)<=toMin('06:30'), 'max='+Math.max(...r.out));

// 2) same with big backlog 500 pending
r=distribute(200,'morning','06:30',500);
check('backlog 500: estimated_minutes=30', r.est===30, 'est='+r.est);
check('backlog 500: all inside window', r.out.every(m=>m>=toMin('05:30')&&m<=toMin('07:30')));
check('backlog 500: last <= 06:00 (target-lead)', Math.max(...r.out)<=toMin('06:00'), 'max='+Math.max(...r.out));

// 3) user prefers 07:45 (> window end)
r=distribute(10,'morning','07:45',500);
check('target beyond window clamps to 07:30', r.out.every(m=>m<=toMin('07:30')), 'max='+Math.max(...r.out));

// 4) no earlier than window start
r=distribute(50,'night','21:30',1000);
check('never before window start', r.out.every(m=>m>=toMin('20:30')), 'min='+Math.min(...r.out));

// 5) Queue Worker window guard
function guard(windowEnd, now){ const end=windowEnd?new Date(windowEnd):null; return end?now>end:false; }
const now=new Date('2026-12-24T08:00:00+01:00');
check('late message -> expired', guard('2026-12-24T07:30:00+01:00', now)===true);
check('in-window message -> not expired', guard('2026-12-24T13:30:00+01:00', now)===false);
check('no window_end -> not expired', guard(null, now)===false);

// 6) adaptive batch
const adapt=(pending,base=25,th=500)=>pending>th?Math.max(5,Math.floor(base/2)):base;
check('adaptive batch normal', adapt(400)===25);
check('adaptive batch throttled', adapt(800)===12);

process.exit(fail?1:0);
