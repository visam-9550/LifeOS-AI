"""The rules that turn a model's draft verdict and the user's own settings into the final result, and the reply assembly. Pure functions: no network, no database."""
import pytest

from app.mail.priority import decide, keyword_hits, learned_items, match_sender, tally
from app.mail.replyformat import assemble_reply, body_facts
from app.schemas.mail_drafts import StructuredReply
from app.schemas.mail_priority import PreferencesIn, PriorityItemDraft, SenderPref


def draft(**kw):
    base = dict(message_id="m1", priority="medium", category="other", requires_action=False, action_type="none", deadline_text="", summary="s", importance_reason="r",
                recommended_action="", confidence=0.8)
    return PriorityItemDraft(**{**base, **kw})


def run(d, prefs=None, learned=None, *, subject="Hello", body="Plain text.", email="someone@example.com", name="Someone", bulk=False, labels=()):
    return decide(d, subject=subject, body=body, sender_email=email, sender_name=name, prefs=prefs or PreferencesIn(), learned=learned or [], bulk=bulk, labels=labels)


# ---------------------------------------------------------------- the model proposes, the settings decide
def test_a_vip_sender_is_never_below_high_even_if_the_model_says_low():
    prefs = PreferencesIn(senders=[SenderPref(kind="email", value="Boss@Corp.com", role="manager", vip=True)])
    out = run(draft(priority="low"), prefs, email="boss@corp.com")
    assert out["priority"] == "high" and out["is_important"] and out["sender_importance"] == "vip" and "From a VIP sender" in out["signals"]


def test_sender_rules_match_address_domain_and_name_and_a_listed_sender_needing_action_is_high():
    prefs = PreferencesIn(senders=[SenderPref(kind="domain", value="@client.com", role="client"), SenderPref(kind="name", value="Priya", role="colleague")])
    assert match_sender(prefs, "x@client.com", None)[0].role == "client"
    assert match_sender(prefs, "x@mail.client.com", None)[0] is not None  # a sub-domain of a listed domain
    assert match_sender(prefs, "x@clientx.com", None)[0] is None  # not a look-alike
    assert match_sender(prefs, "p@else.com", "Priya Nair")[0].role == "colleague"
    out = run(draft(priority="low", requires_action=True, action_type="reply"), prefs, email="x@client.com")
    assert out["priority"] == "high" and out["sender_importance"] == "high" and out["requires_action"] and out["action_type"] == "reply"
    assert run(draft(priority="low"), prefs, email="x@client.com")["priority"] == "medium"  # listed but nothing to do: reviewed, not urgent


def test_an_excluded_kind_is_ranked_low_but_a_bank_alert_or_security_notice_never_is():
    prefs = PreferencesIn(exclusions=["promotional", "automated_notifications"], custom_exclusions=["Vendor spam"])
    assert run(draft(priority="high", category="promotional"), prefs)["priority"] == "low"
    assert run(draft(priority="medium", category="vendor_spam"), prefs)["priority"] == "medium"  # not an allowed category: becomes "other", not capped
    assert run(draft(priority="high", category="security_alerts"), PreferencesIn(exclusions=["automated_notifications"]))["priority"] == "high"
    # an exclusion never beats a sender the user listed, or a keyword they care about
    listed = PreferencesIn(exclusions=["promotional"], senders=[SenderPref(kind="email", value="x@y.com")])
    assert run(draft(priority="medium", category="promotional"), listed, email="x@y.com")["priority"] == "medium"
    kw = PreferencesIn(exclusions=["promotional"], keywords=["invoice"])
    advert = run(draft(priority="low", category="promotional"), kw, subject="Your invoice")
    assert advert["priority"] == "low" and advert["matches_preferences"] is False  # an advert that says "invoice" is not the user's invoice


def test_an_unknown_automated_sender_is_not_assumed_unimportant():
    assert run(draft(priority="high", category="financial_banking", requires_action=True, action_type="payment"), PreferencesIn(exclusions=["automated_notifications"]),
               email="alerts@bank.example")["priority"] == "high"


