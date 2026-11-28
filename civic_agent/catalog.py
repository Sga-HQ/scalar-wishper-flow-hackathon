"""Prototype intake templates, NOT nationwide statutory form requirements.

Question wording is English metadata: the agent translates it conversationally.
No photo, file, identity-document upload, payment or official submission tools.
"""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Field:
    key: str
    question: str
    kind: str = "text"
    required: bool = False
    guidance: str = "Accept a relevant, specific answer in the user's language."


def required(key: str, question: str, kind: str = "text", guidance: str = "") -> Field:
    return Field(key, question, kind, True, guidance or Field.guidance)


COMMON = (
    required("name", "What name should appear on this prototype draft?", "name",
             "Accept a single name, initials and local scripts. Confirm spelling; do not claim identity verification."),
    required("city", "Which city, town or municipality is this in?", "place"),
    required("state", "Which Indian state or union territory is the issue in?", "place"),
    required("locality", "Which neighbourhood or locality?", "place"),
    required("issue_location", "What is the exact street, address or nearby landmark?", "location",
             "Locate the issue/premises, not automatically the complainant's home. No GPS or PIN can be invented."),
    required("description", "Please explain what happened or what service you need.", "description"),
    Field("pin_code", "What is the six-digit PIN code, if you know it?", "pin",
          guidance="Optional prototype field. Six digits only; format validation does not verify the postal area."),
    Field("phone", "Would you like to add a contact mobile number?", "phone",
          guidance="Optional Indian mobile number; no OTP or ownership verification in this prototype."),
    Field("email", "Would you like to add an email address?", "email"),
    Field("duration", "When did you first notice this, if you remember?"),
    Field("previous_reference", "Do you have an earlier complaint or application number?"),
)

SOURCES = {
    "chennai_complaints": "https://erp.chennaicorporation.gov.in/pgr/citizen/BeforeReg.do",
    "chennai_departments": "https://www.chennaicorporation.gov.in/gcc/complaints/",
    "chennai_roads": "https://www.chennaicorporation.gov.in/gcc/rules-and-procedure/road-maintenance/",
    "ap_charter": "https://cdma.ap.gov.in/resources/citizen-charter/",
    "mcd_charter": "https://mcdonline.nic.in/portal/citizenCharter",
    "chennai_health": "https://chennaicorporation.gov.in/departments/health/index.htm",
    "hmwssb_services": "https://play.google.com/store/apps/details?id=com.hyderabadwater.hmwssb",
    "pet_guidelines": "https://mcdonline.nic.in/portal/downloadFile/policy_and_the_guildelines_for_pet_dog_registration_2310301159271027.pdf",
}


@dataclass(frozen=True)
class Profile:
    id: str
    title: str
    family: str
    fields: tuple[Field, ...]
    source_ids: tuple[str, ...]
    notes: str = ""

    def export(self) -> dict:
        return {**asdict(self), "sources": [SOURCES[s] for s in self.source_ids],
                "scope": "prototype_intake_not_official_form", "checked_on": "2026-11-27",
                "requires_upload": False, "official_requirements_verified": False}


