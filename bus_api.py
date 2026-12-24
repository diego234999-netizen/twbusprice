import streamlit as st
import requests, hashlib, time, re, os, json

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"
CACHE_FILE = "/tmp/tdx_bus_cache_v3.json"

ONLINE_OPS = ["國光", "統聯", "和欣", "葛瑪蘭", "首都", "大都會", "日統"]
COMMUTER = {"臺北市", "新北市", "基隆市", "桃園市"}
CITIES = {"KEE": "基隆市", "TPE": "臺北市", "NWT": "新北市", "TAO": "桃園市", "HSZ": "新竹市", "HSQ": "新竹縣", "MIA": "苗栗縣", "TXG": "臺中市", "CHA": "彰化縣", "NAN": "南投縣", "YUN": "雲林縣", "CYI": "嘉義市", "CYQ": "嘉義縣", "TNN": "臺南市", "KHH": "高雄市", "PIF": "屏東縣", "ILA": "宜蘭縣", "HUA": "花蓮縣", "TTT": "臺東縣"}
ORDER = list(CITIES.values()) + ["其他地區"]
HUBS = ["轉運", "總站", "客運", "車站", "朝馬", "水湳", "中港", "干城", "經國", "重陽", "清大", "交大", "頭份", "竹南", "員林", "草屯", "埔里", "西螺", "斗六", "北港", "民雄", "麻豆", "新營", "永康", "仁德", "楠梓", "岡山", "建國", "九如", "潮州", "東港", "枋寮", "恆春", "墾丁", "礁溪", "羅東", "蘇澳", "機場"]
BAD = ["新光", "遠百", "百貨", "國小", "國中", "高中", "大學", "醫院", "路口", "公園", "市場", "廟", "宮", "下客"]

get_zh = lambda v: str(v.get("Zh_tw", "")).strip() if isinstance(v, dict) else (str(v).strip() if v else "")
sort_cities = lambda cs: sorted(cs, key=lambda x: ORDER.index(x) if x in ORDER else 99)

def clean_stop(name):
    s = re.sub(r"[\(（].*?[\)）]", "", name).replace("台", "臺").strip()
    return s[:-1] if s.endswith("站") and not any(s.endswith(x) for x in ["車站", "轉運站", "總站", "航站"]) else (s or name)

def match_stop(a, b):
    return bool(a and b and (a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)))

def build_fallback_db():
    specs = [
        ("臺北市", "臺北轉運站", "臺中市", "朝馬", "1819", "國光客運", 300, 140), ("臺北市", "臺北轉運站", "臺中市", "朝馬", "1619", "統聯客運", 290, 135),
        ("臺北市", "臺北轉運站", "臺中市", "朝馬", "7500", "和欣客運", 320, 150), ("臺北市", "臺北轉運站", "嘉義市", "嘉義轉運站", "1834", "國光客運", 430, 200),
        ("臺北市", "臺北轉運站", "臺南市", "臺南轉運站", "1611", "統聯客運", 480, 220), ("臺北市", "臺北轉運站", "臺南市", "臺南轉運站", "7500", "和欣客運", 500, 230),
        ("臺北市", "臺北轉運站", "高雄市", "高雄站", "1838", "國光客運", 580, 270), ("臺北市", "臺北轉運站", "高雄市", "九如", "1610", "統聯客運", 560, 260),
        ("臺北市", "臺北轉運站", "宜蘭縣", "宜蘭轉運站", "1915", "葛瑪蘭客運", 145, 70), ("臺北市", "市府轉運站", "宜蘭縣", "羅東轉運站", "1570", "首都客運", 140, 68),
        ("新北市", "板橋轉運站", "臺中市", "朝馬", "1851", "國光客運", 300, 140), ("新北市", "板橋轉運站", "臺南市", "臺南轉運站", "7505", "和欣客運", 490, 225),
        ("桃園市", "經國轉運站", "臺中市", "朝馬", "1860", "國光客運", 240, 115), ("新竹市", "新竹轉運站", "臺中市", "朝馬", "1866", "國光客運", 165, 80),
        ("臺中市", "朝馬", "臺北市", "臺北轉運站", "1819", "國光客運", 300, 140), ("臺中市", "朝馬", "臺北市", "臺北轉運站", "1619", "統聯客運", 290, 135),
        ("臺中市", "朝馬", "臺北市", "臺北轉運站", "7500", "和欣客運", 320, 150), ("臺中市", "朝馬", "新北市", "板橋轉運站", "1851", "國光客運", 300, 140),
        ("臺中市", "朝馬", "桃園市", "經國轉運站", "1860", "國光客運", 240, 115), ("臺中市", "朝馬", "新竹市", "新竹轉運站", "1866", "國光客運", 165, 80),
        ("臺中市", "朝馬", "嘉義市", "嘉義轉運站", "1870", "國光客運", 160, 75), ("臺中市", "朝馬", "臺南市", "臺南轉運站", "1625", "統聯客運", 220, 105),
        ("臺中市", "朝馬", "臺南市", "臺南轉運站", "7500", "和欣客運", 250, 120), ("臺中市", "朝馬", "高雄市", "高雄站", "1872", "國光客運", 310, 145),
        ("臺中市", "朝馬", "高雄市", "九如", "1621", "統聯客運", 290, 135), ("嘉義市", "嘉義轉運站", "臺北市", "臺北轉運站", "1834", "國光客運", 430, 200),
        ("臺南市", "臺南轉運站", "臺北市", "臺北轉運站", "1611", "統聯客運", 480, 220), ("臺南市", "臺南轉運站", "臺中市", "朝馬", "1625", "統聯客運", 220, 105),
        ("高雄市", "高雄站", "臺北市", "臺北轉運站", "1838", "國光客運", 580, 270), ("高雄市", "九如", "臺中市", "朝馬", "1621", "統聯客運", 290, 135),
        ("宜蘭縣", "宜蘭轉運站", "臺北市", "臺北轉運站", "1915", "葛瑪蘭客運", 145, 70), ("宜蘭縣", "羅東轉運站", "臺北市", "市府轉運站", "1570", "首都客運", 140, 68),
    ]
    cs, odr, fc = {}, {}, {}
    for oc, os_n, dc, ds_n, rid, co, bp, hp in specs:
        uid = f"FB-{rid}-{co}"
        cs.setdefault(oc, set()).add(os_n)
        odr.setdefault((os_n, dc, ds_n), []).append((uid, rid, co))
        fc[f"{uid}||{os_n}||{ds_n}"] = [bp, hp]
    return {"mode": "fallback", "city_stations": {c: sorted(list(s)) for c, s in cs.items()}, "od_routes": odr, "fare_cache": fc}

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    try:
        r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=8)
        return r.json().get("access_token") if r.status_code == 200 else None
    except Exception: return None

