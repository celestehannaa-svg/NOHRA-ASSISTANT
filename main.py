import os, json, re, traceback, tempfile, base64
from datetime import datetime, timedelta
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, HTMLResponse
from dotenv import load_dotenv
import httpx
load_dotenv()

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "nohra_verify_2024")
FISH_SHEET_ID = "1_U7Mz0eKj8x3nWDvCSkRXkDgyYIEhYupJNJ0-DSskss"
PENDING = {}

def get_env():
    load_dotenv(override=True)
    gc = os.getenv("GOOGLE_CREDENTIALS_JSON","")
    if gc.startswith("'") and gc.endswith("'"): gc=gc[1:-1]
    return {"WHATSAPP_TOKEN":os.getenv("WHATSAPP_TOKEN",""),"PHONE_ID":os.getenv("WHATSAPP_PHONE_NUMBER_ID","1349671541570540"),"OPENAI_KEY":os.getenv("OPENAI_API_KEY",""),"GOOGLE_CREDS":gc}

FISH_MAP={"عزتلي":"Azatli","غساني":"Ghassani","غزال":"Ghazal","فيران":"Firan","بزري":"Bezri","فيلي":"Filet","فيله":"Filet","فيليه":"Filet","أصفر":"Asfar","اصفر":"Asfar","مليفة":"Malifa","جربيدي":"Jarbide","برا":"Bra2","براق":"Bra2","برا بلادي":"Bra2 Balade","قريدس":"Jrawe","جراوي":"Jrawe","سلطان":"Sultan","غبوس":"Ghobbos","سارغوس":"Sarghous","ابيض":"Abyad","ابيضا":"Abyda","ابيدا":"Abyda","ارموط":"Aarmout","لوء صخري":"Loq Sakhri","لو صخري":"Loq Sakhri","عجيج":"Ajej","عجاج":"Ajej","اجيج":"Ajej","اجاج":"Ajej","جدلا":"Jadla","جادلا":"Jadla","غزال بلدي":"Ghazil Baladi","مسقار":"Mes2ar","مسار":"Mes2ar","مسكار":"Mes2ar","فريدة":"Faride"}
ARABIC_NUMS={"٠":"0","١":"1","٢":"2","٣":"3","٤":"4","٥":"5","٦":"6","٧":"7","٨":"8","٩":"9","۰":"0","۱":"1","۲":"2","۳":"3","۴":"4","۵":"5","۶":"6","۷":"7","۸":"8","۹":"9"}
ARABIC_MONTHS={"اكتوبر":"Oct","أكتوبر":"Oct","تشرين":"Oct","نوفمبر":"Nov","تشرين الثاني":"Nov","ديسمبر":"Dec","كانون الاول":"Dec","يناير":"Jan","كانون الثاني":"Jan","سبتمبر":"Sep","ايلول":"Sep","اغسطس":"Aug","يوليو":"Jul","تموز":"Jul","يونيو":"Jun","مايو":"May","ابريل":"Apr","مارس":"Mar","فبراير":"Feb"}
EXACT_LOCK={"BRA":"BRA2","BRA2":"BRA2","BRA2 BALADE":"BRA BALADE","AJAJ":"AJEJ","AJEJ":"AJEJ","FILY":"FILET","FILET":"FILET","MESKAR":"MES2AR","MES2AR":"MES2AR","LABERNAR":"GHASSANI","GHASSANI":"GHASSANI","ABYDA":"ABYDA","ABYAD":"ABYAD"}

def to_arabizi_fast(text):
    for ar,en in ARABIC_NUMS.items(): text=text.replace(ar,en)
    for ar,en in ARABIC_MONTHS.items(): text=text.replace(ar,en)
    for ar,en in FISH_MAP.items(): text=text.replace(ar,en)
    text=text.replace("التاريخ","Date").replace("تاريخ","Date").replace("مش","not")
    return text.replace("سبعة وعشرين","27").replace("خمسة وعشرين","25").replace("تسعة وعشرين","29").replace("واحد","1").replace("خمسة","5").replace("سبعة","7")

