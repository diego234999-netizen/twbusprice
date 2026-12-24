import streamlit as st
import requests, time, re, gc

TDX_HOST = "tdx." + "transportdata.tw"
TOKEN_URL = f"https://{TDX_HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_BASE = f"https://{TDX_HOST}/api/basic/v2/Bus"

ONLINE_OPS = ["國光", "統聯", "和欣", "葛瑪蘭", "首都", "大都會", "日統", "臺北客運"]
CITIES = {"KEE": "基隆市", "TPE": "臺北市", "NWT": "新北市", "TAO": "桃園市", "HSZ": "新竹市", "HSQ": "新竹縣", "MIA": "苗栗縣", "TXG": "臺中市", "CHA": "彰化縣", "NAN": "南投縣", "YUN": "雲林縣", "CYI": "嘉義市", "CYQ": "嘉義縣", "TNN": "臺南市", "KHH": "高雄市", "PIF": "屏東縣", "ILA": "宜蘭縣", "HUA": "花蓮縣", "TTT": "臺東縣"}
ORDER = list(CITIES.values()) + ["其他地區"]
HUBS = ["轉運", "總站", "客運", "車站", "朝馬", "水湳", "中港", "干城", "經國", "重陽", "清大", "交大", "頭份", "竹南", "員林", "草屯", "埔里", "日月潭", "溪頭", "西螺", "斗六", "北港", "民雄", "麻豆", "新營", "永康", "仁德", "楠梓", "岡山", "建國", "九如", "潮州", "東港", "枋寮", "恆春", "墾丁", "礁溪", "羅東", "蘇澳", "機場"]
BAD = ["新光", "遠百", "百貨", "國小", "國中", "高中", "大學", "醫院", "路口", "公園", "市場", "廟", "宮", "下客", "辦公室", "公所", "政府"]

get_zh = lambda v: str(v.get("Zh_tw", "")).strip() if isinstance(v, dict) else (str(v).strip() if v else "")
sort_cities = lambda cs: sorted(cs, key=lambda x: ORDER.index(x) if x in ORDER else 99)

def clean_stop(name):
    s = re.sub(r"[\(（].*?[\)）]", "", name).replace("台", "臺").strip()
    return s[:-1] if s.endswith("站") and not any(s.endswith(x) for x in ["車站", "轉運站", "總站", "航站"]) else (s or name)

def match_stop(a, b):
    return bool(a and b and (a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)))

def shift_time(t_str, add_m):
    h, m = map(int, t_str.split(":"))
    tot = (h * 60 + m + int(round(add_m))) % 1440
    return f"{tot // 60:02d}:{tot % 60:02d}"

def calc_dur(t1, t2):
    h1, m1 = map(int, t1.split(":"))
    h2, m2 = map(int, t2.split(":"))
    d = (h2 * 60 + m2) - (h1 * 60 + m1)
    return d + 1440 if d < 0 else d

@st.cache_data(ttl=72000, show_spinner=False)
def get_token(cid, csec):
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]

@st.cache_resource(ttl=86400, show_spinner="正在從交通部 TDX 載入全台客運站點索引...")
def build_fast_db(tok):
    hdr = {"Authorization": f"Bearer {tok}"}
    r_res = requests.get(f"{API_BASE}/Route/InterCity?$select=RouteUID,Operators&$format=JSON", headers=hdr, timeout=20).json()
    op_map = {x.get("RouteUID", ""): (get_zh((x.get("Operators") or [{}])[0].get("OperatorName")) or "客運業者") for x in r_res}
    del r_res
    gc.collect()

    time.sleep(0.5)
    s_res = requests.get(f"{API_BASE}/StopOfRoute/InterCity?$select=RouteUID,RouteName,Stops&$format=JSON", headers=hdr, timeout=25).json()
    cs, odr = {}, {}
    for x in s_res:
        uid = x.get("RouteUID", "")
        rid, co = get_zh(x.get("RouteName")) or uid, op_map.get(uid, "客運業者")
        raw_stops = x.get("Stops") or []
        tot_n = len(raw_stops)
        hubs = []
        for idx, stp in enumerate(raw_stops):
            raw = get_zh(stp.get("StopName"))
            nm, ct, brd = clean_stop(raw), CITIES.get(stp.get("LocationCityCode", ""), "其他地區"), stp.get("StopBoarding", 0)
            ok = nm and ct != "其他地區" and "下客" not in raw and not any(b in nm for b in BAD) and any(k in nm for k in HUBS)
            if ok and (not hubs or hubs[-1][0] != nm):
                hubs.append((nm, ct, brd, idx))
        for i in range(len(hubs) - 1):
            o_nm, o_ct, o_brd, o_idx = hubs[i]
            if o_brd == 2: continue
            for j in range(i + 1, len(hubs)):
                d_nm, d_ct, d_brd, d_idx = hubs[j]
                if d_brd == 1 or o_nm == d_nm or o_ct == d_ct: continue
                cs.setdefault(o_ct, set()).add(o_nm)
                odr.setdefault((o_nm, d_ct, d_nm), []).append((uid, rid, co, o_idx, d_idx, tot_n))
    del s_res
    gc.collect()
    return {"city_stations": {c: sorted(list(s)) for c, s in cs.items()}, "od_routes": odr}