def test_critical_needs_real_support_and_a_deadline_must_be_quoted_from_the_email():
    plain = run(draft(priority="critical", category="work_related", deadline_text="tomorrow 5pm"), body="Please review the document when you can.")
    assert plain["priority"] == "high" and plain["deadline"] is None  # the model invented the deadline: dropped, so nothing supports "critical"
    real = run(draft(priority="critical", category="work_related", deadline_text="by tomorrow 5pm"), body="We need the report by tomorrow 5pm sharp.")
    assert real["priority"] == "critical" and real["deadline"] == "by tomorrow 5pm"
    assert run(draft(priority="critical", category="security_alerts"))["priority"] == "critical"


def test_categories_actions_and_keywords_lift_to_at_least_medium_and_show_why():
    prefs = PreferencesIn(categories=["interviews_applications"], keywords=["offer letter"], action_types=["approval"])
    assert run(draft(priority="low", category="interviews_applications"), prefs)["priority"] == "medium"
    out = run(draft(priority="low"), prefs, body="Attached is your offer letter.")
    assert out["priority"] == "medium" and any("offer letter" in s for s in out["signals"])
    assert run(draft(priority="low", requires_action=True, action_type="approval"), prefs)["priority"] == "medium"
    assert keyword_hits(prefs, "OFFER LETTER enclosed") == ["offer letter"]


def test_requires_action_is_consistent_with_the_action_type():
    assert run(draft(requires_action=True, action_type="none"))["action_type"] == "review"
    assert run(draft(requires_action=False, action_type="reply"))["action_type"] == "none"
    assert run(draft(requires_action=True, action_type="made_up"))["action_type"] == "review"


# ---------------------------------------------------------------- learning from corrections
def events(*items):
    return [{"message_id": f"m{i}", "sender_email": s, "category": c, "action": a, "priority": p} for i, (s, c, a, p) in enumerate(items)]


def test_two_important_marks_raise_a_sender_by_one_level_and_can_be_switched_off():
    ev = events(("a@x.com", "other", "mark_important", None), ("a@x.com", "other", "change_priority", "high"))
    prefs = PreferencesIn()
    learned = learned_items(tally(ev), prefs, set())
    assert [(i["kind"], i["key"], i["direction"], i["applied"]) for i in learned] == [("sender", "a@x.com", "up", True)]
    assert run(draft(priority="low"), prefs, learned, email="a@x.com")["priority"] == "medium"  # exactly one level
    assert run(draft(priority="medium"), prefs, learned, email="a@x.com")["sender_importance"] == "high"
    off = learned_items(tally(ev), PreferencesIn(learning_enabled=False), set())
    assert off[0]["applied"] is False and run(draft(priority="low"), PreferencesIn(learning_enabled=False), off, email="a@x.com")["priority"] == "low"
    assert learned_items(tally(ev), prefs, {"sender:a@x.com"}) == []  # the user removed it


def test_learning_never_overrides_an_explicit_setting():
    down = events(*[("boss@x.com", "work_related", "mark_not_important", None)] * 3)
    prefs = PreferencesIn(senders=[SenderPref(kind="email", value="boss@x.com", vip=True)], categories=["work_related"])
    items = learned_items(tally(down), prefs, set())
    assert items and all(i["applied"] is False and "Not applied" in i["note"] for i in items)
    assert run(draft(priority="medium", category="work_related"), prefs, items, email="boss@x.com")["priority"] == "high"
    # an excluded category cannot be talked up either
    up = events(*[("n@x.com", "newsletters", "mark_important", None)] * 3)
    excl = PreferencesIn(exclusions=["newsletters"])
    assert [i["applied"] for i in learned_items(tally(up), excl, set()) if i["kind"] == "category"] == [False]


def test_a_later_correction_of_the_same_message_replaces_the_earlier_one():
    ev = events(("a@x.com", "other", "mark_not_important", None))
    ev += [{"message_id": "m0", "sender_email": "a@x.com", "category": "other", "action": "mark_important", "priority": None}]
    assert tally(ev)["sender"]["a@x.com"] == [1, 0]


# ---------------------------------------------------------------- reply assembly
def parts(**kw):
    return StructuredReply(**{"greeting": "Hi John", "paragraphs": ["Thanks for your email.", "I will send the update by Friday."], "closing": "Please let me know if you need anything else.", "sign_off": "Best regards", **kw})


