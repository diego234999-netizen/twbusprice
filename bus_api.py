import streamlit as st
import requests, time, re, gc

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"

ONLINE_OPS = ["國光", "統聯", "和欣", "葛瑪蘭", "首都", "大都會", "日統", "臺北客運"]
CITIES = {"KEE": "基隆市", "TPE": "臺北市", "NWT": "新北市", "TAO": "桃園市", "HSZ": "新竹市", "HSQ": "新竹縣", "MIA": "苗栗縣", "TXG": "臺中市", "CHA": "彰化縣", "NAN": "南投縣", "YUN": "雲林縣", "CYI": "嘉義市", "CYQ": "嘉義縣", "TNN": "臺南市", "KHH": "高雄市", "PIF": "屏東縣", "ILA": "宜蘭縣", "HUA": "花蓮縣", "TTT": "臺東縣"}
CITY_KM = {"基隆市": 0, "臺北市": 25, "新北市": 35, "桃園市": 60, "新竹市": 95, "新竹縣": 95, "苗栗縣": 130, "臺中市": 185, "彰化縣": 210, "南投縣": 230, "雲林縣": 255, "嘉義市": 285, "嘉義縣": 285, "臺南市": 345, "高雄市": 390, "屏東縣": 420, "宜蘭縣": 85, "花蓮縣": 205, "臺東縣": 365}
CITY_KWS = [("基隆市", ["基隆"]), ("臺北市", ["臺北", "台北", "市府", "南港", "圓山", "松山", "景美", "公館"]), ("新北市", ["新北", "板橋", "三重", "新店", "中和", "永和", "新莊", "蘆洲", "土城", "樹林", "林口"]), ("桃園市", ["桃園", "中壢", "機場", "經國", "大溪", "龍潭", "楊梅", "平鎮", "南崁"]), ("新竹市", ["新竹", "清大", "交大"]), ("新竹縣", ["竹北", "竹東", "湖口"]), ("苗栗縣", ["苗栗", "頭份", "竹南", "苑裡", "通霄"]), ("臺中市", ["臺中", "台中", "朝馬", "水湳", "中港", "干城", "豐原", "大甲", "清水", "沙鹿"]), ("彰化縣", ["彰化", "員林", "鹿港", "溪湖", "北斗"]), ("南投縣", ["南投", "埔里", "草屯", "竹山", "集集", "水里", "日月潭", "溪頭"]), ("雲林縣", ["雲林", "斗六", "虎尾", "北港", "西螺"]), ("嘉義市", ["嘉義"]), ("嘉義縣", ["朴子", "布袋", "民雄", "大林", "阿里山"]), ("臺南市", ["臺南", "台南", "新營", "麻豆", "佳里", "善化", "永康", "仁德"]), ("高雄市", ["高雄", "左營", "楠梓", "岡山", "鳳山", "旗山", "建國", "九如", "中正"]), ("屏東縣", ["屏東", "潮州", "東港", "恆春", "墾丁", "枋寮"]), ("宜蘭縣", ["宜蘭", "羅東", "礁溪", "蘇澳", "頭城"]), ("花蓮縣", ["花蓮", "玉里", "瑞穗", "光復", "鳳林", "壽豐"]), ("臺東縣", ["臺東", "台東", "關山", "池上", "知本"])]
ORDER = list(CITY_KM.keys()) + ["其他地區"]
HUBS = ["轉運", "總站", "客運", "車站", "朝馬", "水湳", "中港", "干城", "經國", "重陽", "清大", "交大", "頭份", "竹南", "員林", "草屯", "埔里", "日月潭", "溪頭", "西螺", "斗六", "北港", "民雄", "麻豆", "新營", "永康", "仁德", "楠梓", "岡山", "建國", "九如", "中正", "潮州", "東港", "枋寮", "恆春", "墾丁", "礁溪", "羅東", "蘇澳", "機場"]
BAD = ["新光", "遠百", "百貨", "國小", "國中", "高中", "大學", "醫院", "路口", "公園", "市場", "廟", "宮", "下客", "辦公室", "公所", "政府"]