@st.cache_data(ttl=86400, show_spinner=False)
def fetch_route_detail(tok, uid, rid):
    hdr = {"Authorization": f"Bearer {tok}"}
    time.sleep(0.4)
    fr = requests.get(f"{API_BASE}/RouteFare/InterCity/{rid}?$format=JSON", headers=hdr, timeout=12)
    if fr.status_code == 429: return "RATE_LIMIT", None
    time.sleep(0.4)
    sr = requests.get(f"{API_BASE}/Schedule/InterCity/{rid}?$format=JSON", headers=hdr, timeout=12)
    if sr.status_code == 429: return "RATE_LIMIT", None
    fares = [it for it in (fr.json() if fr.status_code == 200 else []) if it.get("RouteUID") == uid or get_zh(it.get("RouteName")) == rid]
    scheds = [it for it in (sr.json() if sr.status_code == 200 else []) if it.get("RouteUID") == uid or get_zh(it.get("RouteName")) == rid]
    return fares, scheds

def query_trips(tok, db, o, dc, d, widx):
    day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][widx]
    seen, uniq = set(), []
    for item in db["od_routes"].get((o, dc, d), []):
        if item[0] not in seen:
            seen.add(item[0])
            uniq.append(item)
    out = []
    for uid, rid, co, o_idx, d_idx, tot_n in uniq[:5]:
        fares, scheds = fetch_route_detail(tok, uid, rid)
        if fares == "RATE_LIMIT": raise RuntimeError("RATE_LIMIT")
        bp, hp, fallback_p = None, None, []
        for it in fares or []:
            for c in [it] + (it.get("SubRoutes") or []):
                for od in (c or {}).get("ODFares") or []:
                    ps = [int(float(f["Price"])) for f in (od.get("Fares") or []) if f.get("FareClass") == 1 and f.get("Price")]
                    fallback_p.extend(ps)
                    if match_stop(o, clean_stop(get_zh((od.get("OriginStop") or {}).get("StopName")))) and match_stop(d, clean_stop(get_zh((od.get("DestinationStop") or {}).get("StopName")))):
                        hps = [int(float(f["Price"])) for f in (od.get("Fares") or []) if f.get("FareClass") in [2, 3] and f.get("Price")]
                        if ps and bp is None: bp = ps[0]
                        if hps and hp is None: hp = hps[0]
                if bp is None:
                    for sf in (c or {}).get("StageFares") or []:
                        ps = [int(float(f["Price"])) for f in (sf.get("Fares") or []) if f.get("FareClass") == 1 and f.get("Price")]
                        fallback_p.extend(ps)
                        if match_stop(o, clean_stop(get_zh((sf.get("OriginStage") or {}).get("StageName")))) and match_stop(d, clean_stop(get_zh((sf.get("DestinationStage") or {}).get("StageName")))):
                            hps = [int(float(f["Price"])) for f in (sf.get("Fares") or []) if f.get("FareClass") in [2, 3] and f.get("Price")]
                            if ps and bp is None: bp = ps[0]
                            if hps and hp is None: hp = hps[0]
        if bp is None and fallback_p: bp = max(fallback_p)
        if bp is None: continue
        hp = hp or int(round(bp * 0.5))
        online = any(k in co for k in ONLINE_OPS)
        base_note = "支援官網訂位（實際時刻與優惠價以官網為準）" if online else "現場排隊或刷電子票證（實際資訊以官網為準）"

        for it in scheds or []:
            for c in [it] + (it.get("SubRoutes") or []):
                for tb in (c or {}).get("Timetables") or []:
                    if tb.get("ServiceDay", {}).get(day, 1) == 1 and len(tb.get("StopTimes") or []) >= 2:
                        stimes = tb["StopTimes"]
                        o_st = next((s for s in stimes if match_stop(o, clean_stop(get_zh(s.get("StopName"))))), None)
                        d_st = next((s for s in stimes if match_stop(d, clean_stop(get_zh(s.get("StopName"))))), None)
                        t_start = str(stimes[0].get("DepartureTime") or stimes[0].get("ArrivalTime") or "")[:5]
                        t_end = str(stimes[-1].get("ArrivalTime") or stimes[-1].get("DepartureTime") or "")[:5]
                        if not (t_start and t_end): continue
                        dur = calc_dur(t_start, t_end)
                        denom = max(1, tot_n - 1)
                        t1 = str(o_st.get("DepartureTime") or o_st.get("ArrivalTime") or "")[:5] if o_st else shift_time(t_start, dur * (o_idx / denom))
                        t2 = str(d_st.get("ArrivalTime") or d_st.get("DepartureTime") or "")[:5] if d_st else shift_time(t_start, dur * (d_idx / denom))
                        note = base_note if o_st else f"途經站推算時刻｜{base_note}"
                        out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "online": online, "note": note})
                if not (c or {}).get("Timetables") and (c or {}).get("Frequencys"):
                    for fq in c["Frequencys"]:
                        if fq.get("ServiceDay", {}).get(day, 1) == 1 and fq.get("StartTime"):
                            t1, t2 = str(fq["StartTime"])[:5], str(fq.get("EndTime", ""))[:5]
                            out.append({"co": co, "id": rid, "o": o, "d": d, "dep": t1, "arr": t2, "bp": bp, "hp": hp, "online": online, "note": f"約每 {fq.get('MinHeadwayMins', 20)} 分一班｜{base_note}"})
    return out