def test_a_reply_is_assembled_as_a_proper_email_with_the_owners_name():
    structure, full = assemble_reply(parts(), name="Venkat", signature=None)
    assert full == ("Hi John,\n\nThanks for your email.\n\nI will send the update by Friday.\n\nPlease let me know if you need anything else.\n\nBest regards,\nVenkat")
    assert structure == {"greeting": "Hi John,", "body": ["Thanks for your email.", "I will send the update by Friday."], "closing": "Please let me know if you need anything else.",
                         "signature": "Best regards,\nVenkat"}


def test_no_name_means_no_name_never_a_placeholder_and_a_saved_signature_wins():
    _, full = assemble_reply(parts(), name=None, signature=None)
    assert full.endswith("Best regards,") and "[" not in full
    _, full = assemble_reply(parts(), name="Venkat", signature="Thanks,\nVenkat S.\nLifeOS")
    assert full.endswith("Thanks,\nVenkat S.\nLifeOS") and "Best regards" not in full


def test_a_short_acknowledgement_needs_no_forced_sections():
    _, full = assemble_reply(StructuredReply(greeting="Hi Sam,", paragraphs=["Got it, thanks!"], sign_off="Thanks"), name="Venkat", signature=None)
    assert full == "Hi Sam,\n\nGot it, thanks!\n\nThanks,\nVenkat"


def test_duplicated_greetings_closings_signoffs_and_subject_lines_are_cleaned():
    structure, full = assemble_reply(StructuredReply(greeting="Hi John!", paragraphs=["Hi John,\nSubject: Re: Budget\nThanks for the note.", "Best regards,"], closing="Thanks for the note.",
                                                     sign_off="Best regards,"), name="V", signature=None)
    assert structure["greeting"] == "Hi John," and structure["body"] == ["Thanks for the note."] and structure["closing"] is None
    assert "Subject" not in full and full.count("Hi John") == 1 and full.count("Best regards") == 1


def test_an_empty_reply_is_refused_and_facts_ignore_the_signature():
    with pytest.raises(ValueError):
        assemble_reply(StructuredReply(greeting="Hi,", paragraphs=["  ", ""]), name=None, signature=None)
    structure, _ = assemble_reply(parts(paragraphs=["Meet at 10:30."]), name="V", signature="Call 555-0100 or mail v@x.com")
    assert body_facts(structure) == {"10:30"}


# ---------------------------------------------------------------- the preferences decide what is important
def test_with_preferences_mail_that_matches_none_of_them_is_not_important_however_urgent_it_sounds():
    prefs = PreferencesIn(keywords=["invoice"])
    out = run(draft(priority="high", category="work_related", requires_action=True, action_type="reply"), prefs)
    assert out["priority"] == "low" and out["is_important"] is False and out["matches_preferences"] is False and "Does not match your preferences" in out["signals"]


def test_without_any_preferences_nothing_matches_and_the_general_rating_is_kept():
    out = run(draft(priority="high", category="work_related"), PreferencesIn())
    assert out["priority"] == "high" and out["matches_preferences"] is False  # nothing to match against: the dashboard asks for preferences instead of calling this a match
    assert run(draft(priority="high"), PreferencesIn(exclusions=["promotional"]))["priority"] == "high"  # "rank lower" alone does not say what matters


@pytest.mark.parametrize("prefs,kwargs,why", [
    (PreferencesIn(categories=["financial_banking"]), dict(category="financial_banking"), "In a category you marked important"),
    (PreferencesIn(custom_categories=["Open source"]), dict(category="open_source"), "In a category you marked important"),
    (PreferencesIn(senders=[SenderPref(kind="domain", value="client.com")]), dict(email="x@client.com"), "From a sender you listed"),
    (PreferencesIn(keywords=["offer letter"]), dict(body="Your offer letter is attached."), "About your keyword"),
    (PreferencesIn(action_types=["payment"]), dict(requires_action=True, action_type="payment"), "Needs the kind of action you care about"),
])
def test_each_kind_of_preference_makes_an_email_a_match(prefs, kwargs, why):
    d = {k: v for k, v in kwargs.items() if k in ("category", "requires_action", "action_type")}
    out = run(draft(priority="high", **d), prefs, body=kwargs.get("body", "Plain text."), email=kwargs.get("email", "someone@example.com"))
    assert out["matches_preferences"] is True and out["priority"] in ("medium", "high") and any(why in s for s in out["signals"])