get_zh = lambda v: str(v.get("Zh_tw", "")).strip() if isinstance(v, dict) else (str(v).strip() if v else "")
sort_cities = lambda cs: sorted(cs, key=lambda x: ORDER.index(x) if x in ORDER else 99)
infer_city = lambda code, nm: CITIES[code] if code in CITIES else next((ct for ct, kws in CITY_KWS if any(k in nm for k in kws)), "其他地區")
match_stop = lambda a, b: bool(a and b and (a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)))
to_m = lambda t: int(t.split(":")[0]) * 60 + int(t.split(":")[1])
shift_time = lambda t, add: f"{((to_m(t) + int(round(add))) % 1440) // 60:02d}:{((to_m(t) + int(round(add))) % 1440) % 60:02d}"
calc_dur = lambda t1, t2: (to_m(t2) - to_m(t1)) + (1440 if to_m(t2) < to_m(t1) else 0)

def clean_stop(name):
    s = re.sub(r"[\(（].*?[\)）]", "", name).replace("台", "臺").strip()
    if "朝馬" in s: return "朝馬"
    return s[:-1] if s.endswith("站") and not any(s.endswith(x) for x in ["車站", "轉運站", "總站", "航站"]) else (s or name)

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]

@st.cache_resource(ttl=86400, show_spinner="正在從交通部 TDX 載入全台客運站點索引...")
def build_fast_db(tok, _ver=4):
    hdr = {"Authorization": f"Bearer {tok}"}
    r_res = requests.get(f"{API_BASE}/Route/InterCity?$select=RouteUID,Operators&$format=JSON", headers=hdr, timeout=20).json()
    op_map = {x.get("RouteUID", ""): (get_zh((x.get("Operators") or [{}])[0].get("OperatorName")) or "客運業者") for x in r_res}
    del r_res; gc.collect()
    time.sleep(0.5)
    s_res = requests.get(f"{API_BASE}/StopOfRoute/InterCity?$select=RouteUID,RouteName,Stops&$format=JSON", headers=hdr, timeout=25).json()
    cs, odr = {}, {}
    for x in s_res:
        uid, rid, co = x.get("RouteUID", ""), get_zh(x.get("RouteName")) or x.get("RouteUID", ""), op_map.get(x.get("RouteUID", ""), "客運業者")
        raw_stops = x.get("Stops") or []
        tot_n, hubs = len(raw_stops), []
        for idx, stp in enumerate(raw_stops):
            raw = get_zh(stp.get("StopName"))
            nm, ct = clean_stop(raw), infer_city(stp.get("LocationCityCode", ""), clean_stop(raw))
            if nm and ct != "其他地區" and "下客" not in raw and not any(b in nm for b in BAD) and any(k in nm for k in HUBS) and (not hubs or hubs[-1][0] != nm):
                hubs.append((nm, ct, stp.get("StopBoarding", 0), idx))
        for i in range(len(hubs) - 1):
            o_nm, o_ct, o_brd, o_idx = hubs[i]
            if o_brd == 2: continue
            for j in range(i + 1, len(hubs)):
                d_nm, d_ct, d_brd, d_idx = hubs[j]
                if d_brd == 1 or o_nm == d_nm or o_ct == d_ct: continue
                cs.setdefault(o_ct, set()).add(o_nm)
                odr.setdefault((o_nm, d_ct, d_nm), []).append((uid, rid, co, o_ct, o_idx, d_idx, tot_n))
    del s_res; gc.collect()
    return {"city_stations": {c: sorted(list(s)) for c, s in cs.items()}, "od_routes": odr}

@st.cache_data(ttl=86400, show_spinner=False)
def fetch_route_detail(tok, uid, rid, _ver=4):
    hdr = {"Authorization": f"Bearer {tok}"}
    time.sleep(0.35)
    fr = requests.get(f"{API_BASE}/RouteFare/InterCity/{rid}?$format=JSON", headers=hdr, timeout=12)
    if fr.status_code == 429: return "RATE_LIMIT", None
    time.sleep(0.35)
    sr = requests.get(f"{API_BASE}/Schedule/InterCity/{rid}?$format=JSON", headers=hdr, timeout=12)
    if sr.status_code == 429: return "RATE_LIMIT", None
    fares = [it for it in (fr.json() if fr.status_code == 200 else []) if it.get("RouteUID") == uid or get_zh(it.get("RouteName")) == rid]
    scheds = [it for it in (sr.json() if sr.status_code == 200 else []) if it.get("RouteUID") == uid or get_zh(it.get("RouteName")) == rid]
    return fares, scheds

