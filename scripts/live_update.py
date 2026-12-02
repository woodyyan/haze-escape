#!/usr/bin/env python3
"""HazeEscape 数据管线：抓取云量 / PM2.5 / 实测站 / 卫星图，物化计算「逃离半径」，输出 live_data.json。

用法:
  python3 scripts/live_update.py                      # 输出到 public/data（本地预览）
  python3 scripts/live_update.py --out data           # 输出到指定目录（GitHub Actions）
  python3 scripts/live_update.py --loop               # 本地常驻，每小时 :10 / :40 运行
输出目录结构:
  <out>/live_data.json   前端读取的全部数据
  <out>/sat_latest.jpg   FY-4B 四川盆地裁剪图
  <out>/cache/           网格缓存、卫星图元数据、历史记录
"""
import json, math, os, re, time, urllib.request, urllib.parse, datetime, statistics, sys

def _arg(name, default):
    if name in sys.argv:
        return os.path.abspath(sys.argv[sys.argv.index(name) + 1])
    return default
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = _arg('--out', os.path.join(ROOT, 'public', 'data'))
CACHE = _arg('--cache', os.path.join(OUT, 'cache'))
os.makedirs(OUT, exist_ok=True); os.makedirs(CACHE, exist_ok=True)
TZ = datetime.timezone(datetime.timedelta(hours=8))
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
LAT0, LON0, NLA, NLO, STEP = 27.0, 101.0, 27, 29, 0.25
STATION_GCJ = (30.488569, 104.033101)
GRID_MAX_AGE_H = 5.5

def log(*a): print(datetime.datetime.now(TZ).strftime('%F %T'), *a, flush=True)
def http(url, headers=None, timeout=60, raw=False):
    h = dict(UA); h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        b = r.read()
    return b if raw else b.decode('utf-8', 'replace')
def get_json(url):
    err = None
    for k in range(6):
        try: return json.loads(http(url))
        except Exception as e:
            err = e; time.sleep(60 if '429' in str(e) else 10)
    raise err

def gcj2wgs(lat, lon):
    a = 6378245.0; ee = 0.00669342162296594323
    x, y = lon - 105.0, lat - 35.0
    dlat = -100.0+2.0*x+3.0*y+0.2*y*y+0.1*x*y+0.2*math.sqrt(abs(x))
    dlat += (20.0*math.sin(6.0*x*math.pi)+20.0*math.sin(2.0*x*math.pi))*2/3
    dlat += (20.0*math.sin(y*math.pi)+40.0*math.sin(y/3.0*math.pi))*2/3
    dlat += (160.0*math.sin(y/12.0*math.pi)+320*math.sin(y*math.pi/30.0))*2/3
    dlon = 300.0+x+2.0*y+0.1*x*x+0.1*x*y+0.1*math.sqrt(abs(x))
    dlon += (20.0*math.sin(6.0*x*math.pi)+20.0*math.sin(2.0*x*math.pi))*2/3
    dlon += (20.0*math.sin(x*math.pi)+40.0*math.sin(x/3.0*math.pi))*2/3
    dlon += (150.0*math.sin(x/12.0*math.pi)+300.0*math.sin(x/30.0*math.pi))*2/3
    rl = lat/180.0*math.pi; m = 1-ee*math.sin(rl)**2; s = math.sqrt(m)
    dlat = dlat*180.0/((a*(1-ee))/(m*s)*math.pi); dlon = dlon*180.0/(a/s*math.cos(rl)*math.pi)
    return lat-dlat, lon-dlon