def test_a_keyword_matched_by_meaning_counts_only_if_it_names_one_of_the_users_own_keywords():
    prefs = PreferencesIn(keywords=["Contract", "Interview"])
    assert run(draft(priority="low", related_keyword="contract"), prefs, body="Please sign the agreement.")["matches_preferences"] is True  # meaning, not the exact word
    made_up = run(draft(priority="high", related_keyword="stock tips"), prefs, body="Please sign the agreement.")
    assert made_up["matches_preferences"] is False and made_up["priority"] == "low"  # the model cannot invent a preference


def test_a_sender_the_user_keeps_marking_important_counts_as_a_match():
    ev = events(("a@x.com", "other", "mark_important", None), ("a@x.com", "other", "mark_important", None))
    prefs = PreferencesIn(keywords=["invoice"])
    learned = learned_items(tally(ev), prefs, set())
    out = run(draft(priority="low"), prefs, learned, email="a@x.com")
    assert out["matches_preferences"] is True and out["priority"] == "medium"


# ---------------------------------------------------------------- cases taken from a real inbox: adverts must not pass for the user's own matters
INTERVIEW = PreferencesIn(keywords=["Payment pending", "Interview", "Urgent", "Application status"])


def test_a_course_advert_that_says_interview_is_not_the_users_interview():
    ad = run(draft(priority="high", category="education_learning", requires_action=True, action_type="meeting_request", mail_type="marketing", related_keyword="Interview",
                   deadline_text="Tonight 8 PM"),
             INTERVIEW, subject="We're LIVE Now! Join the SDET Interview Mastery", body="Join us tonight 8 PM for interview prep. Register now!", email="team@crio.in", bulk=True)
    assert ad["priority"] == "low" and ad["matches_preferences"] is False and ad["is_important"] is False
    assert ad["requires_action"] is False and ad["action_type"] == "none" and ad["mail_type"] == "marketing" and "Marketing email" in ad["signals"]


def test_an_unsubscribe_header_outweighs_the_model_calling_mass_mail_personal():
    out = run(draft(priority="high", mail_type="personal"), INTERVIEW, subject="Urgent: your interview checklist", body="Hi there", bulk=True)
    assert out["mail_type"] == "newsletter" and out["matches_preferences"] is False and out["priority"] == "low"


def test_a_real_interview_invitation_from_a_recruiter_matches():
    out = run(draft(priority="high", category="interviews_applications", requires_action=True, action_type="reply", mail_type="personal", related_keyword="interview"),
              INTERVIEW, subject="Interview schedule for Backend Engineer", body="Hi Venkat, we would like to schedule your interview on Friday at 11am. Please confirm.",
              email="priya@company.com")
    assert out["matches_preferences"] is True and out["priority"] == "high" and out["is_important"] is True and out["action_type"] == "reply"
    assert any("Interview" in s for s in out["signals"])


def test_a_transactional_bill_sent_in_bulk_still_matches_payment_pending():
    out = run(draft(priority="high", category="bills_reminders", requires_action=True, action_type="payment", mail_type="transactional"),
              INTERVIEW, subject="Payment pending: your electricity bill", body="Your payment of Rs 1,240 is pending. Pay by 30 Nov.", email="alerts@bank.example", bulk=True)
    assert out["mail_type"] == "transactional" and out["matches_preferences"] is True and out["priority"] == "high"


def test_a_newsletter_from_a_sender_the_user_listed_still_matches():
    prefs = PreferencesIn(senders=[SenderPref(kind="domain", value="livemint.com")])
    out = run(draft(priority="low", mail_type="newsletter"), prefs, email="info@connect.livemint.com", bulk=True)
    assert out["matches_preferences"] is True and out["priority"] == "medium"


