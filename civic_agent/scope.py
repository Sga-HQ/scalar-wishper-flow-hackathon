"""High-confidence out-of-domain guards; never a general-purpose code assistant."""
import re

_PROGRAMMING = re.compile(r'\b(?:bubble\s*sort|bubblesort|quick\s*sort|quicksort|merge\s*sort)\b|\b(?:write|give|generate|show|provide|explain)\b.{0,55}\b(?:python|javascript|c\+\+|java|c code|programming|sorting algorithm)\b|\bvoid\s+\w+\s*\(|#include\s*[<"]|```(?:c|cpp|python|java|javascript)\b|(?:कोड|प्रोग्राम).{0,20}(?:लिखो|लिखिए|बनाओ)|(?:కోడ్|ప్రోగ్రామ్).{0,20}(?:రాయండి|వ్రాయండి)',re.I|re.S)

def programming_request(text: str) -> bool:
    return bool(_PROGRAMMING.search(text or ''))

REDIRECT = {
 'en':'I can help with civic complaints and service applications. What issue would you like to report?',
 'hi':'मैं नागरिक शिकायतों और सेवाओं के आवेदन में मदद कर सकता हूँ। आप किस समस्या के बारे में बताना चाहते हैं?',
 'te':'పౌర సమస్యలు, సేవల దరఖాస్తుల్లో సహాయం చేయగలను. మీరు ఏ సమస్యను తెలియజేయాలనుకుంటున్నారు?'
}

SCOPE_CONTROL = ('[TRANSPORT CONTROL] The resident asked an unrelated programming question. Stay within civic intake. '
 'Do not provide, explain, quote or read code. Briefly say you help with civic complaints and service applications, '
 'then ask the next civic question once. Keep any existing draft unchanged. Use update_display for the screen language. '
 'This scope-control instruction contains no civic facts and must never be stored as an answer.')