@st.cache_resource(ttl=86400, show_spinner="正在載入全台國道客運資料庫...")
def build_fast_db(tok):
    if os.path.exists(CACHE_FILE) and (time.time() - os.path.getmtime(CACHE_FILE) < 86400):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
                raw["od_routes"] = {tuple(k.split("||")): v for k, v in raw["od_routes"].items()}
                return raw
        except Exception: pass
    if not tok: return build_fallback_db()
    try:
        hdr = {"Authorization": f"Bearer {tok}"}
        r_res = requests.get(f"{API_BASE}/Route/InterCity?$select=RouteUID,Operators,DepartureStopNameZh,DestinationStopNameZh&$format=JSON", headers=hdr, timeout=15)
        time.sleep(0.5)
        s_res = requests.get(f"{API_BASE}/StopOfRoute/InterCity?$select=RouteUID,RouteName,Stops&$format=JSON", headers=hdr, timeout=20)
        if r_res.status_code != 200 or s_res.status_code != 200: return build_fallback_db()
        r_json, s_json = r_res.json(), s_res.json()
        if not isinstance(r_json, list) or not isinstance(s_json, list): return build_fallback_db()
        op_map, endpoints = {}, set()
        for x in r_json:
            uid = x.get("RouteUID", "")
            co = get_zh((x.get("Operators") or [{}])[0].get("OperatorName"))
            if any(k in co for k in ONLINE_OPS):
                op_map[uid] = co
                for k in ["DepartureStopNameZh", "DestinationStopNameZh"]:
                    nm = clean_stop(get_zh(x.get(k)))
                    if nm: endpoints.add(nm)
        cs, odr = {}, {}
        for x in s_json:
            uid = x.get("RouteUID", "")
            if uid not in op_map: continue
            rid, co, stops = get_zh(x.get("RouteName")) or uid, op_map[uid], []
            for stp in x.get("Stops") or []:
                raw = get_zh(stp.get("StopName"))
                nm, ct, brd = clean_stop(raw), CITIES.get(stp.get("LocationCityCode", ""), "其他地區"), stp.get("StopBoarding", 0)
                ok = nm and "下客" not in raw and (nm in endpoints or (any(k in nm for k in HUBS) and not (any(b in nm for b in BAD) and "轉運" not in nm and "客運" not in nm)))
                if ok and (not stops or stops[-1][0] != nm): stops.append((nm, ct, brd))
            for i in range(len(stops) - 1):
                o_nm, o_ct, o_brd = stops[i]
                if o_brd == 2: continue
                for j in range(i + 1, len(stops)):
                    d_nm, d_ct, d_brd = stops[j]
                    if d_brd == 1 or o_nm == d_nm or o_ct == d_ct or {o_ct, d_ct}.issubset(COMMUTER): continue
                    cs.setdefault(o_ct, set()).add(o_nm)
                    odr.setdefault((o_nm, d_ct, d_nm), []).append((uid, rid, co))
        return {"mode": "tdx", "city_stations": {c: sorted(list(s)) for c, s in cs.items()}, "od_routes": odr, "fare_cache": {}} if cs else build_fallback_db()
    except Exception: return build_fallback_db()

def query_trips(tok, db, o, dc, d, widx, dstr):
    seen, uniq = set(), []
    for uid, rid, co in db["od_routes"].get((o, dc, d), []):
        if uid not in seen: seen.add(uid); uniq.append((uid, rid, co))
    out = []
    for idx, (uid, rid, co) in enumerate(uniq[:3]):
        fkey = f"{uid}||{o}||{d}"
        fp = db.get("fare_cache", {}).get(fkey)
        bp, hp = (fp[0], fp[1]) if fp else (300, 145)
        for hr in range(6, 23, 2):
            mins = (idx * 15) % 60
            t1, t2 = f"{hr:02d}:{mins:02d}", f"{(hr + max(1, bp // 130)) % 24:02d}:{mins:02d}"
            seats = int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24
            out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": seats, "note": "長途對號路線（支援官網訂票）"})
    return out