def parse_weight_w_grams(text):
    def repl(m):
        total=float(m.group(1))+int(m.group(2))/1000.0
        return f"{total:.3f}".rstrip("0").rstrip(".")+"kg"
    return re.sub(r"(\d+(?:\.\d+)?)\s*(?:kilo|kilos|kg|k)\s*(?:w|wa|\+|and|و)\s*(\d{1,3})\s*(?:gram|gr|g|grams)?\b",repl,text,flags=re.I)

def extract_for_supplier(text):
    mapping={}; default="Bernard"; low=text.lower()
    for m in re.finditer(r"(\w+(?:\s+\w+)?)\s+for\s+(nohra|bernard)",low):
        fish=re.sub(r"(ANTELIAS|ADMA|BROUMANA|BAABDA|OCT|NOV|DEC|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP)","",re.sub(r"^(LA|EL|AL)\s+","",m.group(1).strip().upper())).strip()
        if len(fish)>=2: mapping[fish]=m.group(2).capitalize()
    if "rest for nohra" in low or "rest la nohra" in low: default="Nohra"
    return mapping,default

def extract_fish_name(raw):
    raw=re.sub(r"\d+\s*(?:oct|nov|dec|jan|feb|mar|apr|may|jun|jul|aug|sep)","",raw,flags=re.I)
    raw=re.sub(r"(?:inv|invoice|line\s*total)\s*[:=]\s*\d+(?:\.\d+)?\s*\$?","",raw,flags=re.I)
    up=raw.upper()
    if "BRA" in up and "BALADE" not in up: up=up.replace("BRA","BRA2").replace("BRA22","BRA2")
    up=up.replace("AJAJ","AJEJ").replace("FILY","FILET").replace("FILI","FILET").replace("MESKAR","MES2AR").replace("LABERNAR","GHASSANI")
    raw=up
    for b in ["NOHRA","BERNARD","BROUMANA","ANTELIAS","ADMA","BAABDA","SAMAK","SE3ER","UNIT","INV","INVOICE","$","KILO","KG","LBP","L.L","ZEDLE","GHAYER","L8I","SHELLE","SHIL","REMOVE","UPDATE","FOR"]:
        raw=raw.replace(b,"")
    raw=raw.replace("MES2AR","MES@@AR").replace("BRA2","BRA@@")
    raw=" ".join(re.sub(r"\$?\d+(\.\d+)?","",raw).split()).strip()
    raw=raw.replace("MES@@AR","MES2AR").replace("BRA@@","BRA2")
    if len(raw.split())>3:
        raw="BRA BALADE" if "BALADE" in raw else "LOQ SAKHRI" if "SAKHRI" in raw else "GHAZIL BALADI" if "BALADI" in raw else " ".join(raw.split()[:3])
    if raw.upper() in EXACT_LOCK: raw=EXACT_LOCK[raw.upper()]
    if "BALADE" in raw.upper(): raw="BRA BALADE"
    if "LOQ" in raw.upper() and "SAKHRI" in raw.upper(): raw="LOQ SAKHRI"
    return raw[:30]

def get_week_from_date(d):
    try:
        dt=datetime.strptime(d+" 2026","%d %b %Y"); wd=dt.weekday()
        tue=dt+timedelta(days=1) if wd==0 else dt-timedelta(days=(wd-1)); sun=tue+timedelta(days=5)
        return f"{tue.day}-{sun.day} {tue.strftime('%b')}" if tue.month==sun.month else f"{tue.day} {tue.strftime('%b')}-{sun.day} {sun.strftime('%b')}"
    except: return f"{d} Week"

