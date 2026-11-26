"""Free chat: a separate mode where the learner's first message sets the direction."""

from eklavya import prompts, webapp


def test_chat_mode_is_registered_like_the_other_modes():
    assert webapp._PROMPTS["chat"] is prompts.CHAT
    assert "chat" in webapp._SESSION_MODES and webapp._MODE_LABEL["chat"] == "Free chat"
    assert webapp._KICKOFF["chat"]


def test_chat_has_no_forced_drill_and_can_run_a_campaign():
    c = prompts.CHAT
    assert "first message sets the direction" in c
    assert "no warm-up drill" in c
    assert prompts.CAMPAIGN_PLAYBOOK in c          # same playbook, same campaign files
    assert "grade" in c and "suggest_focus" in c


def test_daily_practice_keeps_its_own_opening():
    assert "WARM-UP" in prompts.SESSION and "pick up the thread where you left off" in prompts.SESSION


def test_the_learner_speaks_first_rule_is_shared():
    for name in ("SESSION", "CHAT", "MOCK", "GAUNTLET", "CAMPAIGN"):
        assert "THE LEARNER SPEAKS FIRST" in getattr(prompts, name), name


def test_bridges_and_switch_suggestions_are_offered_not_forced():
    t = prompts.TEACHING_PRINCIPLES
    assert "concept_bridges" in t and "at most once per session" in t
    assert "Never switch on your own" in t and 'remember_preference("switch_suggestions", "off")' in t
