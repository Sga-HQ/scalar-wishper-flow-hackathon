"""One audible assistant reply per actual user turn, even across tool events."""
class TurnOutputGate:
    def __init__(self):
        self.epoch=0
        self.closed=False
        self.started=False
        self.user_open=False

    def new_user_turn(self):
        self.epoch+=1
        self.closed=False
        self.started=False

    def transcription(self, finished):
        if not self.user_open:
            self.new_user_turn()
        self.user_open=not finished

    def allow(self, message):
        kind=message['type']
        if kind=='interrupt':
            return True
        if kind in {'audio','agent_transcript'}:
            if self.closed:
                return False
            self.started=True
        if kind=='turn_complete':
            if self.closed or not self.started:
                return False
            self.closed=True
        return True

# Native generation and the structured display can disagree. Only release audio
# whose transcript substantially matches the approved spoken reply.
import re
import unicodedata
from difflib import SequenceMatcher
from .scope import programming_request


def speech_key(text):
    text=unicodedata.normalize('NFKC',text or '').casefold()
    text=''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    return ''.join(c for c in text if c.isalnum())

class VerifiedSpeechBuffer:
    def __init__(self):
        self.reset()

    def reset(self, plan=''):
        self.plan=plan
        self.audio=[]
        self.transcript=''
        self.bytes=0

    def approve(self,plan):
        self.plan=plan

    def add(self,message):
        if message['type']=='audio':
            self.bytes+=len(message.get('data',''))
            if self.bytes>12_000_000:raise ValueError('speech_buffer_limit')
            self.audio.append(message)
        elif message['type']=='agent_transcript':
            self.transcript=message['text'] if message.get('finished') else self.transcript+message['text']

    def matches(self):
        expected,actual=speech_key(self.plan),speech_key(self.transcript)
        return bool(expected and actual and not programming_request(self.transcript) and
                    SequenceMatcher(None,expected,actual,autojunk=False).ratio()>=0.78)

    def release(self):
        if not self.matches():return None
        return [{'type':'agent_transcript','text':self.plan,'finished':True},*self.audio,{'type':'turn_complete','speech_checked':True}]
