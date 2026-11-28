"""Suggested functional department; no claim of a verified local handoff."""
GROUPS = {
 'sanitation': {'en':'Sanitation / Solid Waste Management','hi':'स्वच्छता / ठोस अपशिष्ट प्रबंधन','te':'పారిశుధ్యం / ఘన వ్యర్థాల నిర్వహణ'},
 'electrical': {'en':'Street Lighting / Electrical Engineering','hi':'सड़क प्रकाश / विद्युत अभियांत्रिकी','te':'వీధి దీపాలు / విద్యుత్ ఇంజినీరింగ్'},
 'roads': {'en':'Roads / Civil Engineering','hi':'सड़क / सिविल अभियांत्रिकी','te':'రహదారులు / సివిల్ ఇంజినీరింగ్'},
 'water': {'en':'Water Supply / Sewerage Authority','hi':'जल आपूर्ति / सीवर प्राधिकरण','te':'నీటి సరఫరా / మురుగునీటి సంస్థ'},
 'health': {'en':'Public Health / Vector Control','hi':'जन स्वास्थ्य / मच्छर नियंत्रण','te':'ప్రజారోగ్యం / దోమల నియంత్రణ'},
 'animal': {'en':'Veterinary / Animal Welfare','hi':'पशु चिकित्सा / पशु कल्याण','te':'పశువైద్యం / జంతు సంక్షేమం'},
 'parks': {'en':'Parks / Horticulture','hi':'पार्क / उद्यान विभाग','te':'పార్కులు / ఉద్యానవనం'},
 'planning': {'en':'Town Planning / Building Permissions','hi':'नगर नियोजन / भवन अनुमति','te':'పట్టణ ప్రణాళిక / భవన అనుమతులు'},
 'revenue': {'en':'Municipal Revenue / Property Tax','hi':'नगर राजस्व / संपत्ति कर','te':'పురపాలక ఆదాయం / ఆస్తి పన్ను'},
 'registrar': {'en':'Registrar of Births and Deaths','hi':'जन्म एवं मृत्यु पंजीयक','te':'జనన మరణాల రిజిస్ట్రార్'},
 'licensing': {'en':'Trade Licensing Section','hi':'व्यापार लाइसेंस अनुभाग','te':'వ్యాపార లైసెన్స్ విభాగం'},
 'facilities': {'en':'Municipal Facilities / Booking Section','hi':'नगर सुविधाएँ / बुकिंग अनुभाग','te':'పురపాలక సౌకర్యాలు / బుకింగ్ విభాగం'},
 'grievance': {'en':'Municipal Grievance / Citizen Service Desk','hi':'नगर शिकायत / नागरिक सेवा केंद्र','te':'పురపాలక ఫిర్యాదులు / పౌర సేవా కేంద్రం'}
}
MEMBERS={
 'sanitation':'missed_collection garbage_dump street_sweeping construction_debris waste_burning public_toilet',
 'electrical':'streetlight', 'roads':'road_damage footpath drain waterlogging',
 'water':'sewage manhole water_leak water_supply water_quality new_water connection_repair',
 'health':'mosquitoes','animal':'animal pet','parks':'tree park',
 'planning':'obstruction construction_concern building_permission occupancy',
 'revenue':'tax_payment tax_assessment mutation','registrar':'birth_copy birth_registration birth_correction death_registration death_correction',
 'licensing':'trade_new trade_renewal','facilities':'facility_booking','grievance':'follow_up'
}
SOURCE='https://chennaicorporation.gov.in/gcc/complaints/'

def suggested_department(profile_id):
    group=next((key for key,ids in MEMBERS.items() if profile_id in ids.split()),'grievance')
    return {'key':group,'labels':GROUPS[group],'verified_local_routing':False,
            'basis':'Functional prototype mapping; local jurisdiction and asset ownership need verification.',
            'example_source':SOURCE}
