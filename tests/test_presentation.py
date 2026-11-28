"""Preferences must not alter civic facts; translated views bind to source values."""
import unittest
from copy import deepcopy
from test_agent import Context, complete
from civic_agent.presentation import set_language_preferences, update_display, PREFERENCES_KEY, DISPLAY_KEY, DisplayValue
from civic_agent.tools import STATE_KEY
from civic_agent.catalog import PROFILES,fields_for
from pathlib import Path
import json,subprocess

class PresentationTests(unittest.TestCase):
    def test_detected_speech_does_not_change_screen(self):
        ctx=Context().turn('मुझे मदद चाहिए')
        result=set_language_preferences('hi','','',ctx)
        self.assertEqual(result['preferences']['screen_language'],'en')
        self.assertFalse(result['preferences']['screen_confirmed'])

    def test_screen_choice_needs_current_user_evidence(self):
        ctx=Context().turn('Keep the screen English, speak Hindi')
        self.assertEqual(set_language_preferences('hi','te','invented quote',ctx)['error'],'user_preference_evidence_required')
        result=set_language_preferences('hi','en','Keep the screen English',ctx)
        self.assertEqual(result['preferences']['spoken_language'],'hi')
        self.assertEqual(result['preferences']['screen_language'],'en')
        self.assertTrue(result['preferences']['screen_confirmed'])

    def test_partial_intake_requires_readback_before_next_question(self):
        from civic_agent.tools import update_intake
        ctx=Context().turn('My name is Ravi. The streetlight is off.')
        result=update_intake('streetlight',[{'field':'name','value':'Ravi','evidence':'My name is Ravi'}],ctx)
        self.assertEqual(result['readback']['answers'],{'name':'Ravi'})
        self.assertEqual(result['intake']['next_question'],'Did I understand those details correctly?')
        self.assertIn('city',result['intake']['next_missing_question'].lower())

    def test_translated_view_never_mutates_answers_or_review(self):
        ctx=Context();complete(ctx)
        record=deepcopy(ctx.state[STATE_KEY])
        ctx.state[PREFERENCES_KEY]={'screen_language':'en'}
        values=[DisplayValue(field=k,source_value=v,translated_value=v) for k,v in record['answers'].items()]
        self.assertTrue(update_display('en','Please confirm these details.',values,ctx)['display_updated'])
        self.assertEqual(ctx.state[STATE_KEY],record)
        self.assertEqual(ctx.state[DISPLAY_KEY]['revision'],record['revision'])
        wrong=[DisplayValue(field='name',source_value='old name',translated_value='invented')]
        self.assertEqual(update_display('en','Check',wrong,ctx)['error'],'stale_display_value')
        self.assertEqual(update_display('hi','जाँचें',[],ctx)['error'],'wrong_display_language')

    def test_all_catalogue_fields_have_three_translated_labels(self):
        result=subprocess.run(['node','--input-type=module','-e',"import {fieldLabels,ui} from './ui_preview/dist/locales.js'; console.log(JSON.stringify({fieldLabels,ui}));"],capture_output=True,text=True,encoding='utf-8',check=True)
        dictionaries=json.loads(result.stdout)
        expected={k for profile in PROFILES for k in fields_for(profile)}
        for language in ['en','hi','te']:
            self.assertTrue(expected.issubset(dictionaries['fieldLabels'][language]))
            self.assertEqual(set(dictionaries['ui']['en']),set(dictionaries['ui'][language]))

if __name__=='__main__': unittest.main()
