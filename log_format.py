"""Structured audit formatting, independent from network I/O."""
def mention(obj,kind='user',fallback_id=None):
    ident=getattr(obj,'id',fallback_id)
    if ident is None:return 'Unknown / unavailable'
    tag={'user':f'<@{ident}>','role':f'<@&{ident}>','channel':f'<#{ident}>'}[kind]
    return tag
def roles_text(roles):
    return ', '.join(mention(r,'role') for r in roles or []) or 'None'
def role_fields(entry):
    # Discord $add goes into after.roles and $remove into before.roles.
    return {'User':mention(entry.target),'Roles Added':roles_text(getattr(entry.after,'roles',[])),
            'Roles Removed':roles_text(getattr(entry.before,'roles',[])),
            'Role Updater':mention(getattr(entry,'user',None),fallback_id=entry.user_id)}
def permission_delta(before,after):
    b=dict(before or []);a=dict(after or [])
    nice=lambda xs:', '.join(x.replace('_',' ').title() for x in sorted(xs)) or 'None'
    return {'Permissions Added':nice(k for k,v in a.items() if v and not b.get(k)),
            'Permissions Removed':nice(k for k,v in b.items() if v and not a.get(k))}
def value_text(v):
    if v is None:return 'None'
    if isinstance(v,(list,tuple)):return ', '.join(value_text(x) for x in v) or 'None'
    if getattr(v,'mention',None):return v.mention
    if isinstance(v,bool):return 'Yes' if v else 'No'
    if type(v).__name__=='Permissions':return ', '.join(k.replace('_',' ').title() for k,on in v if on) or 'None'
    return str(v)
def changed_fields(entry):
    b=dict(entry.before);a=dict(entry.after)
    out={}
    for k in sorted(set(a)|set(b)):
        if k in ('roles','permissions'):continue
        bv=value_text(b.get(k));av=value_text(a.get(k))
        if bv!=av:out[k.replace('_',' ').title()]=f'{bv} → {av}'
        if len(out)>=14:break
    return out
