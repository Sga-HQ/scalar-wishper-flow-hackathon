"""Bounded public postal lookups. Suggestions are never accepted as user facts."""
from copy import deepcopy
import secrets
import time
from urllib.parse import quote
import httpx
from google.adk.tools import ToolContext
from .tools import STATE_KEY, _state, _user_turn, _user_text, AFFIRMATIONS
from .validation import validate,normalise

LOCATION_KEY='civic_location'
SOURCE='https://www.postalpincode.in/Api-Details'
_cache={}

async def fetch_postal(kind,query):
    key=(kind,query.casefold())
    cached=_cache.get(key)
    if cached and time.monotonic()-cached[0]<3600:
        return deepcopy(cached[1])
    async with httpx.AsyncClient(timeout=7,follow_redirects=False,trust_env=False) as client:
        response=await client.get('https://api.postalpincode.in/'+kind+'/'+quote(query,safe=''),headers={'Accept':'application/json'})
        response.raise_for_status()
        if len(response.content)>400000:
            raise ValueError('postal_response_too_large')
        payload=response.json()
    if not isinstance(payload,list) or not payload or not isinstance(payload[0],dict):
        raise ValueError('invalid_postal_response')
    data=payload[0]
    rows=[]
    for row in (data.get('PostOffice') or [])[:300]:
        if not isinstance(row,dict) or str(row.get('Country','')).casefold()!='india':
            continue
        state=str(row.get('State') or '').strip()
        if state.casefold() in {'','na','null','none'}:
            continue
        rows.append({'post_office':str(row.get('Name') or '')[:100],
                     'district':str(row.get('District') or '')[:100],
                     'state':state[:100],'pin_code':str(row.get('Pincode') or row.get('PINCode') or query if kind=='pincode' else row.get('Pincode') or row.get('PINCode') or '')[:6]})
    if len(_cache)>128:
        _cache.pop(next(iter(_cache)))
    _cache[key]=(time.monotonic(),rows)
    return deepcopy(rows)


def _known_input(value,field,ctx):
    known=_state(ctx)['answers'].get(field,'')
    return normalise(value).casefold()==normalise(known).casefold() or normalise(value).casefold() in normalise(_user_text(ctx)).casefold()


async def lookup_location(city: str,pin_code: str,tool_context: ToolContext, city_query: str = "") -> dict:
    """Look up state/district/post offices from a user-supplied city or PIN.

    Pass empty strings for unavailable inputs. city must match the resident's
    stored wording. If it uses a local script, supply city_query as the faithful
    English city name for the postal search (e.g. city='हैदराबाद', city_query='Hyderabad').
    This query never overwrites the stored city. Record the supplied city/PIN first
    when possible. Prefer PIN lookup if both exist. This is a third-party mirror,
    not municipal boundary or address verification. Never invent a PIN from city.
    Read back a suggestion and ask for confirmation; use confirm_location ONLY on
    the user's NEXT explicit yes. Multiple candidate states need clarification.
    A postal district or post-office name is NOT automatically the user's city or
    locality. Ask the user which locality matches; do not fill it from this tool.
    """
    city=normalise(city)
    pin_code=normalise(pin_code)
    if pin_code:
        pin_code,error=validate(pin_code,'pin',True)
        if error:return {'error':'invalid_pin','question':error}
        if not _known_input(pin_code,'pin_code',tool_context):
            return {'error':'user_supplied_pin_required'}
        kind,query='pincode',pin_code
    elif city:
        if len(city)<3 or len(city)>80 or not _known_input(city,'city',tool_context):
            return {'error':'user_supplied_city_required'}
        if city_query:
            city_query=normalise(city_query)
            if len(city_query)<3 or len(city_query)>80 or not all(c.isalpha() or c in " .'-" for c in city_query):
                return {'error':'invalid_city_query'}
        kind,query='postoffice',city_query or city
    else:
        return {'error':'city_or_pin_required'}
    try:
        rows=await fetch_postal(kind,query)
    except (httpx.HTTPError,ValueError,TypeError,KeyError):
        tool_context.state[LOCATION_KEY]={'query':query,'kind':kind,'status':'unavailable','confirmed':False,'source':SOURCE}
        return {'status':'unavailable','instruction':'Lookup unavailable. Ask the state/locality manually. Do not guess or block the draft.'}
    if not rows:
        tool_context.state[LOCATION_KEY]={'query':query,'kind':kind,'status':'unavailable','confirmed':False,'source':SOURCE}
        return {'status':'no_match','instruction':'No postal match found. Ask the user to check the PIN or supply the state manually.'}
    record=_state(tool_context)
    grouped={}
    for row in rows:
        grouped.setdefault(row['state'],[]).append(row)
    candidates=[]
    for state,entries in sorted(grouped.items()):
        candidates.append({'id':secrets.token_hex(6),'state':state,
            'districts':sorted({r['district'] for r in entries if r['district']}),
            'post_offices':sorted({r['post_office'] for r in entries if r['post_office']})[:30],
            'proposed_answers':{'state':state,**({'pin_code':pin_code} if pin_code else {})}})
    proposal={'query':query,'kind':kind,'candidates':candidates,'source':SOURCE,
        'third_party':True,'municipal_boundaries_verified':False,'user_turn':_user_turn(tool_context)[1],
        'anchors':{key:record['answers'].get(key) for key in ('city','pin_code','state')},
        'confirmed':False}
    tool_context.state[LOCATION_KEY]=proposal
    existing_state=record['answers'].get('state','')
    district_matches=[c['id'] for c in candidates if any(normalise(d).casefold()==query.casefold() for d in c['districts'])] if city else []
    recommended=candidates[0]['id'] if len(candidates)==1 else district_matches[0] if len(district_matches)==1 else None
    return {'status':'needs_confirmation','candidates':candidates,'source':SOURCE,'recommended_candidate_id':recommended,
        'conflicts_with_state':bool(existing_state and all(existing_state.casefold()!=c['state'].casefold() for c in candidates)),
        'instruction':'Read the proposed state and postal areas once. Ask whether the state is correct; wait for a NEW user answer. Clarify conflicts or multiple states. Never replace the city with a postal district.'}