def test_keywords_and_names_match_whole_words_only():
    assert keyword_hits(PreferencesIn(keywords=["AI"]), "She said hello") == []
    assert keyword_hits(PreferencesIn(keywords=["AI"]), "The AI team") == ["AI"]
    assert keyword_hits(PreferencesIn(keywords=["Application status"]), "Your application   status: shortlisted.") == ["Application status"]
    assert keyword_hits(PreferencesIn(keywords=["urgent"]), "Insurgents advance") == []
    names = PreferencesIn(senders=[SenderPref(kind="name", value="Sam")])
    assert match_sender(names, "x@samsung.com", "Samsung India")[0] is None
    assert match_sender(names, "s@x.com", "Sam Patel")[0] is not None



def test_an_automated_product_update_that_mentions_interview_does_not_match_but_a_chosen_category_still_can():
    update = run(draft(priority="medium", mail_type="notification", related_keyword="Interview"), INTERVIEW,
                 subject="New: Code Review, Bug Bash and mock interviews", body="Try our new interview practice feature.", email="support@educative.io")
    assert update["matches_preferences"] is False and update["priority"] == "low"
    security = run(draft(priority="high", category="security_alerts", mail_type="notification"), PreferencesIn(categories=["security_alerts"]), email="no-reply@render.com")
    assert security["matches_preferences"] is True and security["priority"] == "high"


def test_gmails_promotions_and_social_tabs_are_evidence_but_never_override_transactional():
    assert run(draft(mail_type="personal"), INTERVIEW, labels=("CATEGORY_PROMOTIONS",))["mail_type"] == "marketing"
    assert run(draft(mail_type="notification"), INTERVIEW, labels=("CATEGORY_SOCIAL",))["mail_type"] == "social"
    receipt = run(draft(priority="high", mail_type="transactional", category="payments_invoices"), INTERVIEW, subject="Payment pending for order 1182",
                  labels=("CATEGORY_PROMOTIONS",), bulk=True)
    assert receipt["mail_type"] == "transactional" and receipt["matches_preferences"] is True



def test_bulk_mail_of_a_kind_the_user_explicitly_chose_matches_but_only_as_medium():
    jobs = PreferencesIn(categories=["job_opportunities"])
    alert = run(draft(priority="low", category="job_opportunities", mail_type="newsletter"), jobs, subject="Oracle is hiring!", email="noreply@unstop.news", bulk=True)
    assert alert["matches_preferences"] is True and alert["priority"] == "medium" and alert["requires_action"] is False
    ad = run(draft(priority="high", category="education_learning", mail_type="marketing"), jobs, subject="Interview prep masterclass", bulk=True)
    assert ad["matches_preferences"] is False and ad["priority"] == "low"



def test_the_model_names_which_of_the_users_kinds_an_email_is_and_only_those_count():
    jobs = PreferencesIn(categories=["job_opportunities"], custom_categories=["Open source"])
    alert = run(draft(priority="low", category="other", mail_type="marketing", matched_kinds=["Job opportunities and recruitment emails"]), jobs, subject="Oracle is hiring!", bulk=True)
    assert alert["matches_preferences"] is True and alert["category"] == "job_opportunities" and alert["priority"] == "medium"
    assert run(draft(priority="low", matched_kinds=["open source"]), jobs)["category"] == "open_source"
    invented = run(draft(priority="high", matched_kinds=["Financial and banking notifications", "VIP stuff"]), jobs)
    assert invented["matches_preferences"] is False and invented["priority"] == "low"  # a kind the user did not choose never counts



def test_critical_is_only_for_the_users_own_matters():
    advisory = run(draft(priority="critical", category="security_alerts", mail_type="notification"), PreferencesIn(categories=["security_alerts"]), email="no-reply@render.com")
    assert advisory["priority"] == "high"  # a general advisory, not about the user's own account
    mine = run(draft(priority="critical", category="security_alerts", mail_type="transactional"), PreferencesIn(categories=["security_alerts"]), subject="New sign-in to your account")
    assert mine["priority"] == "critical"



def test_a_one_word_thank_you_is_a_valid_reply_not_a_stray_sign_off():
    _, full = assemble_reply(StructuredReply(greeting="Hi Sam,", paragraphs=["Thanks."], sign_off="Best"), name="V", signature=None)
    assert full == "Hi Sam,\n\nThanks.\n\nBest,\nV"