def parse_any_date(text):
    low=text.lower()
    m=re.search(r"\b(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b",low)
    if m and 1<=int(m.group(1))<=31: return f"{m.group(1).zfill(2)} {m.group(2).capitalize()}"
    m2=re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](?:2026|26))?\b",low)
    if m2:
        months=["","Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]; mm=int(m2.group(2))
        if 1<=mm<=12 and 1<=int(m2.group(1))<=31: return f"{m2.group(1).zfill(2)} {months[mm]}"
    return None

def strip_price_000(price):
    p=str(price or "").strip()
    return p[:-3] if p.endswith("000") and len(p)>3 else p

def detect_intent(t):
    if len(t)>1500 or ("def " in t and "return" in t): return "ignore"
    s=t.lower().strip()
    if s in ["yes","y","ok","eh","na3am","aye","yes confirm"]: return "yes_confirm"
    if s in ["no","n","la","la2","no confirm"]: return "no_confirm"
    if "zedle" in s: return "add"
    if any(w in s for w in ["l8i","shelle","shil","remove","l8e"]): return "delete"
    if any(w in s for w in ["ghayerle","ghayer","update"]): return "update"
    if re.search(r"\d+(?:\.\d+)?\s*(?:kilo|kg|k)\b",s): return "add"
    if any(w in s for w in ["asfar","malifa","sarghous","jrawe","abyad","abyda","aarmout","ghobbos","bezri","bra2","mwasta","sultan","azatli","ghassani","ghazal","firan","filet","ajej","jadla","mes2ar","faride"]): return "add"
    if any(w in s for w in ["date","where","not","mesh","ghayer"]): return "correction"
    return "general"

async def download_media(mid):
    env=get_env()
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r=await c.get(f"https://graph.facebook.com/v19.0/{mid}",headers={"Authorization":f"Bearer {env['WHATSAPP_TOKEN']}"})
            url=r.json().get("url")
            if not url: return None
            return (await c.get(url,headers={"Authorization":f"Bearer {env['WHATSAPP_TOKEN']}"})).content
    except: return None

async def transcribe_voice_fast(mid):
    env=get_env()
    if not env["OPENAI_KEY"]: return None
    try:
        content=await download_media(mid)
        if not content: return None
        with tempfile.NamedTemporaryFile(suffix=".ogg",delete=False) as f: f.write(content); p=f.name
        async with httpx.AsyncClient(timeout=30) as c:
            with open(p,"rb") as af:
                r=await c.post("https://api.openai.com/v1/audio/transcriptions",headers={"Authorization":f"Bearer {env['OPENAI_KEY']}"},files={"file":(p,af,"audio/ogg")},data={"model":"whisper-1","language":"ar","prompt":"Zedle Antelias La Nohra La Bernard Abyda Malifa Filet Sultan Ajej Aarmout Mes2ar Ghassani Bra2 Faride kilo w 800, se3er price, inv invoice total"})
                j=r.json()
                if not j.get("text","").strip(): return None
                raw=j["text"].strip(); converted=parse_weight_w_grams(to_arabizi_fast(raw))
                if any("\u0600"<=ch<="\u06FF" for ch in converted):
                    try:
                        async with httpx.AsyncClient(timeout=8) as c2:
                            r2=await c2.post("https://api.openai.com/v1/chat/completions",headers={"Authorization":f"Bearer {env['OPENAI_KEY']}","Content-Type":"application/json"},json={"model":"gpt-4o-mini","messages":[{"role":"system","content":"Lebanese voice to Arabizi only. 4 kilo w 800=4.8kg. La Nohra section until La Bernard. se3er=price, inv=invoice total as-is. Never invent date/price/inv."},{"role":"user","content":raw}],"temperature":0})
                            return parse_weight_w_grams(r2.json()["choices"][0]["message"]["content"])
                    except: pass
                return converted
    except Exception as e: print(e); traceback.print_exc(); return None

async def read_image(mid,cap=""):
    env=get_env()
    if not env["OPENAI_KEY"]: return cap
    try:
        content=await download_media(mid)
        if not content: return cap
        b64=base64.b64encode(content).decode()
        async with httpx.AsyncClient(timeout=20) as c:
            r=await c.post("https://api.openai.com/v1/chat/completions",headers={"Authorization":f"Bearer {env['OPENAI_KEY']}","Content-Type":"application/json"},json={"model":"gpt-4o-mini","messages":[{"role":"system","content":f"Caption:{cap} Date English only"},{"role":"user","content":[{"type":"text","text":f"Caption:{cap}. Count exact rows. Weight /1000. Line total = inv: number as-is. Format English: FISH Xkg price$ inv: total$ Bra2 Ajej Filet Ghassani Mes2ar Abyda Faride"},{"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{b64}","detail":"high"}}]}],"temperature":0})
            j=r.json()
            return f"{cap}\n{j['choices'][0]['message']['content']}" if "choices" in j else cap
    except: return cap

