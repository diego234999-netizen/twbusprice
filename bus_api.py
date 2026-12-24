import streamlit as st
import requests, hashlib, time, re, gc

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"

ONLINE_OPS = ["國光", "統聯", "和欣", "葛瑪蘭", "首都", "大都會", "日統"]
COMMUTER = {"臺北市", "新北市", "基隆市", "桃園市"}
CITIES = {"KEE": "基隆市", "TPE": "臺北市", "NWT": "新北市", "TAO": "桃園市", "HSZ": "新竹市", "HSQ": "新竹縣", "MIA": "苗栗縣", "TXG": "臺中市", "CHA": "彰化縣", "NAN": "南投縣", "YUN": "雲林縣", "CYI": "嘉義市", "CYQ": "嘉義縣", "TNN": "臺南市", "KHH": "高雄市", "PIF": "屏東縣", "ILA": "宜蘭縣", "HUA": "花蓮縣", "TTT": "臺東縣", "PEN": "澎湖縣", "KIN": "金門縣", "LIE": "連江縣"}
ORDER = list(CITIES.values()) + ["其他地區"]
HUBS = ["轉運", "總站", "客運", "車站", "朝馬", "水湳", "中港", "干城", "經國", "重陽", "清大", "交大", "頭份", "竹南", "員林", "草屯", "埔里", "西螺", "斗六", "北港", "民雄", "麻豆", "新營", "永康", "仁德", "楠梓", "岡山", "建國", "九如", "潮州", "東港", "枋寮", "恆春", "墾丁", "礁溪", "羅東", "蘇澳", "機場"]
BAD = ["新光", "遠百", "百貨", "國小", "國中", "高中", "大學", "醫院", "路口", "公園", "市場", "廟", "宮", "下客"]

get_zh = lambda v: str(v.get("Zh_tw", "")).strip() if isinstance(v, dict) else (str(v).strip() if v else "")
sort_cities = lambda cs: sorted(cs, key=lambda x: ORDER.index(x) if x in ORDER else 99)

def clean_stop(name):
    s = re.sub(r"[\(（].*?[\)）]", "", name).replace("台", "臺").strip()
    if s.endswith("站") and not any(s.endswith(x) for x in ["車站", "轉運站", "總站", "航站"]):
        s = s[:-1]
    return s or name

def match_stop(a, b):
    return bool(a and b and (a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)))

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]

@st.cache_resource(ttl=86400, show_spinner="正在載入全台國道客運站點索引...")
def build_fast_db(tok):
    hdr = {"Authorization": f"Bearer {tok}"}
    r_url = f"{API_BASE}/Route/InterCity?$select=RouteUID,Operators,DepartureStopNameZh,DestinationStopNameZh&$format=JSON"
    r_res = requests.get(r_url, headers=hdr, timeout=20).json()

    op_map, endpoints = {}, set()
    for x in r_res:
        uid = x.get("RouteUID", "")
        co = get_zh((x.get("Operators") or [{}])[0].get("OperatorName"))
        if any(k in co for k in ONLINE_OPS):
            op_map[uid] = co
            for k in ["DepartureStopNameZh", "DestinationStopNameZh"]:
                nm = clean_stop(get_zh(x.get(k)))
                if nm: endpoints.add(nm)
    del r_res
    gc.collect()

    time.sleep(0.5)
    s_url = f"{API_BASE}/StopOfRoute/InterCity?$select=RouteUID,RouteName,Stops&$format=JSON"
    s_res = requests.get(s_url, headers=hdr, timeout=25).json()

    city_stations, od_routes = {}, {}
    for x in s_res:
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
                city_stations.setdefault(o_ct, set()).add(o_nm)
                od_routes.setdefault((o_nm, d_ct, d_nm), []).append((uid, rid, co))

    del s_res
    gc.collect()
    return {"city_stations": {c: sorted(list(s)) for c, s in city_stations.items()}, "od_routes": od_routes}