def confirm_location(candidate_id: str,tool_context: ToolContext) -> dict:
    """Accept a previously read-back location suggestion after a fresh explicit yes.

    Updates only suggested state and the user-supplied PIN, not city/locality.
    Does not independently verify residence, identity or municipal jurisdiction.
    """
    from .tools import get_intake_status
    proposal=deepcopy(tool_context.state.get(LOCATION_KEY,{}))
    candidate=next((c for c in proposal.get('candidates',[]) if c['id']==candidate_id),None)
    if not candidate:return {'error':'location_lookup_required'}
    record=_state(tool_context)
    if proposal.get('confirmed_candidate')==candidate_id and all(record['answers'].get(k)==v for k,v in candidate['proposed_answers'].items()):
        return {'accepted':True,'unchanged':True,'intake':get_intake_status(tool_context),'instruction':'Already confirmed. Continue without repeating this location question.'}
    current_turn=_user_turn(tool_context)[1]
    if not current_turn or current_turn==proposal.get('user_turn'):
        return {'error':'wait_for_location_confirmation'}
    confirmation=normalise(_user_text(tool_context)).casefold().rstrip('.!।?')
    if confirmation not in AFFIRMATIONS:
        return {'error':'explicit_location_confirmation_required'}
    record=_state(tool_context)
    anchors={key:record['answers'].get(key) for key in ('city','pin_code','state')}
    if anchors!=proposal['anchors']:
        return {'error':'location_suggestion_stale','instruction':'Run lookup again with the corrected location.'}
    record['answers'].update(candidate['proposed_answers'])
    if record['answers'].get('pin_code'):record['pin_status']='provided'
    record['revision']+=1
    record.update(review=None,receipt=None)
    record['location_provenance']={'source':SOURCE,'query':proposal['query'],'method':'postal_lookup_user_confirmed','candidate_id':candidate_id}
    tool_context.state[STATE_KEY]=record
    proposal.update(confirmed=True,confirmed_candidate=candidate_id)
    tool_context.state[LOCATION_KEY]=proposal
    status=get_intake_status(tool_context)
    result={'accepted':True,'intake':status,
            'instruction':'State suggestion accepted by the user. Continue with the next missing field; do not repeat the same confirmation.'}
    if status['status']=='ready_for_review':
        from .tools import prepare_review
        result['review']=prepare_review(tool_context)
        result['instruction']='Read the complete summary once, say the likely department and that submission is simulated, then wait for fresh final confirmation.'
    return result
