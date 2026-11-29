"""Session language preferences and revision-bound presentation, never intake facts."""
from copy import deepcopy
from pydantic import BaseModel, ConfigDict, Field
from google.adk.tools import ToolContext
from .tools import STATE_KEY, _user_text
from .validation import normalise

PREFERENCES_KEY = 'civic_preferences'
DISPLAY_KEY = 'civic_display'
SCREEN_LANGUAGES = {'en', 'hi', 'te'}
SPOKEN_LANGUAGES = SCREEN_LANGUAGES | {'auto', 'mr', 'ta', 'kn', 'ml', 'bn', 'gu', 'pa', 'ur', 'or', 'as'}

class DisplayValue(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field: str
    source_value: str = Field(description='Exact stored value from the latest intake, unchanged.')
    translated_value: str = Field(description='Faithful display translation. Preserve names, addresses and identifiers unless explicitly asked to transliterate.')


def set_language_preferences(spoken_language: str, screen_language: str, evidence: str, tool_context: ToolContext) -> dict:
    """Set speech and screen preferences independently, based on the current user.

    Use an empty string for an unchanged preference. You may detect the spoken
    language from speech. A screen change needs an exact current-user quote showing
    clear intent, which MAY BE IMPLIED: 'Hindi mein dikhao', 'I cannot read English'
    when the resident prefers Hindi, or simply 'Hindi please'. No exact command
    phrase is required. 'Speak Hindi, show English' sets them independently.
    Speaking a language alone is not a reading preference. If meaning is unclear,
    ask a natural short question; never demand a specific formula of words.
    """
    if spoken_language and spoken_language not in SPOKEN_LANGUAGES:
        return {'error':'unsupported_spoken_language'}
    if screen_language and screen_language not in SCREEN_LANGUAGES:
        return {'error':'unsupported_screen_language','available':['en','hi','te']}
    prefs = deepcopy(tool_context.state.get(PREFERENCES_KEY, {'spoken_language':'auto','screen_language':'en','screen_confirmed':False}))
    if screen_language:
        if not evidence.strip() or normalise(evidence) not in normalise(_user_text(tool_context)):
            return {'error':'user_preference_evidence_required'}
        prefs.update(screen_language=screen_language,screen_confirmed=True)
    if spoken_language:
        prefs['spoken_language']=spoken_language
    tool_context.state[PREFERENCES_KEY]=prefs
    tool_context.state[DISPLAY_KEY]={}
    return {'preferences':prefs,'instruction':'Apply independently. Use update_display for the selected screen language. Do not change any civic answers.'}


def update_display(screen_language: str, assistant_text: str, values: list[DisplayValue], tool_context: ToolContext, spoken_text: str = "") -> dict:
    """Publish the assistant reply and field values in the chosen SCREEN language.

    Provide spoken_text: the EXACT short reply in the spoken language, and
    assistant_text: the same meaning in the screen language. The audio transcript
    is checked against spoken_text before any audio can play. Speak those words
    exactly once after the tool finishes. Translate faithfully; spoken language may be
    different. Preserve names, addresses, digits and reference numbers. All field
    source_value strings must match the CURRENT validated answers exactly. This
    tool only changes presentation; it cannot record answers or confirm a draft.
    """
    from .scope import programming_request
    if programming_request(assistant_text):
        return {'error':'out_of_scope_display','instruction':'Do not show or read code. Briefly redirect to the civic issue once.'}
    prefs=tool_context.state.get(PREFERENCES_KEY, {'screen_language':'en'})
    if screen_language != prefs.get('screen_language') or screen_language not in SCREEN_LANGUAGES:
        return {'error':'wrong_display_language','use':prefs.get('screen_language','en')}
    script_ranges={'hi':('\u0900','\u097f'),'te':('\u0c00','\u0c7f')}
    if screen_language in script_ranges:
        low,high=script_ranges[screen_language]
        if not any(low<=c<=high for c in assistant_text):
            return {'error':'untranslated_display','instruction':f'Translate assistant_text into {screen_language} using its native script. English text with a language label is not a translation. Keep spoken_text in the spoken language and preserve factual names and identifiers.'}
    if not spoken_text:
        if prefs.get('spoken_language','en') not in {'auto',prefs.get('screen_language','en')}:
            return {'error':'spoken_text_required','instruction':'Provide the exact spoken-language reply as spoken_text; assistant_text uses the screen language.'}
        spoken_text=assistant_text
    if programming_request(spoken_text):
        return {'error':'out_of_scope_speech','instruction':'Do not provide code. Redirect briefly to the civic issue.'}
    if len(assistant_text)>5000 or len(spoken_text)>5000 or len(values)>100:
        return {'error':'display_too_large'}
    record=tool_context.state.get(STATE_KEY,{})
    answers=record.get('answers',{})
    import re
    receipt=record.get('receipt')
    for text in (assistant_text,spoken_text):
        refs=re.findall(r'\bDEMO[- ‑–]([A-Fa-f0-9]{10})\b',text,re.I)
        if refs and (not receipt or any(ref.upper()!=receipt['reference'][5:].upper() for ref in refs)):
            return {'error':'receipt_reference_mismatch','instruction':'Use only the exact reference returned by finalize_prototype, or omit it.'}
    translations={}
    for item in values:
        item=DisplayValue.model_validate(item)
        if item.field not in answers or item.source_value != answers[item.field]:
            return {'error':'stale_display_value','field':item.field}
        if not item.translated_value.strip() or len(item.translated_value)>2000:
            return {'error':'invalid_display_value'}
        translations[item.field]={'source':item.source_value,'text':item.translated_value}
    if set(translations) != set(answers):
        return {'error':'incomplete_display_values','missing_fields':sorted(set(answers)-set(translations)),
                'instruction':'Include every current accepted field with its exact source value.'}
    from .tools import pending_readback
    pending=pending_readback(tool_context)
    templates={
        'en':'I heard: {}. Is that correct?',
        'hi':'मैंने यह समझा: {}। क्या यह सही है?',
        'te':'నేను అర్థం చేసుకున్నది: {}. ఇది సరైనదేనా?'}
    def read_values(keys,lang):
        return '; '.join(translations[k]['text'] if lang==screen_language else answers[k] for k in keys)
    # Full review has its own fresh-confirmation gate. During collection, the
    # model may not skip straight past the accepted answers to another question.
    if pending and not record.get('review'):
        def readback(lang):
            return templates.get(lang,templates['en']).format(read_values(pending['answers'],lang))
        # A pending postal suggestion also needs its own confirmation question.
        location=tool_context.state.get('civic_location',{})
        if not location.get('candidates') or location.get('confirmed'):
            assistant_text=readback(screen_language)
            spoken_text=readback(prefs.get('spoken_language','en'))
        pending['published']=True
        tool_context.state['civic_readback']=pending
    if record.get('review') and not receipt:
        review_text={
            'en':'Please verify these details: {}. This is a prototype demo; nothing will be sent to government. Shall I simulate submission?',
            'hi':'कृपया ये विवरण जाँचें: {}। यह प्रोटोटाइप डेमो है; सरकार को कुछ नहीं भेजा जाएगा। क्या मैं डेमो जमा करूँ?',
            'te':'దయచేసి వివరాలు తనిఖీ చేయండి: {}. ఇది నమూనా మాత్రమే; ప్రభుత్వానికి ఏమీ పంపము. నమూనా సమర్పించాలా?'}
        assistant_text=review_text[screen_language].format(read_values(answers,screen_language))
        spoken_lang=prefs.get('spoken_language','en')
        if spoken_lang=='auto':spoken_lang=screen_language
        if spoken_lang in review_text:spoken_text=review_text[spoken_lang].format(read_values(answers,spoken_lang))
    if receipt:
        from .routing import suggested_department
        department=(receipt.get('suggested_department') or suggested_department(record['profile_id']))['labels']
        closing={
            'en':'Demo submission complete. Your reference is {ref}. Intended department: {dept}. Nothing was sent to government. Thank you for letting us know. Returning to the home screen.',
            'hi':'डेमो जमा हो गया। आपकी संदर्भ संख्या {ref} है। संबंधित विभाग: {dept}। सरकार को कुछ नहीं भेजा गया है। हमें बताने के लिए धन्यवाद। अब होम स्क्रीन खुलेगी।',
            'te':'నమూనా సమర్పణ పూర్తయింది. మీ సూచన సంఖ్య {ref}. సంబంధిత విభాగం: {dept}. ప్రభుత్వానికి ఏమీ పంపలేదు. తెలియజేసినందుకు ధన్యవాదాలు. హోమ్ తెర తెరుచుకుంటుంది.'}
        def closing_text(lang):
            return closing[lang].format(ref=receipt['reference'],dept=department.get(lang,department['en']))
        assistant_text=closing_text(screen_language)
        spoken_lang=prefs.get('spoken_language','en')
        if spoken_lang=='auto':spoken_lang=screen_language
        if spoken_lang in closing:spoken_text=closing_text(spoken_lang)
    tool_context.state[DISPLAY_KEY]={'language':screen_language,'assistant_text':assistant_text,'spoken_text':spoken_text,
        'values':translations,'revision':record.get('revision',0)}
    return {'display_updated':True,'approved_spoken_text':spoken_text,'instruction':'Read approved_spoken_text exactly once, only after tools finish. It is the authoritative reply, including required read-back. Do not append another question. Tool completion is not a new user turn.'}