# (id, label, compulsory category-specific question, optional useful question).
# Shared required fields remain mandatory for ALL supported profiles.
COMPLAINT_ROWS = (
    ("missed_collection", "Missed garbage collection", "collection_point", "Where is waste normally collected?", "last_collection", "When was it last collected?"),
    ("garbage_dump", "Garbage dump or overflowing bin", "dump_setting", "Is this an overflowing bin or waste dumped in the open?", "waste_type", "What kind of waste can you identify?"),
    ("street_sweeping", "Street sweeping not done", "street_stretch", "Which section of the street needs cleaning?", "frequency", "Is this recurring?"),
    ("construction_debris", "Construction debris", "obstruction", "Is debris on a road, public space or private premises?", "access_impact", "Is access or drainage obstructed?"),
    ("waste_burning", "Waste burning", "activity_status", "Is burning happening now or was it observed earlier?", "observed_material", "What appears to be burning, if known?"),
    ("public_toilet", "Public toilet maintenance", "facility_name", "Which public toilet or nearest landmark?", "fault_type", "Is the problem cleanliness, blockage, water, damage or access?"),
    ("road_damage", "Pothole or damaged road", "damage_type", "What road damage did you observe?", "affected_stretch", "Which side or stretch is affected?"),
    ("footpath", "Footpath or accessibility ramp", "access_problem", "Is the footpath or ramp damaged, missing or obstructed?", "access_impact", "How is pedestrian access affected?"),
    ("streetlight", "Streetlight fault", "fault_type", "Is the light off, flickering, damaged or on during daytime?", "pole_id", "Do you know the pole number? It is fine if not."),
    ("drain", "Blocked or damaged drain", "fault_type", "Is the drain blocked, damaged, uncovered or overflowing?", "flow_impact", "Is water overflowing or collecting?"),
    ("waterlogging", "Waterlogging", "affected_stretch", "Which street section or premises is affected?", "rain_relation", "Did it follow rainfall or occur without rain?"),
    ("sewage", "Sewage overflow", "overflow_setting", "Is the overflow in a public street or inside premises?", "account_id", "Do you have a water or sewer account number, if applicable?"),
    ("manhole", "Missing or damaged manhole cover", "cover_condition", "Is the cover missing, broken or displaced?", "road_position", "Where on the road or footpath is it?"),
    ("water_leak", "Water leakage", "leak_setting", "Is the leak on a public line or within premises?", "account_id", "Do you have a connection number, if relevant?"),
    ("water_supply", "No water or low pressure", "supply_problem", "Is there no water, low pressure or irregular supply?", "affected_extent", "Is only your property affected or nearby properties too?"),
    ("water_quality", "Water quality concern", "observed_change", "What change did you observe: colour, smell or visible material?", "supply_point", "Which tap or supply point is affected?"),
    ("mosquitoes", "Mosquito breeding or stagnant water", "breeding_site", "Where is the stagnant water or suspected breeding site?", "site_type", "Is it a drain, plot, container or another place?"),
    ("animal", "Animal-related civic concern", "animal_observation", "Which animal and what behaviour or condition did you observe?", "incident_time", "When did you observe it?"),
    ("tree", "Fallen tree or dangerous branch", "tree_condition", "Has the tree or branch fallen, or is it still standing?", "affected_asset", "Is a road, property or utility affected?"),
    ("park", "Park or playground maintenance", "facility_name", "Which park or playground?", "damaged_asset", "Which equipment or area is affected?"),
    ("obstruction", "Public-space obstruction", "observed_obstruction", "What object or activity is obstructing the public space?", "access_impact", "What access is blocked?"),
    ("construction_concern", "Construction concern", "observed_activity", "What construction activity did you observe?", "permission_reference", "Do you already know a permission or application reference?"),
    ("tax_payment", "Municipal tax or payment grievance", "account_id", "What property or municipal account reference is this about?", "payment_reference", "If a payment failed, do you have a transaction reference?"),
    ("follow_up", "Existing complaint or application follow-up", "previous_reference", "What is the existing complaint or application number?", "current_status", "What status or response have you received?"),
)

PROFILES: dict[str, Profile] = {}
for ident, title, req_key, req_question, opt_key, opt_question in COMPLAINT_ROWS:
    # Reference can be common and category-required; later definitions override it.
    fields = (*COMMON, required(req_key, req_question), Field(opt_key, opt_question))
    sources = ("chennai_complaints", "chennai_departments")
    if ident in {"sewage", "manhole", "water_leak", "water_supply", "water_quality"}:
        sources = ("hmwssb_services",)
    PROFILES[ident] = Profile(ident, title, "complaint", fields, sources,
        "Suggested conversational checklist. Determine asset ownership and authority separately. No official integration.")

