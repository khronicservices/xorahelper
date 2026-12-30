import sqlite3,json,os,copy,time,re
from pathlib import Path
from defaults import DEFAULT,EMOJIS
ROOT=Path(os.getenv('DATA_DIR','data')); ROOT.mkdir(parents=True,exist_ok=True)
DB=sqlite3.connect(ROOT/'xora.sqlite3')
DB.execute('PRAGMA journal_mode=WAL')
DB.execute('CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
DB.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts INTEGER, kind TEXT, detail TEXT)')
DB.commit()
def get(key,default=None):
    r=DB.execute('SELECT value FROM kv WHERE key=?',(key,)).fetchone()
    return json.loads(r[0]) if r else copy.deepcopy(default)
def put(key,value):
    with DB: DB.execute('INSERT INTO kv VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps(value,ensure_ascii=False)))
def config():
    data=get('config',DEFAULT)
    for key,val in DEFAULT.items():
        if key not in data:data[key]=copy.deepcopy(val)
    for key,val in DEFAULT['audit_routes'].items():data['audit_routes'].setdefault(key,val)
    for key,val in DEFAULT['verification'].items():data['verification'].setdefault(key,val)
    for key,val in DEFAULT['emoji_ids'].items():data['emoji_ids'].setdefault(key,val)
    return data
def record(kind,detail,ts=None):
    with DB: DB.execute('INSERT INTO events(ts,kind,detail) VALUES(?,?,?)',(int(ts if ts is not None else time.time()),kind,str(detail)))
def recent():
    return [dict(ts=r[0],kind=r[1],detail=r[2]) for r in DB.execute('SELECT ts,kind,detail FROM events ORDER BY id DESC LIMIT 100')]
def stats():
    t=list(get('tickets',{}).values())
    return dict(total=len(t),open=sum(x['state']!='closed' for x in t),closed=sum(x['state']=='closed' for x in t),claimed=sum(bool(x.get('claim')) and x['state']!='closed' for x in t),submitted=sum(bool(x.get('submitted')) for x in t),by_type={k:sum(x['type']==k for x in t) for k in dict.fromkeys([*config()['tickets'],*(x['type'] for x in t)])})


# Custom ticket types use stable keys independent of their editable display name.
MAX_TICKET_TYPES=30
MAX_PANEL_TYPES=6
MAX_PANEL_TEXT=3400
def validate_ticket_types(candidate,previous,check_channel,check_roles):
    tickets=candidate['tickets']
    if not isinstance(tickets,dict) or not 1<=len(tickets)<=MAX_TICKET_TYPES:
        raise ValueError(f'Keep between 1 and {MAX_TICKET_TYPES} ticket types (including disabled types).')
    if not set(DEFAULT['tickets']).issubset(tickets) or not set(previous['tickets']).issubset(tickets):
        raise ValueError('Ticket types cannot be deleted; disable them instead to preserve history.')
    def text(value,maximum,required=False):
        return isinstance(value,str) and len(value)<=maximum and (not required or bool(value.strip()))
    if not text(candidate['panel_title'],180,True) or not text(candidate['panel_description'],900):
        raise ValueError('Panel title/description invalid or too long')
    for key,t in tickets.items():
        if key not in DEFAULT['tickets'] and not re.fullmatch(r'custom-[0-9a-f]{24}',key):
            raise ValueError('Invalid custom ticket identifier')
        if not isinstance(t,dict) or not {'name','description','emoji','category','roles','sections'}.issubset(t):
            raise ValueError('Incomplete ticket type')
        if not isinstance(t.get('enabled',True),bool):
            raise ValueError('Ticket visibility must be enabled or disabled')
        if not text(t['name'],80,True) or not text(t['description'],1200):
            raise ValueError('Ticket name or description invalid/too long')
        if not isinstance(t['emoji'],str) or (t['emoji'] and t['emoji'] not in EMOJIS):
            raise ValueError('Invalid ticket emoji slot')
        if not isinstance(t['category'],str):
            raise ValueError('Invalid ticket category')
        check_channel(t['category'],True);check_roles(t['roles'])
        if key not in DEFAULT['tickets'] and t.get('enabled',True) and not t['category']:
            raise ValueError('Choose a category for '+t['name']+' or disable it until ready.')
        sections=t['sections']
        if not isinstance(sections,list) or not 1<=len(sections)<=15:
            raise ValueError('Each ticket must have 1–15 sections')
        for section in sections:
            if not isinstance(section,dict) or not text(section.get('name'),256,True):
                raise ValueError('Invalid section title')
            questions=section.get('questions')
            if not isinstance(questions,list) or not 1<=len(questions)<=25:
                raise ValueError('Each section must have 1–25 questions')
            for q in questions:
                if not isinstance(q,dict) or not text(q.get('text'),2000,True):
                    raise ValueError('Invalid question')
                opts=q.get('options')
                if not isinstance(opts,list) or len(opts)>25 or any(not text(x,100,True) for x in opts):
                    raise ValueError('Invalid dropdown options (max 25)')
    return candidate

def ticket_panel_groups(c):
    # Keep comfortable margins below Discord's per-message component and text limits.
    # Every group is a standalone panel; the banner is attached only to the first.
    base=len(c['panel_title'])+len(c['panel_description'])+100
    groups=[];group=[];used=base
    for key,t in c['tickets'].items():
        if not t.get('enabled',True):continue
        cost=len(t['name'])+len(t['description'])+12
        if group and (len(group)>=MAX_PANEL_TYPES or used+cost>MAX_PANEL_TEXT):
            groups.append(group);group=[];used=base
        if used+cost>MAX_PANEL_TEXT:raise ValueError('Ticket panel text is too long')
        group.append(key);used+=cost
    if group:groups.append(group)
    return groups