S = gcj2wgs(*STATION_GCJ)
def hav(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin((p2-p1)/2)**2+math.cos(p1)*math.cos(p2)*math.sin(math.radians(d-b)/2)**2
    return 2*6371.0*math.asin(math.sqrt(h))
def bearing(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c); dl = math.radians(d-b)
    return (math.degrees(math.atan2(math.sin(dl)*math.cos(p2), math.cos(p1)*math.sin(p2)-math.sin(p1)*math.cos(p2)*math.cos(dl)))+360) % 360
def sun_elev(lat, lon, dt):
    u = dt.astimezone(datetime.timezone.utc); n = u.timetuple().tm_yday
    g = 2*math.pi/365*(n-1+(u.hour-12)/24)
    decl = 0.006918-0.399912*math.cos(g)+0.070257*math.sin(g)-0.006758*math.cos(2*g)+0.000907*math.sin(2*g)
    eq = 229.18*(0.000075+0.001868*math.cos(g)-0.032077*math.sin(g)-0.014615*math.cos(2*g)-0.040849*math.sin(2*g))
    tst = u.hour*60+u.minute+eq+4*lon; ha = math.radians(tst/4-180)
    return math.degrees(math.asin(math.sin(math.radians(lat))*math.sin(decl)+math.cos(math.radians(lat))*math.cos(decl)*math.cos(ha)))

# ---------- 1. 网格逐小时预报（Open-Meteo：云量 + CAMS PM2.5/AOD），每 ~6h 重抓 ----------
GRID = os.path.join(CACHE, 'grid_hourly.json')
def fetch_grid():
    pts = [(round(LAT0+STEP*i, 2), round(LON0+STEP*j, 2)) for i in range(NLA) for j in range(NLO)]
    cc, pm, aod, times = [], [], [], None
    for s in range(0, len(pts), 100):
        ch = pts[s:s+100]
        la = ','.join(str(p[0]) for p in ch); lo = ','.join(str(p[1]) for p in ch)
        w = get_json(f'https://api.open-meteo.com/v1/forecast?latitude={la}&longitude={lo}&hourly=cloud_cover&past_days=1&forecast_days=2&timezone=Asia%2FShanghai')
        time.sleep(15)
        q = get_json(f'https://air-quality-api.open-meteo.com/v1/air-quality?latitude={la}&longitude={lo}&hourly=pm2_5,aerosol_optical_depth&past_days=1&forecast_days=2&timezone=Asia%2FShanghai')
        w = w if isinstance(w, list) else [w]; q = q if isinstance(q, list) else [q]
        for a, b in zip(w, q):
            ta, tb = a['hourly']['time'], b['hourly']['time']
            if times is None: times = ta
            ib = {t: i for i, t in enumerate(tb)}
            def col(src, key, idx):
                out, last = [], 0
                for t in times:
                    i = idx.get(t) if idx is not None else times.index(t)
                    v = src['hourly'][key][i] if i is not None else None
                    last = v if v is not None else last; out.append(last)
                return out
            cc.append([int(round(v)) for v in a['hourly']['cloud_cover'][:len(times)]])
            pm.append([round(v, 1) for v in col(b, 'pm2_5', ib)])
            aod.append([round(v, 2) for v in col(b, 'aerosol_optical_depth', ib)])
        log('grid batch', s); time.sleep(15)
    g = {'fetched': datetime.datetime.now(TZ).isoformat(timespec='minutes'), 'times': times, 'cc': cc, 'pm': pm, 'aod': aod}
    json.dump(g, open(GRID+'.tmp', 'w')); os.replace(GRID+'.tmp', GRID)
    return g
def load_grid(now):
    try:
        g = json.load(open(GRID))
        age = (now - datetime.datetime.fromisoformat(g['fetched'])).total_seconds()/3600
        if age < GRID_MAX_AGE_H and now.strftime('%Y-%m-%dT%H:00') in g['times']: return g
    except Exception: pass
    log('refetch grid'); return fetch_grid()

def node(g, key, h):  # -> 2D [i][j]
    arr = g[key]; return [[arr[i*NLO+j][h] for j in range(NLO)] for i in range(NLA)]
def interp(V, lat, lon):
    fi = min(max((lat-LAT0)/STEP, 0), NLA-1-1e-9); fj = min(max((lon-LON0)/STEP, 0), NLO-1-1e-9)
    i, j = int(fi), int(fj); ty, tx = fi-i, fj-j
    return V[i][j]*(1-tx)*(1-ty)+V[i][j+1]*tx*(1-ty)+V[i+1][j]*(1-tx)*ty+V[i+1][j+1]*tx*ty

# ---------- 2. 实测站点（腾讯天气 = 国控站转发；中国天气网；AQICN） ----------
CD = {'锦江区':(30.657,104.083),'青羊区':(30.674,104.062),'金牛区':(30.692,104.052),'武侯区':(30.642,104.043),'成华区':(30.660,104.102),
      '龙泉驿区':(30.557,104.275),'青白江区':(30.879,104.251),'新都区':(30.823,104.158),'温江区':(30.682,103.856),'双流区':(30.574,103.924),
      '郫都区':(30.795,103.888),'新津区':(30.410,103.811),'简阳市':(30.411,104.547),'都江堰市':(30.988,103.647),'彭州市':(30.990,103.958),
      '邛崃市':(30.410,103.464),'崇州市':(30.630,103.673),'金堂县':(30.862,104.412),'大邑县':(30.587,103.521),'蒲江县':(30.197,103.506)}
SC = {'德阳市':(31.127,104.398),'眉山市':(30.075,103.848),'资阳市':(30.129,104.627),'雅安市':(29.980,103.013),'乐山市':(29.552,103.766),
      '绵阳市':(31.468,104.679),'内江市':(29.580,105.058),'遂宁市':(30.533,105.593),'自贡市':(29.339,104.778),'宜宾市':(28.752,104.643),
      '泸州市':(28.872,105.442),'南充市':(30.837,106.110),'阿坝藏族羌族自治州':(31.899,102.221),'甘孜藏族自治州':(30.049,101.963),'凉山彝族自治州':(27.894,102.264)}
def tencent(city, county=None):
    q = {'source':'pc','weather_type':'air','province':'四川省','city':city}
    if county: q['county'] = county
    url = 'https://wis.qq.com/weather/common?'+urllib.parse.urlencode(q)
    try: a = json.loads(http(url, timeout=20))['data']['air']
    except Exception: time.sleep(2); a = json.loads(http(url, timeout=20))['data']['air']
    pm = a.get('pm2.5') or a.get('pm25')
    return {'aqi': a.get('aqi'), 'pm': float(pm) if pm not in (None, '') else None, 't': a.get('update_time')}
def fetch_obs():
    obs = []
    for n, (la, lo) in list(CD.items()):
        try: r = tencent('成都市', n); r.update(name=n, lat=la, lon=lo, kind='cd'); obs.append(r)
        except Exception as e: log('tencent fail', n, e)
        time.sleep(0.3)
    for n, (la, lo) in SC.items():
        try: r = tencent(n); r.update(name=n.replace('藏族羌族自治州','州').replace('藏族自治州','州').replace('彝族自治州','州'), lat=la, lon=lo, kind='sc'); obs.append(r)
        except Exception as e: log('tencent fail', n, e)
        time.sleep(0.3)
    city = None
    try: city = tencent('成都市')
    except Exception as e: log('tencent city fail', e)
    return obs, city
def wcn(code):
    t = http(f'http://d1.weather.com.cn/sk_2d/{code}.html?_={int(time.time()*1000)}', headers={'Referer':'http://www.weather.com.cn/'}, timeout=20)
    j = json.loads(t[t.index('{'):t.rindex('}')+1]); return {'aqi': j.get('aqi'), 't': j.get('date','')+' '+j.get('time','')}
def aqicn():
    t = http('https://aqicn.org/city/chengdu/cn/', timeout=30)
    a = re.search(r'"aqi":(\d+)', t); u = re.search(r'"utc":\{"v":(\d+)', t)
    ts = datetime.datetime.fromtimestamp(int(u.group(1)), TZ).strftime('%m-%d %H:%M') if u else ''
    return {'aqi': int(a.group(1)) if a else None, 't': ts}

def us_aqi_to_pm(a):  # EPA 2024
    bp = [(0,50,0,9.0),(51,100,9.1,35.4),(101,150,35.5,55.4),(151,200,55.5,125.4),(201,300,125.5,225.4),(301,500,225.5,325.4)]
    for il, ih, cl, ch in bp:
        if il <= a <= ih: return round(cl+(a-il)*(ch-cl)/(ih-il))
    return None

# ---------- 3. 卫星云图（中央气象台 FY-4B 真彩色） ----------
def fetch_sat():
    try:
        html = http('http://www.nmc.cn/publish/satellite/fy4b-visible.htm', timeout=30)
        m = re.search(r'https://image\.nmc\.cn/product/[^"\']*?/medium/(SEVP_NSMC_WXBL_FY4B_ETCC_ACHN_LNO_PY_(\d{12})\d*\.JPG)', html)
        if not m: return None
        url = m.group(0).replace('/medium/', '/'); stamp = m.group(2)
        bj = (datetime.datetime.strptime(stamp, '%Y%m%d%H%M').replace(tzinfo=datetime.timezone.utc)).astimezone(TZ)
        meta_f = os.path.join(CACHE, 'sat_meta.json'); img_f = os.path.join(OUT, 'sat_latest.jpg')
        try:
            meta = json.load(open(meta_f))
            if meta.get('stamp') == stamp and os.path.exists(img_f): return meta
        except Exception: pass
        from PIL import Image; import io
        im = Image.open(io.BytesIO(http(url, headers={'Referer':'http://www.nmc.cn/'}, raw=True)))
        if im.size != (1719, 1080): log('sat size changed', im.size)
        im.crop((820, 360, 1220, 660)).resize((800, 600), Image.LANCZOS).convert('RGB').save(img_f, quality=88)
        meta = {'stamp': stamp, 'bjt': bj.strftime('%m-%d %H:%M')}; json.dump(meta, open(meta_f, 'w'))
        return meta
    except Exception as e:
        log('sat fail', e); return None

# ---------- 4. 主流程 ----------
def main():
    now = datetime.datetime.now(TZ)
    g = load_grid(now)
    times = g['times']; hidx = times.index(now.strftime('%Y-%m-%dT%H:00'))
    CC, PM, AOD = node(g, 'cc', hidx), node(g, 'pm', hidx), node(g, 'aod', hidx)
    obs, city = fetch_obs()

    # 每个实测站：obs / CAMS(观测时次) → 比值；对数 IDW 插值成校准场 K(lat,lon)
    ratios = []
    for o in obs:
        if not o['pm'] or not o['t']: continue
        ts = f"{o['t'][0:4]}-{o['t'][4:6]}-{o['t'][6:8]}T{o['t'][8:10]}:00"
        if ts not in times: continue
        cam = interp(node(g, 'pm', times.index(ts)), o['lat'], o['lon'])
        r = min(max(o['pm']/max(cam, 3.0), 0.3), 4.0); o['cams'] = round(cam); o['ratio'] = round(r, 2)
        ratios.append((o['lat'], o['lon'], math.log(r)))
    med = statistics.median([x[2] for x in ratios]) if ratios else 0.0
    def kfield(lat, lon):
        num, den = med/80.0**2, 1/80.0**2
        for la, lo, lr in ratios:
            w = 1.0/(hav(lat, lon, la, lo)**2+15.0**2); num += w*lr; den += w
        return math.exp(num/den)
    Kn = [[kfield(LAT0+STEP*i, LON0+STEP*j) for j in range(NLO)] for i in range(NLA)]
    PMcal = [[PM[i][j]*Kn[i][j] for j in range(NLO)] for i in range(NLA)]

    def nearest(PMV, strict=False):
        def ok(la, lo):
            return interp(CC, la, lo) <= 30 and interp(PMV, la, lo) < 75 and (not strict or interp(AOD, la, lo) < 0.6)
        if ok(*S): return {'km': 0.0, 'lat': S[0], 'lon': S[1], 'bearing': 0}
        best = None
        for step, box in [(0.02, None), (0.004, 0.05)]:
            if box: la_r = (best[1]-box, best[1]+box); lo_r = (best[2]-box, best[2]+box)
            else: la_r = (LAT0, LAT0+STEP*(NLA-1)); lo_r = (LON0, LON0+STEP*(NLO-1))
            la = la_r[0]
            while la <= la_r[1]+1e-9:
                lo = lo_r[0]
                while lo <= lo_r[1]+1e-9:
                    if ok(la, lo):
                        d = hav(S[0], S[1], la, lo)
                        if best is None or d < best[0]: best = (d, la, lo)
                    lo += step
                la += step
            if best is None: return None
        d, la, lo = best
        return {'km': round(d, 1), 'lat': round(la, 4), 'lon': round(lo, 4), 'bearing': round(bearing(S[0], S[1], la, lo)),
                'cc': round(interp(CC, la, lo)), 'pm': round(interp(PMV, la, lo)), 'aod': round(interp(AOD, la, lo), 2)}
    main_r = nearest(PMcal); strict_r = nearest(PMcal, True)

    # 敏感性：不同校准口径
    by = {o['name']: o for o in obs}
    def uni(k): return [[PM[i][j]*k for j in range(NLO)] for i in range(NLA)]
    sens = [{'label': 'CAMS 原始（不校准）', 'k': 1.0, 'r': nearest(PM)}]
    if city and city['pm']:
        ts = f"{city['t'][0:4]}-{city['t'][4:6]}-{city['t'][6:8]}T{city['t'][8:10]}:00"
        camc = statistics.mean(interp(node(g,'pm',times.index(ts)), la, lo) for la, lo in CD.values()) if ts in times else None
        if camc: k = city['pm']/camc; sens.append({'label': '腾讯·成都市均值（统一系数）', 'k': round(k,2), 'r': nearest(uni(k))})
    if '双流区' in by and by['双流区'].get('ratio'):
        k = by['双流区']['ratio']; sens.append({'label': '腾讯·双流区（统一系数）', 'k': k, 'r': nearest(uni(k))})
    sens.append({'label': f'{len(ratios)} 站空间校准场（采用）', 'k': round(interp(Kn, *S), 2), 'r': main_r, 'used': True})
    for s in sens:
        r = s.pop('r') or {}; s.update(km=r.get('km'), bearing=r.get('bearing'))

    # 0.125° 显示格
    cells = []; st = 0.125
    for i in range(int((NLA-1)*STEP/st)):
        for j in range(int((NLO-1)*STEP/st)):
            la, lo = LAT0+i*st, LON0+j*st; c = (la+st/2, lo+st/2)
            cells.append([round(la,3), round(lo,3), round(interp(CC,*c)), round(interp(PMcal,*c)), round(interp(AOD,*c),2)])

    # 多渠道实时对比
    src = []
    def add(name, typ, scope, t, aqi, pm, hl=False): src.append({'src':name,'type':typ,'scope':scope,'t':t,'aqi':aqi,'pm':pm,'hl':hl})
    fmt = lambda t: f'{t[8:10]}:{t[10:12]}' if t else '—'
    if '双流区' in by: o = by['双流区']; add('腾讯天气','f','双流区（站点所在）',fmt(o['t']),o['aqi'],round(o['pm']) if o['pm'] else '—',True)
    if city: add('腾讯天气','f','成都市均值',fmt(city['t']),city['aqi'],round(city['pm']) if city['pm'] else '—')
    for code, nm in [('101270106','双流'),('101270101','成都市')]:
        try: w = wcn(code); add('中国天气网','f',nm,w['t'].split(' ')[-1],w['aqi'],'—')
        except Exception as e: log('wcn fail', e)
    try:
        a = aqicn()
        if a['aqi']: add('AQICN','f','成都（美标）',a['t'].split(' ')[-1],f"US {a['aqi']}",f"≈{us_aqi_to_pm(a['aqi'])}")
    except Exception as e: log('aqicn fail', e)
    add('CAMS 哥白尼','m','站点格点·原始',times[hidx][11:16],'—',round(interp(PM,*S)))
    add('CAMS × 校准场','m','站点格点·校准后',times[hidx][11:16],'—',round(interp(PMcal,*S)))

    elev = sun_elev(S[0], S[1], now)
    out = {'generated': datetime.datetime.now(TZ).isoformat(timespec='minutes'), 'hour': times[hidx], 'grid_fetched': g['fetched'],
           'station_gcj': list(STATION_GCJ), 'station_wgs': [round(S[0],6), round(S[1],6)], 'is_day': elev > 0, 'sun_elev': round(elev,1),
           'here': {'cc': round(interp(CC,*S)), 'pm_raw': round(interp(PM,*S)), 'pm': round(interp(PMcal,*S)), 'aod': round(interp(AOD,*S),2), 'k': round(interp(Kn,*S),2)},
           'main': main_r, 'strict': strict_r, 'sens': sens, 'cells': cells, 'sources': src,
           'obs': [{k: o.get(k) for k in ('name','lat','lon','aqi','pm','t','kind','ratio')} for o in obs],
           'n_ratio': len(ratios), 'k_median': round(math.exp(med),2), 'sat': fetch_sat()}
    p = os.path.join(OUT, 'live_data.json')
    open(p+'.tmp', 'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False, separators=(',',':')))
    os.replace(p+'.tmp', p)
    with open(os.path.join(CACHE, 'history.jsonl'), 'a') as f:
        f.write(json.dumps({'t': out['generated'], 'hour': out['hour'], 'km': (main_r or {}).get('km'), 'pm_here': out['here']['pm'],
                            'shuangliu': by.get('双流区', {}).get('pm'), 'cc_here': out['here']['cc']}, ensure_ascii=False)+'\n')
    log('ok', out['hour'], 'radius', (main_r or {}).get('km'), 'K', out['here']['k'], 'obs', len(obs))

def run_locked():
    import fcntl
    fh = open(os.path.join(CACHE, 'run.lock'), 'w')
    try: fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: log('another run in progress, skip'); return True
    try: main(); return True
    except Exception as e: log('ERR', repr(e)); return False
    finally: fcntl.flock(fh, fcntl.LOCK_UN)

def next_slot(now):  # 每小时 :10 / :40
    for m in (10, 40):
        t = now.replace(minute=m, second=0, microsecond=0)
        if t > now: return t
    return (now + datetime.timedelta(hours=1)).replace(minute=10, second=0, microsecond=0)

if __name__ == '__main__':
    if '--loop' in sys.argv:
        while True:
            run_locked()
            nx = next_slot(datetime.datetime.now(TZ)); log('next run', nx.strftime('%H:%M'))
            time.sleep(max(5, (nx - datetime.datetime.now(TZ)).total_seconds()))
    else:
        sys.exit(0 if run_locked() else 1)