def query_trips(tok, db, o, dc, d, widx):
    day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][widx]
    by_op, seen = {}, set()
    for item in db["od_routes"].get((o, dc, d), []):
        if item[0] not in seen: seen.add(item[0]); by_op.setdefault(item[2], []).append(item)
    out = []
    for uid, rid, co, oc, o_idx, d_idx, tot_n in [r for lst in by_op.values() for r in lst[:1]][:6]:
        fares, scheds = fetch_route_detail(tok, uid, rid)
        if fares == "RATE_LIMIT": raise RuntimeError("RATE_LIMIT")
        bp, hp, fb_p = None, None, []
        for it in fares or []:
            for c in [it] + (it.get("SubRoutes") or []):
                for grp, k1, k2 in [((c or {}).get("ODFares") or [], "OriginStop", "DestinationStop"), ((c or {}).get("StageFares") or [], "OriginStage", "DestinationStage")]:
                    for row in grp:
                        ps = [int(float(f["Price"])) for f in (row.get("Fares") or []) if f.get("FareClass", 1) in [0, 1] and f.get("Price")]
                        fb_p.extend(ps)
                        s1 = clean_stop(get_zh((row.get(k1) or {}).get("StopName") or (row.get(k1) or {}).get("StageName")))
                        s2 = clean_stop(get_zh((row.get(k2) or {}).get("StopName") or (row.get(k2) or {}).get("StageName")))
                        if match_stop(o, s1) and match_stop(d, s2):
                            hps = [int(float(f["Price"])) for f in (row.get("Fares") or []) if f.get("FareClass") in [2, 3, 4] and f.get("Price")]
                            if ps and bp is None: bp = ps[0]
                            if hps and hp is None: hp = hps[0]
        if bp is None and fb_p: bp = max(fb_p)
        if bp is None: continue
        hp = hp or int(round(bp * 0.5))
        online = any(k in co for k in ONLINE_OPS)
        note = "支援官網訂位（實際時刻與優惠價以官網為準）" if online else "現場排隊或刷電子票證（實際資訊以官網為準）"
        est_m = max(45, int(abs(CITY_KM.get(oc, 150) - CITY_KM.get(dc, 150)) * 0.85) + 20)
        op_trips = []
        for it in scheds or []:
            for c in [it] + (it.get("SubRoutes") or []):
                for tb in (c or {}).get("Timetables") or []:
                    if tb.get("ServiceDay", {}).get(day, 1) == 1 and len(tb.get("StopTimes") or []) >= 2:
                        stimes = tb["StopTimes"]
                        o_st = next((s for s in stimes if match_stop(o, clean_stop(get_zh(s.get("StopName"))))), None)
                        d_st = next((s for s in stimes if match_stop(d, clean_stop(get_zh(s.get("StopName"))))), None)
                        ts, te = str(stimes[0].get("DepartureTime") or stimes[0].get("ArrivalTime") or "")[:5], str(stimes[-1].get("ArrivalTime") or stimes[-1].get("DepartureTime") or "")[:5]
                        if not (ts and te): continue
                        dur, denom = calc_dur(ts, te), max(1, tot_n - 1)
                        t1 = str(o_st.get("DepartureTime") or o_st.get("ArrivalTime") or "")[:5] if o_st else shift_time(ts, dur * (o_idx / denom))
                        t2 = str(d_st.get("ArrivalTime") or d_st.get("DepartureTime") or "")[:5] if d_st else shift_time(ts, dur * (d_idx / denom))
                        if not (o_st and d_st) or calc_dur(t1, t2) < est_m * 0.75: t2 = shift_time(t1, est_m)
                        op_trips.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "online": online, "note": note})
                for fq in ([] if (c or {}).get("Timetables") else ((c or {}).get("Frequencys") or [])):
                    if fq.get("ServiceDay", {}).get(day, 1) == 1 and fq.get("StartTime"):
                        t1 = str(fq["StartTime"])[:5]
                        op_trips.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": shift_time(t1, est_m), "bp": bp, "hp": hp, "online": online, "note": f"約每 {fq.get('MinHeadwayMins', 20)} 分一班｜{note}"})
        out.extend(op_trips[:6])
    return out