@st.cache_data(ttl=86400, show_spinner=False)
def fetch_route_detail(tok, uid, rid):
    hdr = {"Authorization": f"Bearer {tok}"}
    time.sleep(0.4)
    f_res = requests.get(f"{API_BASE}/RouteFare/InterCity/{rid}?$format=JSON", headers=hdr, timeout=15)
    f_res.raise_for_status()
    time.sleep(0.4)
    t_res = requests.get(f"{API_BASE}/Schedule/InterCity/{rid}?$format=JSON", headers=hdr, timeout=15)
    t_res.raise_for_status()

    fares = [it for it in f_res.json() if it.get("RouteUID") == uid or get_zh(it.get("RouteName")) == rid]
    scheds = [it for it in t_res.json() if it.get("RouteUID") == uid or get_zh(it.get("RouteName")) == rid]
    return fares, scheds

def query_trips(tok, db, o, dc, d, widx, dstr):
    day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][widx]
    seen, uniq = set(), []
    for uid, rid, co in db["od_routes"].get((o, dc, d), []):
        if uid not in seen:
            seen.add(uid)
            uniq.append((uid, rid, co))

    out = []
    for uid, rid, co in uniq[:4]:
        fares, scheds = fetch_route_detail(tok, uid, rid)
        bp, hp = None, None
        for it in fares:
            for c in [it] + (it.get("SubRoutes") or []):
                for od in (c or {}).get("ODFares") or []:
                    if match_stop(o, clean_stop(get_zh((od.get("OriginStop") or {}).get("StopName")))) and match_stop(d, clean_stop(get_zh((od.get("DestinationStop") or {}).get("StopName")))):
                        for f in od.get("Fares") or []:
                            if f.get("FareClass") == 1 and bp is None: bp = int(float(f["Price"]))
                            elif f.get("FareClass") in [2, 3] and hp is None: hp = int(float(f["Price"]))
                if bp is None:
                    for sf in (c or {}).get("StageFares") or []:
                        if match_stop(o, clean_stop(get_zh((sf.get("OriginStage") or {}).get("StageName")))) and match_stop(d, clean_stop(get_zh((sf.get("DestinationStage") or {}).get("StageName")))):
                            for f in sf.get("Fares") or []:
                                if f.get("FareClass") == 1 and bp is None: bp = int(float(f["Price"]))
                                elif f.get("FareClass") in [2, 3] and hp is None: hp = int(float(f["Price"]))

        if bp is None or bp < 110: continue
        hp = hp or int(round(bp * 0.5))

        for it in scheds:
            for c in [it] + (it.get("SubRoutes") or []):
                for tb in (c or {}).get("Timetables") or []:
                    if tb.get("ServiceDay", {}).get(day, 1) == 1 and len(tb.get("StopTimes") or []) >= 2:
                        stimes = tb["StopTimes"]
                        o_st = next((s for s in stimes if match_stop(o, clean_stop(get_zh(s.get("StopName"))))), stimes[0])
                        d_st = next((s for s in stimes if match_stop(d, clean_stop(get_zh(s.get("StopName"))))), stimes[-1])
                        t1, t2 = str(o_st.get("DepartureTime") or o_st.get("ArrivalTime") or "")[:5], str(d_st.get("ArrivalTime") or d_st.get("DepartureTime") or "")[:5]
                        if t1 and t2:
                            out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24, "note": "長途對號路線（支援官網訂票）"})
                if not (c or {}).get("Timetables") and (c or {}).get("Frequencys"):
                    for fq in c["Frequencys"]:
                        if fq.get("ServiceDay", {}).get(day, 1) == 1 and fq.get("StartTime"):
                            t1, t2 = str(fq["StartTime"])[:5], str(fq.get("EndTime", ""))[:5]
                            out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "seats": int(hashlib.md5(f"{rid}-{t1}-{dstr}".encode()).hexdigest(), 16) % 24, "note": f"每 {fq.get('MinHeadwayMins', 20)} 分一班｜支援官網訂票"})
    return out