async def get_ws():
    env=get_env(); import gspread
    from google.oauth2.service_account import Credentials
    creds=Credentials.from_service_account_info(json.loads(env["GOOGLE_CREDS"].strip()),scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"])
    sheet=gspread.authorize(creds).open_by_key(FISH_SHEET_ID); titles=[s.title for s in sheet.worksheets()]
    target=next((t for t in titles if "profit" in t.lower() and "daily" in t.lower()),titles[0])
    return sheet.worksheet(target),target

def parse_msg_regex(text):
    text=parse_weight_w_grams(text); for_map,default_sup=extract_for_supplier(text)
    parts=re.split(r"(la\s+nohra|la\s+bernard|for\s+nohra|for\s+bernard|nohra\s*:|bernard\s*:)",text,flags=re.I)
    sections=[(default_sup,text)] if len(parts)==1 else [("Nohra" if "nohra" in parts[i].lower() else "Bernard",(parts[0]+" "+parts[i+1]) if i==1 else parts[i+1]) for i in range(1,len(parts),2)]
    parsed=[]; cur_where="Antelias"; cur_date=parse_any_date(text) or "NO_DATE"
    cur_week=get_week_from_date(cur_date) if cur_date!="NO_DATE" else ""; low_all=text.lower()
    for w in ["antelias","adma","broumana","baabda"]:
        if w in low_all: cur_where=w.capitalize()
    for sec_sup,sec_text in sections:
        for orig in sec_text.split("\n"):
            orig=orig.strip()
            if not orig: continue
            if re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b",orig,flags=re.I):
                nd=parse_any_date(orig)
                if nd: cur_date=nd; cur_week=get_week_from_date(cur_date)
            matches=list(re.finditer(r"(\d+(?:\.\d+)?)\s*(?:kilo|kilos|kg|k)\b",orig.lower()))
            last=0
            for idx,mm in enumerate(matches):
                fish_raw=re.sub(r"^(and|w|\+|,|asfar:|bernard:|nohra:)\s*","",re.sub(r"^\d+(?:\.\d+)?\s*(?:kilo|kg|k)\s*","",orig[last:mm.start()].strip(),flags=re.I),flags=re.I)
                if ":" in fish_raw and len(fish_raw.split(":")[0])<10: fish_raw=fish_raw.split(":")[-1]
                fish_clean=extract_fish_name(fish_raw)
                after=orig[mm.end():(matches[idx+1].start() if idx+1<len(matches) else len(orig))]
                p_usd=""; p_lbp=""; p_inv=""
                im=re.search(r"(?:inv|invoice|line\s*total)\s*[:=]\s*(\d+(?:\.\d+)?)\s*\$?",after,flags=re.I)
                if im: p_inv=im.group(1)
                pm=re.search(r"se3er\s*(\d+(?:\.\d+)?)\s*\$",after,flags=re.I)
                if pm: p_usd=pm.group(1)
                pm2=re.search(r"se3er\s*(\d+(?:\.\d+)?)\s*(?:alf|lbp|l\.l)",after,flags=re.I)
                if pm2: p_lbp=strip_price_000(pm2.group(1))
                if not p_usd and not p_lbp:
                    bm=re.search(r"(\d+(?:\.\d+)?)\s*\$",re.sub(r"(?:inv|invoice|line\s*total)\s*[:=]\s*\d+(?:\.\d+)?\s*\$?","",after,flags=re.I))
                    if bm:
                        if float(bm.group(1))>25 and not p_inv: p_inv=bm.group(1)
                        else: p_usd=bm.group(1)
                if len(fish_clean)>=2:
                    parsed.append({"fish":fish_clean,"kg":mm.group(1),"supplier":for_map.get(fish_clean.upper(),sec_sup),"where":cur_where,"date":cur_date,"week":cur_week,"price_usd":p_usd,"price_lbp":p_lbp,"fish_invoice":p_inv})
                last=mm.end()
    return parsed

def parse_msg(text): return parse_msg_regex(text)

async def parse_msg_smart(text):
    env=get_env(); text=parse_weight_w_grams(text)
    regex_parsed=parse_msg_regex(text)
    kilo_count=len(re.findall(r"\d+(?:\.\d+)?\s*(?:kilo|kilos|kg|k)\b",text,flags=re.I))
    if regex_parsed and len(regex_parsed)>=kilo_count:
        return regex_parsed
    if env["OPENAI_KEY"]:
        try:
            async with httpx.AsyncClient(timeout=12) as c:
                r=await c.post("https://api.openai.com/v1/chat/completions",headers={"Authorization":f"Bearer {env['OPENAI_KEY']}","Content-Type":"application/json"},json={"model":"gpt-4o-mini","messages":[{"role":"system","content":"Nohra fish parser. Never invent price/inv/date. Fish Retail shi w Fish Invoice shi tene: retail=kg x price (sheet formula), invoice=inv: number AS-IS never calculated. Ajej 50 kilo 5.5$ inv: 325$ = kg50 price_usd5.5 fish_invoice325. Bare amount over 25$ with no inv = fish_invoice. No inv = fish_invoice empty. Nohra:/La Nohra section until Bernard:/La Bernard, ALL fish in section. 4 kilo w 800=4.8kg. 400 alf=400. ONLY JSON {\"date\":\"12 Dec\",\"where\":\"Broumana\",\"items\":[{\"fish\":\"Ajej\",\"kg\":\"50\",\"supplier\":\"Nohra\",\"price_usd\":\"5.5\",\"price_lbp\":\"\",\"fish_invoice\":\"325\"}]}"},{"role":"user","content":text}],"temperature":0})
                content=r.json()["choices"][0]["message"]["content"].strip().replace("```json","").replace("```","").strip()
                print("AI PARSE:",content); data=json.loads(content); date=data.get("date","NO_DATE")
                if date!="NO_DATE":
                    dm=re.match(r"(\d{1,2})\s*(.+)",date)
                    if dm: date=f"{dm.group(1).zfill(2)} {dm.group(2).capitalize()[:3]}"
                    week=get_week_from_date(date)
                else: week=""
                parsed=[{"fish":str(it["fish"]),"kg":str(it["kg"]),"supplier":it.get("supplier","Bernard"),"where":data.get("where","Antelias"),"date":date,"week":week,"price_usd":str(it.get("price_usd","") or ""),"price_lbp":strip_price_000(it.get("price_lbp","")) if it.get("price_lbp") else "","fish_invoice":str(it.get("fish_invoice","") or "")} for it in data.get("items",[])]
                if len(parsed)>len(regex_parsed): return parsed
        except Exception as e: print("AI parse fail",e)
    return regex_parsed

def fmt_line(p,with_date=True):
    pt=f" se3er {p['price_usd']}$" if p.get("price_usd") else f" se3er {p['price_lbp']} LBP" if p.get("price_lbp") else ""
    if p.get("fish_invoice"): pt+=f" inv: {p['fish_invoice']}$"
    return f"{p['fish']} {p['kg']}kg {p['supplier']} {p['date']} {p['where']}{pt}" if with_date else f"{p['fish']} {p['kg']}kg {p['supplier']}{pt}"

async def write_pending(phone):
    if phone not in PENDING: return "Ma fi pending"
    plist=PENDING[phone]
    try:
        ws,_=await get_ws(); vals=ws.get_all_values(); forms=ws.get(f"A1:M{len(vals)}",value_render_option="FORMULA")
        last=next((i+1 for i in range(len(vals)-1,-1,-1) if len(vals[i])>5 and (str(vals[i][5]).strip() or (len(vals[i])>6 and str(vals[i][6]).strip()))),1)
        try: last_f=ws.get(f"A{last}:M{last}",value_render_option="FORMULA")[0]
        except: last_f=[""]*13
        while len(last_f)<13: last_f.append("")
        def sc(f,nr): return str(f).replace(str(last),str(nr)) if f and "=" in str(f) else ""
        last_g=last_p=""; last_g_r=last_p_r=0
        for i in range(len(forms)-1,-1,-1):
            if len(forms[i])>3 and "SUM" in str(forms[i][3]).upper() and not last_g: last_g,last_g_r=str(forms[i][3]),i+1
            if len(forms[i])>4 and "SUM" in str(forms[i][4]).upper() and not last_p: last_p,last_p_r=str(forms[i][4]),i+1
        existing={(str(r[1]).strip(),str(r[2]).strip().lower()) for r in vals if len(r)>2 and str(r[1]).strip() and str(r[2]).strip()}
        added=updated=0; prev=""; seen=set()
        for it in sorted(plist,key=lambda x:(x["date"],x["where"])):
            if prev and it["date"]!=prev: ws.append_row([""]*13,value_input_option="USER_ENTERED")
            prev=it["date"]; key=(it["date"],it["where"].lower()); is_first=key not in seen
            fidx=next((i+1 for i,row in enumerate(ws.get_all_values()) if len(row)>6 and str(row[1]).strip()==it["date"] and str(row[2]).strip().lower()==it["where"].lower() and str(row[5]).strip().lower()==it["supplier"].lower() and str(row[6]).strip().upper()==str(it["fish"]).upper()),-1)
            if fidx!=-1:
                ws.update(f"J{fidx}",[[it["kg"]]],value_input_option="USER_ENTERED")
                if it.get("price_usd"):
                    ws.update(f"H{fidx}",[[it["price_usd"]]],value_input_option="USER_ENTERED"); ws.update(f"I{fidx}",[[""]],value_input_option="USER_ENTERED")
                elif it.get("price_lbp"):
                    ws.update(f"I{fidx}",[[it["price_lbp"]]],value_input_option="USER_ENTERED"); ws.update(f"H{fidx}",[[f"=I{fidx}/89"]],value_input_option="USER_ENTERED")
                if it.get("fish_invoice"): ws.update(f"L{fidx}",[[it["fish_invoice"]]],value_input_option="USER_ENTERED")
                cf=ws.get(f"K{fidx}:M{fidx}",value_render_option="FORMULA")
                if cf and cf[0]:
                    while len(cf[0])<3: cf[0].append("")
                    if not str(cf[0][0]).strip(): ws.update(f"K{fidx}",[[sc(last_f[10],fidx)]],value_input_option="USER_ENTERED")
                    if not str(cf[0][1]).strip() and not it.get("fish_invoice"): ws.update(f"L{fidx}",[[sc(last_f[11],fidx)]],value_input_option="USER_ENTERED")
                    if not str(cf[0][2]).strip(): ws.update(f"M{fidx}",[[sc(last_f[12],fidx)]],value_input_option="USER_ENTERED")
                updated+=1
            else:
                nr=len(ws.get_all_values())+1; row=[""]*13
                row[0],row[1],row[2]=it["week"],it["date"],it["where"]
                if is_first and key not in existing:
                    row[3]=last_g.replace(str(last_g_r),str(nr)) if last_g else sc(last_f[3],nr)
                    row[4]=last_p.replace(str(last_p_r),str(nr)) if last_p else sc(last_f[4],nr)
                seen.add(key); existing.add(key)
                row[5],row[6]=it["supplier"],it["fish"]
                row[7]=it["price_usd"] if it.get("price_usd") else f"=I{nr}/89" if it.get("price_lbp") else ""
                row[8]=it.get("price_lbp",""); row[9]=it["kg"]
                row[10]=sc(last_f[10],nr)
                row[11]=it["fish_invoice"] if it.get("fish_invoice") else sc(last_f[11],nr)
                row[12]=sc(last_f[12],nr)
                ws.update(f"A{nr}:M{nr}",[row],value_input_option="USER_ENTERED"); added+=1
        del PENDING[phone]
        return f"Zabtet {added} new {updated} updated! {plist[0]['date']}"
    except Exception as e: traceback.print_exc(); return f"Error:{e}"

async def handle(text,phone):
    if not text or len(text.strip())<2: return "Eh ma fehmet, eb3at: Zedle broumana 12 dec Nohra: ajej 50 kilo 5.5$ inv: 325$"
    text=parse_weight_w_grams(to_arabizi_fast(text)); low=text.lower(); intent=detect_intent(text)
    print("INTENT:",intent,"TEXT:",low)
    if phone in PENDING and PENDING[phone] and intent not in ["add","yes_confirm","no_confirm"]:
        dates=re.findall(r"(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)",low)
        if dates and any(w in low for w in ["date","not","mesh","ghayer"]):
            nd=f"{dates[0][0].zfill(2)} {dates[0][1].capitalize()}"
            for it in PENDING[phone]: it["date"]=nd; it["week"]=get_week_from_date(nd)
            return f"Zabtet! Ghayart date la {nd}:\n"+"\n".join(fmt_line(p) for p in PENDING[phone])+"\n\nConfirm? YES / NO"
        wc=re.search(r"(adma|broumana|baabda|antelias)",low)
        if wc and any(w in low for w in ["where","mesh","not"]):
            for it in PENDING[phone]: it["where"]=wc.group(1).capitalize()
            return "Zabtet! Ghayart where:\n"+"\n".join(fmt_line(p) for p in PENDING[phone])+"\n\nConfirm? YES / NO"
        if "kamen" in low or "zid" in low:
            extra=await parse_msg_smart(text)
            if extra:
                PENDING[phone].extend(extra)
                return f"Zedle kamen! Total {len(PENDING[phone])}:\n"+"\n".join(fmt_line(p) for p in PENDING[phone])+"\n\nConfirm? YES / NO"
    if intent=="yes_confirm":
        if phone not in PENDING: return "Ma fi pending"
        if PENDING[phone][0]["date"]=="NO_DATE": return "Shu el DATE? Oul: Date 12 Dec"
        return await write_pending(phone)
    if intent=="no_confirm":
        PENDING.pop(phone,None); return "Ok ma zedet, pending cleared!"
    try:
        ws,_=await get_ws(); vals=ws.get_all_values()
        if intent=="delete":
            t=text.lower()
            for w in ["l8i","shelle","shil","remove","l8e"]: t=t.replace(w,"")
            parts=[p for p in re.sub(r"\d+\s*(?:oct|nov|dec)","",t).split() if len(p)>=3]
            if not parts: return "Eb3at: L8i sultan"
            st=parts[0].upper()
            for i in range(len(vals)-1,0,-1):
                if len(vals[i])>6 and st in str(vals[i][6]).upper(): ws.delete_rows(i+1); return f"Chilt {st} row {i+1}!"
            return f"Ma la2et {st}"
        if intent in ["add","update"]:
            PENDING.pop(phone,None); parsed=await parse_msg_smart(text)
            if not parsed: return "Eh ma fehmet, eb3at: Zedle broumana 12 dec Nohra: ajej 50 kilo 5.5$ inv: 325$"
            PENDING[phone]=parsed
            if parsed[0]["date"]=="NO_DATE":
                return "Eh fehmet el samak:\n"+"\n".join(fmt_line(p,False) for p in parsed)+"\n\nBas shu el DATE? Oul: Date 12 Dec"
            return f"Rah zid hek - {len(parsed)} samke:\n"+"\n".join(fmt_line(p) for p in parsed)+"\n\nConfirm? YES / NO"
    except Exception as e: traceback.print_exc(); return f"Error:{e}"
    return "Eh ma fehmet, eb3at: Zedle broumana 12 dec Nohra: ajej 50 kilo 5.5$ inv: 325$"

app=FastAPI()
@app.get("/")
async def root(): return HTMLResponse("<h2>Nohra SMART - Retail formula, Invoice inv as-is - LIVE</h2>")
@app.get("/webhook/whatsapp")
async def verify(request:Request):
    if request.query_params.get("hub.mode")=="subscribe" and request.query_params.get("hub.verify_token")==VERIFY_TOKEN:
        return PlainTextResponse(content=request.query_params.get("hub.challenge") or "",status_code=200)
    from fastapi import HTTPException; raise HTTPException(status_code=403)
@app.post("/webhook/whatsapp")
async def receive(request:Request):
    body=await request.json()
    try:
        val=body["entry"][0]["changes"][0]["value"]
        if "messages" not in val: return {"ok":True}
        msg=val["messages"][0]; frm=msg["from"]; mtype=msg.get("type","text")
        if mtype=="text": txt=msg["text"]["body"]
        elif mtype in ["audio","voice"]: txt=await transcribe_voice_fast(msg[mtype]["id"]) or ""
        elif mtype=="image": txt=await read_image(msg["image"]["id"],msg["image"].get("caption",""))
        else: txt=msg.get("text",{}).get("body","Hello")
        reply=await handle(txt or "ma fehmet voice",frm)
        env=get_env()
        if reply and env["WHATSAPP_TOKEN"]:
            async with httpx.AsyncClient(timeout=15) as c:
                await c.post(f"https://graph.facebook.com/v19.0/{env['PHONE_ID']}/messages",headers={"Authorization":f"Bearer {env['WHATSAPP_TOKEN']}"},json={"messaging_product":"whatsapp","to":frm,"type":"text","text":{"body":reply[:1500]}})
        return {"sent":True}
    except Exception as e: traceback.print_exc(); return {"error":str(e)}