# Service applications only prepare an intake/checklist, never a valid certificate,
# identity verification, entitlement decision or document-complete application.
APPLICATION_ROWS = (
    ("birth_copy", "Birth certificate lookup preparation", (("event_date", "What is the recorded date of birth?", "date"), ("event_place", "Where did the birth occur?", "location")), ("registered_name", "registration_number"), "chennai_health"),
    ("birth_registration", "Birth registration preparation", (("event_date", "When was the birth?", "date"), ("event_place", "Where did it occur?", "location"), ("informant_relationship", "What is your relationship to the child?", "text")), ("parent_names", "existing_registration"), "mcd_charter"),
    ("birth_correction", "Birth record correction or name inclusion", (("registration_number", "What is the existing record number?", "text"), ("correction_field", "Which entry needs correction or inclusion?", "text"), ("requested_entry", "What should that entry say?", "text")), ("existing_entry", "informant_relationship"), "chennai_health"),
    ("death_registration", "Death registration or certificate preparation", (("event_date", "What was the date of death?", "date"), ("event_place", "Where did it occur?", "location"), ("deceased_name", "What is the deceased person's recorded name?", "name"), ("informant_relationship", "What is your relationship to the deceased?", "text")), ("existing_registration",), "mcd_charter"),
    ("death_correction", "Death certificate correction preparation", (("registration_number", "What is the existing record number?", "text"), ("correction_field", "Which field needs correction?", "text"), ("requested_entry", "What should the corrected entry say?", "text")), ("existing_entry", "informant_relationship"), "chennai_health"),
    ("tax_assessment", "New property tax assessment preparation", (("property_use", "What is the property used for?", "text"), ("property_area", "What is its area, including the unit?", "measurement")), ("ownership_reference", "building_permission"), "ap_charter"),
    ("mutation", "Property mutation preparation", (("account_id", "What is the property assessment number?", "text"), ("transfer_reason", "Is this a sale, inheritance, gift or another change?", "text"), ("new_owner", "What is the new recorded owner's name?", "name")), ("previous_owner", "transfer_document_reference"), "ap_charter"),
    ("new_water", "New water connection preparation", (("premises_use", "What will the premises be used for?", "text"), ("connection_request", "What connection is requested?", "text")), ("account_id", "building_permission"), "ap_charter"),
    ("connection_repair", "Water connection repair preparation", (("account_id", "What is the existing connection number?", "text"), ("fault_type", "What repair is needed?", "text")), ("previous_bill_reference",), "ap_charter"),
    ("trade_new", "New trade licence preparation", (("business_name", "What is the business name?", "text"), ("trade_activity", "What activity will the business carry out?", "text"), ("occupancy_basis", "Is the premises owned, rented or otherwise occupied?", "text")), ("premises_area", "existing_registration"), "ap_charter"),
    ("trade_renewal", "Trade licence renewal preparation", (("licence_number", "What is the existing licence number?", "text"), ("expiry_date", "When does or did it expire?", "date")), ("business_changes",), "ap_charter"),
    ("building_permission", "Building permission intake", (("construction_type", "What construction is proposed?", "text"), ("property_area", "What is the site area including its unit?", "measurement")), ("ownership_reference", "professional_reference"), "ap_charter"),
    ("occupancy", "Occupancy certificate intake", (("building_permission", "What is the building permission reference?", "text"), ("completion_status", "What is the construction completion status?", "text")), ("account_id",), "ap_charter"),
    ("pet", "Pet registration preparation", (("animal_details", "Describe the pet's species, breed if known, and age.", "text"), ("vaccination_status", "What is the vaccination status?", "text")), ("previous_registration",), "pet_guidelines"),
    ("facility_booking", "Municipal facility booking preparation", (("facility_name", "Which hall, ground or facility?", "text"), ("booking_date", "Which date do you need?", "date"), ("time_slot", "What start and end times?", "text"), ("booking_purpose", "What is the purpose?", "text")), ("expected_attendance",), "mcd_charter"),
)
for ident, title, mandatory, optional, source in APPLICATION_ROWS:
    fields = (*COMMON, *(required(*row) for row in mandatory),
              *(Field(key, f"Would you like to provide {key.replace('_', ' ')}?") for key in optional))
    PROFILES[ident] = Profile(ident, title, "application_preparation", fields, (source,),
        "Text-only preparation. Official documents, signatures, eligibility, fees and attachments remain outside prototype; requirements must be checked locally.")


def fields_for(profile_id: str) -> dict[str, Field]:
    """Deduplicate shared fields while preserving order; category rules win."""
    return {f.key: f for f in PROFILES[profile_id].fields}
